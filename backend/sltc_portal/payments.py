"""Server-side Razorpay client and payment state transitions."""

import base64
import hashlib
import hmac
import json
import re
import urllib.error
import urllib.request
from decimal import Decimal, InvalidOperation
from urllib.parse import urlencode

from django.conf import settings
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework.exceptions import APIException, ValidationError

from .models import (
    Hackathon,
    HackathonRegistration,
    RazorpayWebhookEvent,
    Team,
    TeamPayment,
    TeamPaymentRefund,
)


class GatewayUnavailable(APIException):
    status_code = 503
    default_detail = "Payment service is temporarily unavailable. Please try again."
    default_code = "payment_gateway_unavailable"


class PaymentOrderInProgress(APIException):
    status_code = 409
    default_detail = "A payment order is still being prepared. Please retry in a few seconds."
    default_code = "payment_order_in_progress"


class GatewayError(Exception):
    def __init__(self, message, uncertain=True, duplicate_receipt=False, reason=""):
        super().__init__(message)
        self.uncertain = uncertain
        self.duplicate_receipt = duplicate_receipt
        self.reason = reason


def _refund_error_reason(description):
    """Map provider text to safe, actionable messages without returning raw errors."""
    description = (description or "").lower()
    reasons = (
        (("refunds cannot be created on your account for", "refunds are disabled on your account for"), "method_disabled"),
        (("refunds cannot be created on your account", "refunds are disabled"), "disabled"),
        (("does not support refunds", "refund is currently not supported"), "unsupported_method"),
        (("only captured", "not captured", "payment is not captured"), "not_captured"),
        (("already refunded", "fully refunded"), "already_refunded"),
        (("greater than amount captured", "exceeds the captured amount"), "amount_mismatch"),
        (("at least inr 1", "amount must be at least"), "minimum_amount"),
        (("operation is in progress", "another payment operation"), "operation_in_progress"),
        (("insufficient balance", "not have enough balance"), "insufficient_balance"),
        (("invalid id", "payment_id provided is invalid"), "invalid_payment"),
    )
    for markers, reason in reasons:
        if any(marker in description for marker in markers):
            return reason
    return ""


REFUND_ERROR_MESSAGES = {
    "disabled": "Razorpay has refunds disabled for this account. Enable refunds in the Razorpay Dashboard or contact Razorpay Support.",
    "method_disabled": "Razorpay has refunds disabled for this payment method. Check account settings or contact Razorpay Support.",
    "unsupported_method": "Razorpay does not support refunds for this payment method. Check the payment in the Razorpay Dashboard.",
    "not_captured": "Razorpay has not marked this payment as captured, so it cannot be refunded yet.",
    "already_refunded": "Razorpay reports that this payment has already been refunded. Refresh payment records before taking further action.",
    "amount_mismatch": "Razorpay rejected the refund amount because it does not match the captured amount.",
    "minimum_amount": "Razorpay requires a refund of at least ₹1.00.",
    "operation_in_progress": "Razorpay is processing another operation for this payment. Check the refund status and try again later.",
    "insufficient_balance": "Razorpay reports that the account balance is insufficient to issue this refund.",
    "invalid_payment": "Razorpay could not find the captured payment. Check the payment reference in the Razorpay Dashboard.",
}


def _credentials():
    mode = settings.RAZORPAY_MODE
    key_id = settings.RAZORPAY_KEY_ID
    secret = settings.RAZORPAY_KEY_SECRET
    if mode not in {"test", "live"}:
        raise GatewayUnavailable("RAZORPAY_MODE must be test or live.")
    expected_prefix = "rzp_test_" if mode == "test" else "rzp_live_"
    if not key_id.startswith(expected_prefix) or not secret:
        raise GatewayUnavailable("Configure the matching Razorpay Key ID and Key Secret in backend environment variables.")
    return key_id, secret


def razorpay_request(method, path, payload=None):
    key_id, secret = _credentials()
    body = json.dumps(payload, separators=(",", ":")).encode("utf-8") if payload is not None else None
    request = urllib.request.Request(
        settings.RAZORPAY_API_BASE + path,
        data=body,
        method=method,
        headers={
            "Authorization": "Basic " + base64.b64encode(
                (key_id + ":" + secret).encode("utf-8")
            ).decode("ascii"),
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        # A gateway 5xx may occur after order creation, so it is ambiguous. A
        # rejected 4xx response is definitive and may be retried as a new request.
        try:
            response_body = json.loads(exc.read().decode("utf-8"))
            description = response_body.get("error", {}).get("description", "")
        except (UnicodeDecodeError, json.JSONDecodeError, AttributeError):
            description = ""
        description_lower = description.lower()
        duplicate_receipt = "receipt" in description_lower and any(
            marker in description_lower for marker in ("already", "duplicate", "idempotency")
        )
        raise GatewayError(
            "Razorpay returned an HTTP error.",
            uncertain=exc.code >= 500 or duplicate_receipt,
            duplicate_receipt=duplicate_receipt,
            reason=_refund_error_reason(description) if "/refund" in path else "",
        ) from exc
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
        raise GatewayError("Razorpay request failed or timed out.", uncertain=True) from exc


def amount_to_paise(amount):
    try:
        value = Decimal(amount)
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise ValidationError({"detail": "The configured registration fee is invalid."}) from exc
    if not value.is_finite():
        raise ValidationError({"detail": "The configured registration fee is invalid."})
    paise = value * 100
    if value <= 0 or paise != paise.to_integral_value():
        raise ValidationError({"detail": "The configured registration fee is invalid."})
    return int(paise)


def serialize_payment(payment):
    return {
        "id": payment.id,
        "hackathon_id": payment.hackathon_id,
        "hackathon_name": payment.hackathon.title,
        "team_id": payment.team_id,
        "team_name": payment.team.name,
        "participant_count": payment.participant_count,
        "fee_per_person": str(payment.fee_per_person),
        "amount_paise": payment.amount_paise,
        "currency": payment.currency,
        "razorpay_order_id": payment.razorpay_order_id,
        "razorpay_payment_id": payment.razorpay_payment_id,
        "status": payment.status,
        "verified_reference": payment.verified_reference,
        "created_at": payment.created_at,
        "successful_at": payment.successful_at,
    }


def _mark_success(payment_id, payment_entity):
    if not isinstance(payment_entity, dict):
        raise ValidationError({"detail": "Razorpay payment details are invalid."})
    order_id = payment_entity.get("order_id")
    payment_gateway_id = payment_entity.get("id")
    try:
        gateway_amount = int(payment_entity.get("amount", -1))
    except (TypeError, ValueError):
        gateway_amount = -1
    with transaction.atomic():
        payment = TeamPayment.objects.select_for_update().select_related("team").get(pk=payment_id)
        if payment.status == TeamPayment.Status.REFUNDED:
            return payment
        if (
            payment_entity.get("status") != "captured"
            or order_id != payment.razorpay_order_id
            or payment_entity.get("currency") != payment.currency
            or gateway_amount != payment.amount_paise
            or not isinstance(payment_gateway_id, str)
            or not re.fullmatch(r"pay_[A-Za-z0-9_]+", payment_gateway_id)
        ):
            raise ValidationError({"detail": "Razorpay payment details do not match the expected order."})
        if payment.status != TeamPayment.Status.SUCCESSFUL:
            payment.status = TeamPayment.Status.SUCCESSFUL
            payment.razorpay_payment_id = payment_gateway_id
            payment.verified_reference = payment_gateway_id
            payment.successful_at = timezone.now()
            payment.save(update_fields=[
                "status", "razorpay_payment_id", "verified_reference", "successful_at", "updated_at"
            ])
        HackathonRegistration.objects.filter(team=payment.team).update(
            payment_status=HackathonRegistration.PaymentStatus.CONFIRMED
        )
        return payment


def _order_receipt(payment):
    return "sltc-team-{}".format(payment.pk)


def _validate_order(payment, order):
    if (
        not isinstance(order, dict)
        or not isinstance(order.get("id"), str)
        or not re.fullmatch(r"order_[A-Za-z0-9_]+", order["id"])
        or order.get("receipt") != _order_receipt(payment)
        or order.get("amount") != payment.amount_paise
        or order.get("currency") != payment.currency
    ):
        raise GatewayUnavailable("The saved Razorpay order does not match this team registration.")
    return order


def _find_order_by_receipt(payment):
    query = urlencode({"receipt": _order_receipt(payment), "count": 100})
    result = razorpay_request("GET", "/orders?{}".format(query))
    if not isinstance(result, dict) or not isinstance(result.get("items", []), list):
        raise GatewayUnavailable("Razorpay returned an invalid order lookup response.")
    matches = [
        item for item in result.get("items", [])
        if isinstance(item, dict) and item.get("receipt") == _order_receipt(payment)
    ]
    if len(matches) > 1:
        raise GatewayUnavailable("More than one Razorpay order matches this team receipt.")
    return _validate_order(payment, matches[0]) if matches else None


def _save_order(payment, order):
    _validate_order(payment, order)
    with transaction.atomic():
        locked = TeamPayment.objects.select_for_update().get(pk=payment.pk)
        if locked.razorpay_order_id and locked.razorpay_order_id != order["id"]:
            raise GatewayUnavailable("A different Razorpay order is already linked to this team.")
        if locked.status not in {TeamPayment.Status.SUCCESSFUL, TeamPayment.Status.REFUNDED}:
            locked.razorpay_order_id = order["id"]
            locked.status = TeamPayment.Status.PENDING
            locked.save(update_fields=["razorpay_order_id", "status", "updated_at"])
            HackathonRegistration.objects.filter(team=locked.team).update(
                payment_status=HackathonRegistration.PaymentStatus.AWAITING_PAYMENT
            )
        return locked


def _reconcile_saved_order(payment):
    try:
        remote_order = razorpay_request("GET", "/orders/" + payment.razorpay_order_id)
        remote_payments = razorpay_request(
            "GET", "/orders/{}/payments".format(payment.razorpay_order_id)
        )
    except GatewayError as exc:
        raise GatewayUnavailable() from exc
    _validate_order(payment, remote_order)
    for item in remote_payments.get("items", []):
        if item.get("status") == "captured":
            _mark_success(payment.pk, item)
            payment.refresh_from_db()
            return payment
    if remote_order.get("status") == "paid":
        raise GatewayUnavailable("Razorpay reports a paid order; payment details are being reconciled.")
    return payment


class AmountChanged(APIException):
    status_code = 409
    default_detail = "The amount due has changed. Review the updated total before paying."
    default_code = "amount_changed"


def _check_expected(amount_paise, expected):
    if expected is not None and int(expected) != int(amount_paise):
        raise AmountChanged()


def create_or_reuse_order(team_id, user, expected_amount_paise=None):
    """Create one team order, recovering ambiguous Order API responses by receipt."""
    _credentials()
    order_lookup_needed = False
    payment_created = False
    try:
        with transaction.atomic():
            initial_team = Team.objects.only("hackathon_id").get(pk=team_id)
            # Parent row lock serializes fee edits, roster changes and payment setup.
            Hackathon.objects.select_for_update().get(pk=initial_team.hackathon_id)
            team = Team.objects.select_for_update().select_related("hackathon").get(pk=team_id)
            hackathon = team.hackathon
            if team.leader_id != user.id:
                raise ValidationError({"detail": "Only the team leader can pay for this team."})
            if not hackathon.is_published or not hackathon.registration_open():
                raise ValidationError({"detail": "Registration is closed for this hackathon."})
            existing = TeamPayment.objects.select_for_update().filter(team=team).first()
            if existing:
                if existing.status == TeamPayment.Status.SUCCESSFUL:
                    return existing, False
                _check_expected(existing.amount_paise, expected_amount_paise)
                if existing.status == TeamPayment.Status.REFUNDED:
                    raise ValidationError({"detail": "This team's registration payment was refunded."})
                if not existing.razorpay_order_id:
                    age_seconds = (timezone.now() - existing.updated_at).total_seconds()
                    if (existing.status == TeamPayment.Status.PROCESSING
                            and age_seconds < 45):
                        raise PaymentOrderInProgress()
                    # A previous request may have timed out after Razorpay created
                    # the order. Refresh the lease, look up its unique receipt, and
                    # only retry POST if no matching order exists.
                    existing.status = TeamPayment.Status.PROCESSING
                    existing.save(update_fields=["status", "updated_at"])
                    HackathonRegistration.objects.filter(team=team).update(
                        payment_status=HackathonRegistration.PaymentStatus.PAYMENT_PROCESSING
                    )
                    payment = existing
                    order_lookup_needed = True
                else:
                    payment = existing
            else:
                if not hackathon.registration_fee_enabled:
                    raise ValidationError({"detail": "This hackathon does not require a registration payment."})
                from .hackathon_registration import charged_as, per_person_fee, size_problem

                # The amount comes from the confirmed members stored here (never from invitations
                # or anything the browser sends); the roster locks once this record exists.
                count = team.memberships.count()
                problem = size_problem(team, hackathon, count)
                if problem:
                    raise ValidationError({"detail": "{} The team must meet the configured minimum and maximum size before payment.".format(problem)})
                registrations = HackathonRegistration.objects.filter(team=team)
                if registrations.count() != count:
                    raise ValidationError({"detail": "Team registration records are incomplete. Contact the hackathon Lead."})
                kind = charged_as(team, hackathon, count)
                fee = per_person_fee(hackathon, kind)
                charged = 1 if kind == Team.ParticipationType.SOLO else count
                amount = amount_to_paise(fee) * charged
                _check_expected(amount, expected_amount_paise)
                payment = TeamPayment.objects.create(
                    hackathon=hackathon,
                    team=team,
                    paying_user=user,
                    fee_per_person=fee,
                    participant_count=charged,
                    amount_paise=amount,
                    currency="INR",
                    status=TeamPayment.Status.PROCESSING,
                )
                registrations.update(payment_status=HackathonRegistration.PaymentStatus.PAYMENT_PROCESSING)
                payment_created = True
    except Team.DoesNotExist as exc:
        raise ValidationError({"detail": "Team not found."}) from exc

    if payment.razorpay_order_id:
        return _reconcile_saved_order(payment), False

    if order_lookup_needed:
        try:
            recovered_order = _find_order_by_receipt(payment)
        except GatewayError as exc:
            raise GatewayUnavailable() from exc
        if recovered_order:
            payment = _save_order(payment, recovered_order)
            return _reconcile_saved_order(payment), False

    try:
        order = razorpay_request("POST", "/orders", {
            "amount": payment.amount_paise,
            "currency": payment.currency,
            "receipt": _order_receipt(payment),
            "notes": {"team_id": str(payment.team_id), "hackathon_id": str(payment.hackathon_id)},
        })
        _validate_order(payment, order)
    except GatewayError as exc:
        # A timeout or duplicate-receipt response can mean the order already
        # exists. Resolve the unique receipt before deciding this attempt failed.
        recovered_order = None
        lookup_failed = False
        try:
            recovered_order = _find_order_by_receipt(payment)
        except (GatewayError, GatewayUnavailable):
            lookup_failed = True
        if recovered_order:
            payment = _save_order(payment, recovered_order)
            return _reconcile_saved_order(payment), False
        if not exc.uncertain and not exc.duplicate_receipt and not lookup_failed:
            with transaction.atomic():
                locked = TeamPayment.objects.select_for_update().get(pk=payment.pk)
                if not locked.razorpay_order_id and locked.status == TeamPayment.Status.PROCESSING:
                    locked.status = TeamPayment.Status.FAILED
                    locked.save(update_fields=["status", "updated_at"])
                    HackathonRegistration.objects.filter(team=locked.team).update(
                        payment_status=HackathonRegistration.PaymentStatus.PAYMENT_FAILED
                    )
        raise GatewayUnavailable() from exc

    payment = _save_order(payment, order)
    return payment, payment_created

def verify_checkout(payment, order_id, payment_id, signature):
    if (not isinstance(order_id, str)
            or not isinstance(payment_id, str)
            or not isinstance(signature, str)
            or not re.fullmatch(r"order_[A-Za-z0-9_]+", order_id)
            or not re.fullmatch(r"pay_[A-Za-z0-9_]+", payment_id)
            or not payment.razorpay_order_id or order_id != payment.razorpay_order_id):
        raise ValidationError({"detail": "The payment order does not match this registration."})
    _, secret = _credentials()
    digest = hmac.new(
        secret.encode("utf-8"),
        (payment.razorpay_order_id + "|" + payment_id).encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    if not hmac.compare_digest(digest, signature or ""):
        raise ValidationError({"detail": "Invalid Razorpay payment signature."})
    try:
        entity = razorpay_request("GET", "/payments/" + payment_id)
    except GatewayError as exc:
        raise GatewayUnavailable() from exc
    return _mark_success(payment.pk, entity)


def reconcile_payment(payment):
    if not payment.razorpay_order_id:
        try:
            recovered_order = _find_order_by_receipt(payment)
        except GatewayError as exc:
            raise GatewayUnavailable() from exc
        if not recovered_order:
            return payment
        payment = _save_order(payment, recovered_order)
    try:
        order = razorpay_request("GET", "/orders/" + payment.razorpay_order_id)
        result = razorpay_request("GET", "/orders/{}/payments".format(payment.razorpay_order_id))
    except GatewayError as exc:
        raise GatewayUnavailable() from exc
    for item in result.get("items", []):
        if item.get("status") == "captured":
            return _mark_success(payment.pk, item)
    if payment.status == TeamPayment.Status.SUCCESSFUL:
        return payment
    # Only an explicit terminal failed order can be released. A pending/attempted
    # order remains reserved regardless of elapsed time or browser state.
    if order.get("status") in {"paid"}:
        raise GatewayUnavailable("Razorpay reports a paid order but no captured payment; reconciliation is required.")
    if order.get("status") == "created" and payment.status in {TeamPayment.Status.FAILED, TeamPayment.Status.CANCELLED}:
        return payment
    return payment


def verify_webhook_signature(raw_body, signature):
    secret = settings.RAZORPAY_WEBHOOK_SECRET
    if not secret:
        raise GatewayUnavailable("Configure RAZORPAY_WEBHOOK_SECRET before enabling webhooks.")
    if not isinstance(raw_body, bytes) or not isinstance(signature, str):
        return False
    expected = hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature or "")


def process_webhook(raw_body, event_id, signature):
    if not verify_webhook_signature(raw_body, signature):
        raise ValidationError({"detail": "Invalid Razorpay webhook signature."})
    try:
        payload = json.loads(raw_body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValidationError({"detail": "Invalid webhook payload."}) from exc
    if not isinstance(payload, dict):
        raise ValidationError({"detail": "Invalid webhook payload."})
    if not isinstance(event_id, str) or not event_id or len(event_id) > 100:
        raise ValidationError({"detail": "Invalid Razorpay event ID."})
    event_type = payload.get("event", "unknown")
    if not isinstance(event_type, str) or not event_type or len(event_type) > 100:
        raise ValidationError({"detail": "Invalid Razorpay event type."})
    if RazorpayWebhookEvent.objects.filter(event_id=event_id).exists():
        return {"received": True, "duplicate": True}
    if event_type == "order.paid" and not payload.get("payload", {}).get("payment", {}).get("entity"):
        order_entity = payload.get("payload", {}).get("order", {}).get("entity", {})
        order_id = order_entity.get("id")
        if not order_id:
            raise ValidationError({"detail": "The paid order event does not contain an order ID."})
        try:
            provider_payments = razorpay_request("GET", "/orders/{}/payments".format(order_id))
        except GatewayError as exc:
            raise GatewayUnavailable() from exc
        captured = next((item for item in provider_payments.get("items", [])
                         if item.get("status") == "captured"), None)
        if not captured:
            raise GatewayUnavailable("Razorpay reported a paid order; captured payment details are still being reconciled.")
        payload.setdefault("payload", {})["payment"] = {"entity": captured}
    try:
        with transaction.atomic():
            event, created = RazorpayWebhookEvent.objects.get_or_create(
                event_id=event_id, defaults={"event_type": event_type}
            )
            if not created:
                return {"received": True, "duplicate": True}
            if event_type in {"refund.processed", "refund.failed", "refund.created"}:
                refund_entity = payload.get("payload", {}).get("refund", {}).get("entity", {})
                refund = TeamPaymentRefund.objects.select_for_update().filter(
                    razorpay_refund_id=refund_entity.get("id")
                ).first()
                if not refund:
                    internal_refund_id = refund_entity.get("notes", {}).get("sltc_refund_id")
                    if internal_refund_id:
                        refund = TeamPaymentRefund.objects.select_for_update().filter(
                            pk=internal_refund_id
                        ).first()
                if refund:
                    refund_id = refund_entity.get("id")
                    if refund_id and not refund.razorpay_refund_id:
                        refund.razorpay_refund_id = refund_id
                    refund_status = refund_entity.get("status")
                    if (refund_entity.get("payment_id") != refund.payment.razorpay_payment_id
                            or refund_entity.get("amount") != refund.amount_paise):
                        raise ValidationError({"detail": "Razorpay refund does not match the saved refund request."})
                    if refund_status == "processed":
                        refund.status = TeamPaymentRefund.Status.PROCESSED
                        if refund.payment.status == TeamPayment.Status.SUCCESSFUL:
                            refund.payment.status = TeamPayment.Status.REFUNDED
                            refund.payment.save(update_fields=["status", "updated_at"])
                            HackathonRegistration.objects.filter(team=refund.payment.team).update(
                                payment_status=HackathonRegistration.PaymentStatus.REFUNDED
                            )
                    elif refund_status == "failed" and refund.status != TeamPaymentRefund.Status.PROCESSED:
                        refund.status = TeamPaymentRefund.Status.FAILED
                    refund.save(update_fields=["razorpay_refund_id", "status", "updated_at"])
                event.processed_at = timezone.now()
                event.save(update_fields=["processed_at"])
                return {"received": True, "duplicate": False}
            entity = payload.get("payload", {}).get("payment", {}).get("entity", {})
            order_entity = payload.get("payload", {}).get("order", {}).get("entity", {})
            order_id = entity.get("order_id") or order_entity.get("id")
            payment = TeamPayment.objects.select_for_update().filter(razorpay_order_id=order_id).first()
            # A signed order event can recover an Order POST whose response was
            # lost, using the opaque receipt generated from our internal payment ID.
            receipt = order_entity.get("receipt", "")
            if not payment and receipt.startswith("sltc-team-"):
                raw_id = receipt[len("sltc-team-"):]
                if raw_id.isdigit():
                    payment = TeamPayment.objects.select_for_update().filter(pk=int(raw_id)).first()
                    if payment and not payment.razorpay_order_id:
                        if (order_entity.get("amount") != payment.amount_paise
                                or order_entity.get("currency") != payment.currency or not order_id):
                            raise ValidationError({"detail": "Razorpay order does not match the saved registration."})
                        payment.razorpay_order_id = order_id
                        payment.status = TeamPayment.Status.PENDING
                        payment.save(update_fields=["razorpay_order_id", "status", "updated_at"])
            if not payment:
                event.processed_at = timezone.now()
                event.save(update_fields=["processed_at"])
                return {"received": True, "ignored": True}
            if event_type in {"order.paid", "payment.captured"}:
                if entity.get("status") != "captured":
                    entity = payload.get("payload", {}).get("payment", {}).get("entity", entity)
                _mark_success(payment.pk, entity)
            elif event_type == "payment.failed" and payment.status not in {
                TeamPayment.Status.SUCCESSFUL, TeamPayment.Status.REFUNDED
            }:
                # This records a failed attempt only. The order/team reservation is
                # retained and retry reuses the same order; any later captured event
                # upgrades it to successful. An older failure cannot overwrite success.
                payment.status = TeamPayment.Status.FAILED
                payment.save(update_fields=["status", "updated_at"])
                HackathonRegistration.objects.filter(team=payment.team).update(
                    payment_status=HackathonRegistration.PaymentStatus.PAYMENT_FAILED
                )
            event.processed_at = timezone.now()
            event.save(update_fields=["processed_at"])
    except IntegrityError:
        return {"received": True, "duplicate": True}
    return {"received": True, "duplicate": False}


def lead_payment_report(lead, params):
    from django.db.models import Count, Sum
    payment_scope = TeamPayment.objects.all() if (lead.is_staff or lead.is_superuser) else TeamPayment.objects.filter(hackathon__created_by=lead)
    hackathon_scope = Hackathon.objects.all() if (lead.is_staff or lead.is_superuser) else Hackathon.objects.filter(created_by=lead)
    payments = payment_scope.select_related(
        "hackathon", "team", "paying_user"
    ).prefetch_related("team__memberships__user", "refunds")
    hackathon_id = params.get("hackathon")
    team_id = params.get("team")
    payment_status = params.get("status")
    if hackathon_id:
        payments = payments.filter(hackathon_id=hackathon_id)
    if team_id:
        payments = payments.filter(team_id=team_id)
    if payment_status:
        payments = payments.filter(status=payment_status)
    reservation_teams = Team.objects.filter(
        hackathon__in=hackathon_scope.filter(registration_fee_enabled=True),
        registrations__payment_status=HackathonRegistration.PaymentStatus.AWAITING_PAYMENT,
        payment__isnull=True,
    ).select_related("hackathon", "leader").prefetch_related("memberships__user").distinct()
    if hackathon_id:
        reservation_teams = reservation_teams.filter(hackathon_id=hackathon_id)
    if team_id:
        reservation_teams = reservation_teams.filter(pk=team_id)
    if payment_status and payment_status != "awaiting_payment":
        reservation_teams = reservation_teams.none()
    totals = payments.aggregate(
        successful_amount=Sum("amount_paise", filter=Q(status=TeamPayment.Status.SUCCESSFUL)),
        pending_count=Count("id", filter=Q(status__in=[TeamPayment.Status.PENDING, TeamPayment.Status.PROCESSING])),
        failed_count=Count("id", filter=Q(status__in=[TeamPayment.Status.FAILED, TeamPayment.Status.CANCELLED])),
    )
    rows = []
    for payment in payments.order_by("-created_at"):
        rows.append({
            **serialize_payment(payment),
            "team_leader": payment.team.leader.full_name,
            "members": [membership.user.full_name for membership in payment.team.memberships.all()],
            "refunds": [{
                "id": refund.pk,
                "amount_paise": refund.amount_paise,
                "status": refund.status,
                "created_at": refund.created_at,
            } for refund in payment.refunds.all()],
        })
    for team in reservation_teams.order_by("created_at"):
        member_count = team.memberships.count()
        amount = amount_to_paise(team.hackathon.registration_fee_per_person) * member_count
        rows.append({
            "id": "reservation-team-{}".format(team.pk),
            "hackathon_id": team.hackathon_id,
            "hackathon_name": team.hackathon.title,
            "team_id": team.pk,
            "team_name": team.name,
            "team_leader": team.leader.full_name,
            "members": [membership.user.full_name for membership in team.memberships.all()],
            "participant_count": member_count,
            "fee_per_person": str(team.hackathon.registration_fee_per_person),
            "amount_paise": amount,
            "currency": "INR",
            "razorpay_order_id": None,
            "razorpay_payment_id": None,
            "status": "awaiting_payment",
            "verified_reference": "",
            "created_at": team.created_at,
            "successful_at": None,
            "refunds": [],
        })
    if not payment_status or payment_status == "awaiting_payment":
        totals["pending_count"] += reservation_teams.count()
    team_query = Team.objects.filter(hackathon__in=hackathon_scope.filter(registration_fee_enabled=True))
    if hackathon_id:
        team_query = team_query.filter(hackathon_id=hackathon_id)
    return {
        "results": rows,
        "teams": list(team_query.values("id", "name").distinct().order_by("name")),
        "summary": {
            "successful_amount_paise": totals["successful_amount"] or 0,
            "pending_count": totals["pending_count"],
            "failed_count": totals["failed_count"],
        },
    }


def initiate_full_refund(payment_id, lead, reason=""):
    with transaction.atomic():
        payment = TeamPayment.objects.select_for_update().select_related(
            "hackathon", "team"
        ).get(pk=payment_id)
        if ((payment.hackathon.created_by_id != lead.id and not (lead.is_staff or lead.is_superuser))
                or (lead.role != "lead" and not (lead.is_staff or lead.is_superuser))):
            raise ValidationError({"detail": "You are not authorized to refund this payment."})
        if payment.status != TeamPayment.Status.SUCCESSFUL or not payment.razorpay_payment_id:
            raise ValidationError({"detail": "Only verified successful payments can be refunded."})
        if payment.refunds.filter(status__in=[
            TeamPaymentRefund.Status.PENDING, TeamPaymentRefund.Status.PROCESSED
        ]).exists():
            raise ValidationError({"detail": "A refund is already pending or completed for this payment."})
        refund = TeamPaymentRefund.objects.create(
            payment=payment,
            amount_paise=payment.amount_paise,
            reason=reason[:500],
            initiated_by=lead,
        )
    try:
        remote = razorpay_request("POST", "/payments/{}/refund".format(payment.razorpay_payment_id), {
            "amount": refund.amount_paise,
            "notes": {"sltc_refund_id": str(refund.pk)},
        })
    except GatewayError as exc:
        # Ambiguous responses remain pending and block another refund; reconcile
        # by webhook/provider report instead of risking a duplicate refund.
        if not exc.uncertain:
            TeamPaymentRefund.objects.filter(pk=refund.pk).update(status=TeamPaymentRefund.Status.FAILED)
        raise GatewayUnavailable(REFUND_ERROR_MESSAGES.get(exc.reason, GatewayUnavailable.default_detail)) from exc
    with transaction.atomic():
        refund = TeamPaymentRefund.objects.select_for_update().get(pk=refund.pk)
        if not remote.get("id"):
            raise GatewayUnavailable("Razorpay accepted the refund request but returned no reference. Keep it pending and reconcile before retrying.")
        refund.razorpay_refund_id = remote["id"]
        remote_status = remote.get("status")
        refund.status = (
            TeamPaymentRefund.Status.PROCESSED if remote_status == "processed"
            else TeamPaymentRefund.Status.FAILED if remote_status == "failed"
            else TeamPaymentRefund.Status.PENDING
        )
        refund.save(update_fields=["razorpay_refund_id", "status", "updated_at"])
        if refund.status == TeamPaymentRefund.Status.PROCESSED:
            TeamPayment.objects.filter(pk=payment.pk, status=TeamPayment.Status.SUCCESSFUL).update(
                status=TeamPayment.Status.REFUNDED, updated_at=timezone.now()
            )
            HackathonRegistration.objects.filter(team=payment.team).update(
                payment_status=HackathonRegistration.PaymentStatus.REFUNDED
            )
    return refund
