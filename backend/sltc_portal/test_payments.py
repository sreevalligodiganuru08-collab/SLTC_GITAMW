import hashlib
import hmac
import json
from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch

from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from .models import (
    Hackathon,
    HackathonDomain,
    HackathonRegistration,
    Team,
    TeamInvitation,
    TeamMembership,
    TeamPayment,
    TeamPaymentRefund,
    User,
)
from .payments import (
    GatewayError,
    PaymentOrderInProgress,
    amount_to_paise,
    create_or_reuse_order,
    reconcile_payment,
    process_webhook,
    verify_checkout,
    initiate_full_refund,
    lead_payment_report,
)
from .serializers import HackathonSerializer
from rest_framework.test import APIClient


@override_settings(
    RAZORPAY_MODE="test",
    RAZORPAY_KEY_ID="rzp_test_placeholder",
    RAZORPAY_KEY_SECRET="test-secret-only",
    RAZORPAY_WEBHOOK_SECRET="webhook-test-secret",
)
class TeamPaymentServiceTests(TestCase):
    def setUp(self):
        self.leader = User.objects.create_user(
            username="leader", email="leader@example.com", password="test-password",
            full_name="Team Lead", role=User.Role.STUDENT,
        )
        self.member = User.objects.create_user(
            username="member", email="member@example.com", password="test-password",
            full_name="Team Member", role=User.Role.STUDENT,
        )
        now = timezone.now()
        self.hackathon = Hackathon.objects.create(
            title="Paid sprint", description="Test event", created_by=self.leader,
            starts_at=now - timedelta(minutes=1), ends_at=now + timedelta(days=1),
            is_published=True, registration_fee_enabled=True,
            registration_fee_per_person=Decimal("125.50"), min_team_size=2,
            max_team_size=4,
        )
        self.team = Team.objects.create(
            hackathon=self.hackathon, name="Test team", leader=self.leader,
        )
        for user in (self.leader, self.member):
            TeamMembership.objects.create(team=self.team, hackathon=self.hackathon, user=user)
            HackathonRegistration.objects.create(
                user=user, hackathon=self.hackathon, team=self.team,
                team_name=self.team.name,
                payment_status=HackathonRegistration.PaymentStatus.AWAITING_PAYMENT,
            )

    def test_decimal_fee_is_converted_to_integer_paise(self):
        self.assertEqual(amount_to_paise(Decimal("125.50")), 12550)
        self.assertEqual(amount_to_paise(Decimal("100")) * 4, 40000)
        with self.assertRaises(ValidationError):
            amount_to_paise(Decimal("0"))
        for invalid in ("not-a-fee", Decimal("NaN"), None):
            with self.subTest(invalid=invalid), self.assertRaises(ValidationError):
                amount_to_paise(invalid)

    @patch("sltc_portal.payments.razorpay_request")
    def test_order_amount_comes_from_roster_and_retry_reuses_single_order(self, request):
        request.side_effect = [
            {"id": "order_test_123", "receipt": "sltc-team-1", "amount": 25100, "currency": "INR", "status": "created"},
            {"id": "order_test_123", "receipt": "sltc-team-1", "amount": 25100, "currency": "INR", "status": "created"},
            {"items": []},
        ]
        first, created = create_or_reuse_order(self.team.pk, self.leader)
        second, created_again = create_or_reuse_order(self.team.pk, self.leader)
        self.assertTrue(created)
        self.assertFalse(created_again)
        self.assertEqual(first.pk, second.pk)
        self.assertEqual(first.amount_paise, 25100)
        self.assertEqual(first.participant_count, 2)
        self.assertEqual(TeamPayment.objects.filter(team=self.team).count(), 1)
        self.assertEqual(request.call_count, 3)
        first_request = request.call_args_list[0]
        self.assertEqual(first_request.args[:2], ("POST", "/orders"))
        self.assertEqual(first_request.args[2]["amount"], 25100)
        self.assertEqual(first_request.args[2]["currency"], "INR")

    @patch("sltc_portal.payments.razorpay_request")
    def test_create_join_and_pay_snapshots_the_actual_team_roster(self, request):
        now = timezone.now()
        hackathon = Hackathon.objects.create(
            title="Full flow sprint", description="Mocked payment flow",
            created_by=self.leader, starts_at=now - timedelta(minutes=1),
            ends_at=now + timedelta(days=1), is_published=True,
            registration_fee_enabled=True,
            registration_fee_per_person=Decimal("125.50"),
            min_team_size=2, max_team_size=4,
        )
        domain = HackathonDomain.objects.create(
            hackathon=hackathon, name="Artificial Intelligence"
        )
        invitees = [User.objects.create_user(
            username="flow-student-{}".format(index),
            email="flow-student-{}@example.com".format(index),
            password="test-password", full_name="Flow Student {}".format(index),
            role=User.Role.STUDENT,
        ) for index in (1, 2, 3)]
        client = APIClient()
        client.force_authenticate(user=invitees[0])
        created = client.post(
            "/api/hackathons/{}/teams/".format(hackathon.pk),
            {"name": "Three person team", "selected_domain_ids": [domain.pk]},
            format="json",
        )
        self.assertEqual(created.status_code, 201, created.data)
        team_id = created.data["id"]
        invite_code = created.data["invite_code"]

        for index, invitee in enumerate(invitees[1:], start=1):
            client.force_authenticate(user=invitee)
            joined = client.post(
                "/api/hackathons/teams/join/", {"invite_code": invite_code}, format="json"
            )
            self.assertEqual(joined.status_code, 201, joined.data)
            self.assertEqual(joined.data["member_count"], index + 1)
            if index < len(invitees) - 1:
                client.force_authenticate(user=invitees[0])
                new_invite = client.post(
                    "/api/teams/{}/invite/".format(team_id), {}, format="json"
                )
                self.assertEqual(new_invite.status_code, 200, new_invite.data)
                invite_code = new_invite.data["invite_code"]

        request.return_value = {
            "id": "order_test_full_flow", "amount": 37650,
            "receipt": "sltc-team-1", "currency": "INR", "status": "created",
        }
        client.force_authenticate(user=invitees[0])
        order_response = client.post(
            "/api/teams/{}/payment/order/".format(team_id), {}, format="json"
        )
        self.assertEqual(order_response.status_code, 200, order_response.data)
        self.assertEqual(order_response.data["payment"]["participant_count"], 3)
        self.assertEqual(order_response.data["payment"]["amount_paise"], 37650)
        self.assertEqual(order_response.data["payment"]["currency"], "INR")
        self.assertEqual(order_response.data["payment"]["razorpay_order_id"], "order_test_full_flow")
        request.assert_called_once()
        self.assertEqual(request.call_args.args[:2], ("POST", "/orders"))
        self.assertEqual(request.call_args.args[2]["amount"], 37650)
        self.assertEqual(request.call_args.args[2]["currency"], "INR")
        self.assertEqual(TeamPayment.objects.filter(team_id=team_id).count(), 1)

    @patch("sltc_portal.payments.razorpay_request")
    def test_checkout_signature_alone_does_not_confirm_without_captured_provider_state(self, request):
        payment = TeamPayment.objects.create(
            hackathon=self.hackathon, team=self.team, paying_user=self.leader,
            fee_per_person=Decimal("125.50"), participant_count=2,
            amount_paise=25100, razorpay_order_id="order_test_123",
        )
        secret = "test-secret-only"
        payment_id = "pay_test_123"
        signature = hmac.new(
            secret.encode(), b"order_test_123|pay_test_123", hashlib.sha256
        ).hexdigest()
        request.return_value = {
            "id": payment_id, "order_id": "order_test_123", "amount": 25100,
            "currency": "INR", "status": "captured",
        }
        verified = verify_checkout(payment, "order_test_123", payment_id, signature)
        self.assertEqual(verified.status, TeamPayment.Status.SUCCESSFUL)
        self.assertEqual(HackathonRegistration.objects.filter(
            team=self.team, payment_status=HackathonRegistration.PaymentStatus.CONFIRMED
        ).count(), 2)

    @patch("sltc_portal.payments.razorpay_request")
    def test_invalid_checkout_signatures_and_malformed_ids_do_not_call_gateway(self, request):
        payment = TeamPayment.objects.create(
            hackathon=self.hackathon, team=self.team, paying_user=self.leader,
            fee_per_person=Decimal("125.50"), participant_count=2,
            amount_paise=25100, razorpay_order_id="order_test_123",
        )
        cases = [
            ("order_test_123", "pay_test_123", "invalid-signature"),
            ("order_test_other", "pay_test_123", "signature"),
            (["order_test_123"], "pay_test_123", "signature"),
            ("order_test_123", {"bad": "id"}, "signature"),
            ("order_test_123", "pay_test_123", ["bad-signature"]),
        ]
        for order_id, payment_id, signature in cases:
            with self.subTest(order_id=type(order_id).__name__, payment_id=type(payment_id).__name__):
                with self.assertRaises(ValidationError):
                    verify_checkout(payment, order_id, payment_id, signature)
        request.assert_not_called()

    @patch("sltc_portal.payments.razorpay_request")
    def test_captured_amount_and_currency_must_match_the_order(self, request):
        payment = TeamPayment.objects.create(
            hackathon=self.hackathon, team=self.team, paying_user=self.leader,
            fee_per_person=Decimal("125.50"), participant_count=2,
            amount_paise=25100, razorpay_order_id="order_test_123",
        )
        signature = hmac.new(
            b"test-secret-only", b"order_test_123|pay_test_123", hashlib.sha256
        ).hexdigest()
        responses = [
            {"id": "pay_test_123", "order_id": "order_test_123", "amount": 25101,
             "currency": "INR", "status": "captured"},
            {"id": "pay_test_123", "order_id": "order_test_123", "amount": 25100,
             "currency": "USD", "status": "captured"},
        ]
        for response in responses:
            request.return_value = response
            with self.assertRaises(ValidationError):
                verify_checkout(payment, "order_test_123", "pay_test_123", signature)
            payment.refresh_from_db()
            self.assertEqual(payment.status, TeamPayment.Status.PENDING)
            self.assertEqual(HackathonRegistration.objects.filter(
                team=self.team, payment_status=HackathonRegistration.PaymentStatus.CONFIRMED
            ).count(), 0)

    @patch("sltc_portal.payments.razorpay_request")
    def test_repeated_valid_checkout_callback_is_idempotent(self, request):
        payment = TeamPayment.objects.create(
            hackathon=self.hackathon, team=self.team, paying_user=self.leader,
            fee_per_person=Decimal("125.50"), participant_count=2,
            amount_paise=25100, razorpay_order_id="order_test_123",
        )
        signature = hmac.new(
            b"test-secret-only", b"order_test_123|pay_test_123", hashlib.sha256
        ).hexdigest()
        request.return_value = {
            "id": "pay_test_123", "order_id": "order_test_123", "amount": 25100,
            "currency": "INR", "status": "captured",
        }
        verify_checkout(payment, "order_test_123", "pay_test_123", signature)
        verify_checkout(payment, "order_test_123", "pay_test_123", signature)
        payment.refresh_from_db()
        self.assertEqual(payment.status, TeamPayment.Status.SUCCESSFUL)
        self.assertEqual(payment.verified_reference, "pay_test_123")
        self.assertEqual(TeamPayment.objects.filter(team=self.team).count(), 1)
        self.assertEqual(HackathonRegistration.objects.filter(
            team=self.team, payment_status=HackathonRegistration.PaymentStatus.CONFIRMED
        ).count(), 2)
        self.assertEqual(request.call_count, 2)

    def test_webhook_signature_idempotency_and_late_failed_event(self):
        payment = TeamPayment.objects.create(
            hackathon=self.hackathon, team=self.team, paying_user=self.leader,
            fee_per_person=Decimal("125.50"), participant_count=2,
            amount_paise=25100, razorpay_order_id="order_test_123",
        )
        body = json.dumps({
            "event": "payment.captured",
            "payload": {"payment": {"entity": {
                "id": "pay_test_123", "order_id": "order_test_123",
                "amount": 25100, "currency": "INR", "status": "captured",
            }}},
        }).encode()
        signature = hmac.new(b"webhook-test-secret", body, hashlib.sha256).hexdigest()
        first = process_webhook(body, "evt_capture_1", signature)
        duplicate = process_webhook(body, "evt_capture_1", signature)
        self.assertFalse(first["duplicate"])
        self.assertTrue(duplicate["duplicate"])
        self.assertEqual(TeamPayment.objects.get(pk=payment.pk).status, TeamPayment.Status.SUCCESSFUL)

        failed_body = json.dumps({
            "event": "payment.failed",
            "payload": {"payment": {"entity": {
                "id": "pay_test_old", "order_id": "order_test_123", "status": "failed",
            }}},
        }).encode()
        failed_signature = hmac.new(b"webhook-test-secret", failed_body, hashlib.sha256).hexdigest()
        process_webhook(failed_body, "evt_failure_late", failed_signature)
        self.assertEqual(TeamPayment.objects.get(pk=payment.pk).status, TeamPayment.Status.SUCCESSFUL)

    def test_invalid_webhook_signature_is_rejected(self):
        with self.assertRaises(ValidationError):
            process_webhook(b'{"event":"payment.captured"}', "evt_bad", "bad")

    @patch("sltc_portal.payments.razorpay_request")
    def test_authorized_lead_can_issue_one_verified_full_refund(self, request):
        lead = User.objects.create_user(
            username="eventlead", email="eventlead@example.com", password="test-password",
            full_name="Event Lead", role=User.Role.LEAD,
        )
        self.hackathon.created_by = lead
        self.hackathon.save(update_fields=["created_by"])
        payment = TeamPayment.objects.create(
            hackathon=self.hackathon, team=self.team, paying_user=self.leader,
            fee_per_person=Decimal("125.50"), participant_count=2,
            amount_paise=25100, razorpay_order_id="order_test_123",
            razorpay_payment_id="pay_test_123", status=TeamPayment.Status.SUCCESSFUL,
        )
        request.return_value = {"id": "rfnd_test_123", "status": "processed", "amount": 25100}
        refund = initiate_full_refund(payment.pk, lead, "Duplicate event")
        self.assertEqual(refund.status, TeamPaymentRefund.Status.PROCESSED)
        self.assertEqual(TeamPayment.objects.get(pk=payment.pk).status, TeamPayment.Status.REFUNDED)
        with self.assertRaises(ValidationError):
            initiate_full_refund(payment.pk, lead, "Try twice")
        self.assertEqual(request.call_count, 1)

    def test_lead_report_only_includes_owned_verified_successful_collections(self):
        lead = User.objects.create_user(
            username="reportlead", email="reportlead@example.com", password="test-password",
            full_name="Report Lead", role=User.Role.LEAD,
        )
        self.hackathon.created_by = lead
        self.hackathon.save(update_fields=["created_by"])
        TeamPayment.objects.create(
            hackathon=self.hackathon, team=self.team, paying_user=self.leader,
            fee_per_person=Decimal("125.50"), participant_count=2,
            amount_paise=25100, razorpay_order_id="order_test_123",
            razorpay_payment_id="pay_test_123", status=TeamPayment.Status.SUCCESSFUL,
        )
        report = lead_payment_report(lead, {})
        self.assertEqual(report["summary"]["successful_amount_paise"], 25100)
        self.assertEqual(report["summary"]["pending_count"], 0)
        self.assertEqual(report["results"][0]["verified_reference"], "")

    def test_processed_refund_webhook_cannot_be_overwritten_by_late_failure(self):
        payment = TeamPayment.objects.create(
            hackathon=self.hackathon, team=self.team, paying_user=self.leader,
            fee_per_person=Decimal("125.50"), participant_count=2,
            amount_paise=25100, razorpay_order_id="order_test_123",
            razorpay_payment_id="pay_test_123", status=TeamPayment.Status.SUCCESSFUL,
        )
        refund = TeamPaymentRefund.objects.create(
            payment=payment, amount_paise=25100, initiated_by=self.leader,
        )
        processed = json.dumps({"event": "refund.processed", "payload": {"refund": {"entity": {
            "id": "rfnd_test_123", "payment_id": "pay_test_123", "amount": 25100,
            "status": "processed", "notes": {"sltc_refund_id": str(refund.pk)},
        }}}}).encode()
        signature = hmac.new(b"webhook-test-secret", processed, hashlib.sha256).hexdigest()
        process_webhook(processed, "evt_refund_processed", signature)
        late_failure = json.dumps({"event": "refund.failed", "payload": {"refund": {"entity": {
            "id": "rfnd_test_123", "payment_id": "pay_test_123", "amount": 25100,
            "status": "failed", "notes": {"sltc_refund_id": str(refund.pk)},
        }}}}).encode()
        signature = hmac.new(b"webhook-test-secret", late_failure, hashlib.sha256).hexdigest()
        process_webhook(late_failure, "evt_refund_failed_late", signature)
        refund.refresh_from_db()
        payment.refresh_from_db()
        self.assertEqual(refund.status, TeamPaymentRefund.Status.PROCESSED)
        self.assertEqual(payment.status, TeamPayment.Status.REFUNDED)
        self.assertEqual(HackathonRegistration.objects.filter(
            team=self.team, payment_status=HackathonRegistration.PaymentStatus.REFUNDED
        ).count(), 2)

    def test_pending_paid_team_reservation_consumes_maximum_team_slot(self):
        self.hackathon.registration_limit = 1
        self.hackathon.save(update_fields=["registration_limit"])
        HackathonDomain.objects.create(hackathon=self.hackathon, name="Artificial Intelligence")
        other = User.objects.create_user(
            username="other", email="other@example.com", password="test-password",
            full_name="Other Student", role=User.Role.STUDENT,
        )
        client = APIClient()
        client.force_authenticate(user=other)
        response = client.post(
            "/api/hackathons/{}/teams/".format(self.hackathon.pk),
            {"name": "Second team", "selected_domain_ids": []}, format="json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(Team.objects.filter(hackathon=self.hackathon).count(), 1)

    def test_lead_report_includes_reserved_teams_before_first_order(self):
        lead = User.objects.create_user(
            username="reservationlead", email="reservationlead@example.com",
            password="test-password", full_name="Reservation Lead", role=User.Role.LEAD,
        )
        self.hackathon.created_by = lead
        self.hackathon.save(update_fields=["created_by"])
        TeamPayment.objects.create(
            hackathon=self.hackathon, team=self.team, paying_user=self.leader,
            fee_per_person=Decimal("125.50"), participant_count=2, amount_paise=25100,
            razorpay_order_id="order_test_paid_report", razorpay_payment_id="pay_test_paid_report",
            status=TeamPayment.Status.SUCCESSFUL,
        )
        team = Team.objects.create(
            hackathon=self.hackathon, name="Reserved team", leader=User.objects.create_user(
                username="reservation-student", email="reservation-student@example.com",
                password="test-password", full_name="Reservation Student", role=User.Role.STUDENT,
            ),
        )
        TeamMembership.objects.create(team=team, hackathon=self.hackathon, user=team.leader)
        HackathonRegistration.objects.create(
            user=team.leader, hackathon=self.hackathon, team=team, team_name=team.name,
            payment_status=HackathonRegistration.PaymentStatus.AWAITING_PAYMENT,
        )
        report = lead_payment_report(lead, {})
        reservation = next(row for row in report["results"] if row["team_id"] == team.pk)
        self.assertEqual(reservation["status"], "awaiting_payment")
        self.assertEqual(reservation["amount_paise"], 12550)
        self.assertEqual(report["summary"]["pending_count"], 1)

    def test_only_team_leader_can_create_an_order_and_nonmember_cannot_view_it(self):
        client = APIClient()
        client.force_authenticate(user=self.member)
        response = client.post("/api/teams/{}/payment/order/".format(self.team.pk), {}, format="json")
        self.assertEqual(response.status_code, 400)
        self.assertFalse(TeamPayment.objects.filter(team=self.team).exists())
        outsider = User.objects.create_user(
            username="outsider", email="outsider@example.com", password="test-password",
            full_name="Outside Student", role=User.Role.STUDENT,
        )
        client.force_authenticate(user=outsider)
        response = client.get("/api/teams/{}/payment/status/".format(self.team.pk))
        self.assertEqual(response.status_code, 404)

    def test_team_roster_and_leadership_lock_after_payment_record_is_created(self):
        invite_code = "unused-invite-code"
        TeamInvitation.objects.create(
            team=self.team,
            code_digest=hashlib.sha256(invite_code.encode()).hexdigest(),
            created_by=self.leader,
            expires_at=timezone.now() + timedelta(days=14),
        )
        TeamPayment.objects.create(
            hackathon=self.hackathon, team=self.team, paying_user=self.leader,
            fee_per_person=Decimal("125.50"), participant_count=2, amount_paise=25100,
        )
        outsider = User.objects.create_user(
            username="roster-outsider", email="roster-outsider@example.com",
            password="test-password", full_name="Roster Outsider", role=User.Role.STUDENT,
        )
        client = APIClient()
        client.force_authenticate(user=outsider)
        join_response = client.post(
            "/api/hackathons/teams/join/", {"invite_code": invite_code}, format="json"
        )
        self.assertEqual(join_response.status_code, 400)
        self.assertEqual(self.team.memberships.count(), 2)
        self.assertFalse(HackathonRegistration.objects.filter(
            hackathon=self.hackathon, user=outsider
        ).exists())

        client.force_authenticate(user=self.leader)
        invite_response = client.post(
            "/api/teams/{}/invite/".format(self.team.pk), {}, format="json"
        )
        self.assertEqual(invite_response.status_code, 400)

    @patch("sltc_portal.payments.razorpay_request")
    def test_abandoned_checkout_remains_pending_and_is_reconciled_without_new_order(self, request):
        payment = TeamPayment.objects.create(
            hackathon=self.hackathon, team=self.team, paying_user=self.leader,
            fee_per_person=Decimal("125.50"), participant_count=2, amount_paise=25100,
            razorpay_order_id="order_test_abandoned", status=TeamPayment.Status.PENDING,
        )
        request.side_effect = [
            {"id": "order_test_abandoned", "receipt": "sltc-team-1", "amount": 25100, "currency": "INR", "status": "created"},
            {"items": []},
        ]
        reconciled = reconcile_payment(payment)
        self.assertEqual(reconciled.status, TeamPayment.Status.PENDING)
        self.assertEqual(reconciled.razorpay_order_id, "order_test_abandoned")
        self.assertEqual(HackathonRegistration.objects.filter(
            team=self.team, payment_status=HackathonRegistration.PaymentStatus.CONFIRMED
        ).count(), 0)
        request.reset_mock()
        request.side_effect = [
            {"id": "order_test_abandoned", "receipt": "sltc-team-1", "amount": 25100, "currency": "INR", "status": "created"},
            {"items": []},
        ]
        reused, created = create_or_reuse_order(self.team.pk, self.leader)
        self.assertFalse(created)
        self.assertEqual(reused.pk, payment.pk)
        self.assertEqual(reused.razorpay_order_id, "order_test_abandoned")
        self.assertEqual(request.call_count, 2)
        self.assertEqual(HackathonRegistration.objects.filter(
            team=self.team, payment_status=HackathonRegistration.PaymentStatus.AWAITING_PAYMENT
        ).count(), 2)

    @patch("sltc_portal.payments.razorpay_request")
    def test_signed_capture_webhook_recovers_order_when_create_response_was_lost(self, request):
        payment = TeamPayment.objects.create(
            hackathon=self.hackathon, team=self.team, paying_user=self.leader,
            fee_per_person=Decimal("125.50"), participant_count=2, amount_paise=25100,
            status=TeamPayment.Status.PROCESSING,
        )
        order_id = "order_test_recovered"
        body = json.dumps({
            "event": "payment.captured",
            "payload": {
                "payment": {"entity": {
                    "id": "pay_test_recovered", "order_id": order_id,
                    "amount": 25100, "currency": "INR", "status": "captured",
                }},
                "order": {"entity": {
                    "id": order_id, "receipt": "sltc-team-{}".format(payment.pk),
                    "amount": 25100, "currency": "INR",
                }},
            },
        }).encode()
        signature = hmac.new(b"webhook-test-secret", body, hashlib.sha256).hexdigest()
        process_webhook(body, "evt_recover_order", signature)
        payment.refresh_from_db()
        self.assertEqual(payment.razorpay_order_id, order_id)
        self.assertEqual(payment.status, TeamPayment.Status.SUCCESSFUL)

    @patch("sltc_portal.payments.razorpay_request")
    def test_order_paid_event_reconciles_captured_payment_before_confirmation(self, request):
        payment = TeamPayment.objects.create(
            hackathon=self.hackathon, team=self.team, paying_user=self.leader,
            fee_per_person=Decimal("125.50"), participant_count=2, amount_paise=25100,
            status=TeamPayment.Status.PROCESSING,
        )
        order_id = "order_test_orderpaid"
        request.return_value = {"items": [{
            "id": "pay_test_orderpaid", "order_id": order_id, "amount": 25100,
            "currency": "INR", "status": "captured",
        }]}
        body = json.dumps({"event": "order.paid", "payload": {"order": {"entity": {
            "id": order_id, "receipt": "sltc-team-{}".format(payment.pk),
            "amount": 25100, "currency": "INR", "status": "paid",
        }}}}).encode()
        signature = hmac.new(b"webhook-test-secret", body, hashlib.sha256).hexdigest()
        process_webhook(body, "evt_order_paid_reconcile", signature)
        payment.refresh_from_db()
        self.assertEqual(payment.status, TeamPayment.Status.SUCCESSFUL)
        self.assertEqual(payment.razorpay_order_id, order_id)
        request.assert_called_once_with("GET", "/orders/{}/payments".format(order_id))

    @patch("sltc_portal.payments.razorpay_request")
    def test_definitively_failed_attempt_can_retry_the_same_order(self, request):
        payment = TeamPayment.objects.create(
            hackathon=self.hackathon, team=self.team, paying_user=self.leader,
            fee_per_person=Decimal("125.50"), participant_count=2,
            amount_paise=25100, razorpay_order_id="order_test_retry",
            status=TeamPayment.Status.FAILED,
        )
        request.side_effect = [
            {"id": "order_test_retry", "receipt": "sltc-team-1", "amount": 25100, "currency": "INR", "status": "attempted"},
            {"items": [{"id": "pay_test_failed", "status": "failed"}]},
        ]
        reused, created = create_or_reuse_order(self.team.pk, self.leader)
        self.assertFalse(created)
        self.assertEqual(reused.pk, payment.pk)
        self.assertEqual(reused.razorpay_order_id, "order_test_retry")
        self.assertEqual(request.call_count, 2)

    @patch("sltc_portal.payments.razorpay_request")
    def test_fee_change_does_not_reprice_or_disable_an_existing_order(self, request):
        payment = TeamPayment.objects.create(
            hackathon=self.hackathon, team=self.team, paying_user=self.leader,
            fee_per_person=Decimal("125.50"), participant_count=2,
            amount_paise=25100, razorpay_order_id="order_test_snapshot",
        )
        self.hackathon.registration_fee_per_person = Decimal("200.00")
        self.hackathon.registration_fee_enabled = False
        self.hackathon.save(update_fields=["registration_fee_per_person", "registration_fee_enabled"])
        request.side_effect = [
            {"id": "order_test_snapshot", "receipt": "sltc-team-1", "amount": 25100, "currency": "INR", "status": "attempted"},
            {"items": []},
        ]
        reused, created = create_or_reuse_order(self.team.pk, self.leader)
        self.assertFalse(created)
        self.assertEqual(reused.amount_paise, 25100)
        self.assertEqual(reused.fee_per_person, Decimal("125.50"))

    def test_disabling_fee_confirms_only_reservations_without_an_order_snapshot(self):
        HackathonDomain.objects.create(hackathon=self.hackathon, name="Artificial Intelligence")
        TeamPayment.objects.create(
            hackathon=self.hackathon, team=self.team, paying_user=self.leader,
            fee_per_person=Decimal("125.50"), participant_count=2,
            amount_paise=25100, razorpay_order_id="order_test_keep",
        )
        other = User.objects.create_user(
            username="free-after-toggle", email="free-toggle@example.com",
            password="test-password", full_name="Free After Toggle", role=User.Role.STUDENT,
        )
        free_team = Team.objects.create(
            hackathon=self.hackathon, name="No order team", leader=other,
        )
        TeamMembership.objects.create(team=free_team, hackathon=self.hackathon, user=other)
        registration = HackathonRegistration.objects.create(
            user=other, hackathon=self.hackathon, team=free_team, team_name=free_team.name,
            payment_status=HackathonRegistration.PaymentStatus.AWAITING_PAYMENT,
        )
        serializer = HackathonSerializer(
            self.hackathon, data={
                "registration_fee_enabled": False,
                "problem_statement_reveal_at": self.hackathon.starts_at,
            }, partial=True,
        )
        self.assertTrue(serializer.is_valid(), serializer.errors)
        serializer.save()
        registration.refresh_from_db()
        self.assertEqual(registration.payment_status, HackathonRegistration.PaymentStatus.CONFIRMED)
        self.assertEqual(HackathonRegistration.objects.filter(
            team=self.team, payment_status=HackathonRegistration.PaymentStatus.AWAITING_PAYMENT
        ).count(), 2)

    @patch("sltc_portal.payments.razorpay_request")
    def test_ambiguous_order_timeout_recovers_existing_order_by_receipt(self, request):
        request.side_effect = GatewayError("timeout", uncertain=True)
        with self.assertRaises(Exception):
            create_or_reuse_order(self.team.pk, self.leader)
        payment = TeamPayment.objects.get(team=self.team)
        self.assertEqual(payment.status, TeamPayment.Status.PROCESSING)
        self.assertIsNone(payment.razorpay_order_id)
        with self.assertRaises(PaymentOrderInProgress):
            create_or_reuse_order(self.team.pk, self.leader)
        self.assertEqual(request.call_count, 2)

        TeamPayment.objects.filter(pk=payment.pk).update(
            updated_at=timezone.now() - timedelta(minutes=2)
        )
        recovered_order = {
            "id": "order_test_recovered_retry", "receipt": "sltc-team-{}".format(payment.pk),
            "amount": 25100, "currency": "INR", "status": "created",
        }
        request.reset_mock()
        request.side_effect = [
            {"items": [recovered_order]}, recovered_order, {"items": []},
        ]
        recovered, created = create_or_reuse_order(self.team.pk, self.leader)
        self.assertFalse(created)
        self.assertEqual(recovered.razorpay_order_id, recovered_order["id"])
        self.assertEqual(recovered.status, TeamPayment.Status.PENDING)
        self.assertEqual(request.call_args_list[0].args[:2], ("GET", "/orders?receipt=sltc-team-{}&count=100".format(payment.pk)))
        self.assertFalse(any(call.args[:2] == ("POST", "/orders") for call in request.call_args_list))

    @patch("sltc_portal.payments.razorpay_request")
    def test_order_timeout_recovers_order_created_before_response_was_lost(self, request):
        order = {
            "id": "order_test_lost_response", "receipt": "sltc-team-1",
            "amount": 25100, "currency": "INR", "status": "created",
        }
        request.side_effect = [
            GatewayError("timeout", uncertain=True),
            {"items": [order]}, order, {"items": []},
        ]
        payment, created = create_or_reuse_order(self.team.pk, self.leader)
        self.assertFalse(created)
        self.assertEqual(payment.status, TeamPayment.Status.PENDING)
        self.assertEqual(payment.razorpay_order_id, order["id"])
        self.assertEqual(request.call_args_list[0].args[:2], ("POST", "/orders"))
        self.assertEqual(request.call_args_list[1].args[:2], ("GET", "/orders?receipt=sltc-team-1&count=100"))
        self.assertEqual(request.call_count, 4)

    @patch("sltc_portal.payments.razorpay_request")
    def test_stale_processing_payment_creates_order_only_when_receipt_is_absent(self, request):
        payment = TeamPayment.objects.create(
            hackathon=self.hackathon, team=self.team, paying_user=self.leader,
            fee_per_person=Decimal("125.50"), participant_count=2, amount_paise=25100,
            status=TeamPayment.Status.PROCESSING,
        )
        TeamPayment.objects.filter(pk=payment.pk).update(
            updated_at=timezone.now() - timedelta(minutes=2)
        )
        order = {
            "id": "order_test_new_retry", "receipt": "sltc-team-{}".format(payment.pk),
            "amount": 25100, "currency": "INR", "status": "created",
        }
        request.side_effect = [{"items": []}, order]
        recovered, created = create_or_reuse_order(self.team.pk, self.leader)
        self.assertFalse(created)
        self.assertEqual(recovered.razorpay_order_id, order["id"])
        self.assertEqual(recovered.status, TeamPayment.Status.PENDING)
        self.assertEqual(request.call_args_list[0].args[:2], ("GET", "/orders?receipt=sltc-team-{}&count=100".format(payment.pk)))
        self.assertEqual(request.call_args_list[1].args[:2], ("POST", "/orders"))
        self.assertEqual(request.call_args_list[1].args[2]["receipt"], "sltc-team-{}".format(payment.pk))
