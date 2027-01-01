"""Single-page hackathon registration: participant details, the fee for an entry, and emailed
team invitations (create, send, resend, revoke, preview, decline).

Built on the existing Team / TeamMembership / TeamInvitation / HackathonRegistration / TeamPayment
records: a solo entry is a one-member Team with participation_type "solo"; the payable amount is
always worked out here from the confirmed memberships stored on the server.
"""
import hashlib
import logging
import secrets
from datetime import timedelta
from decimal import Decimal
from urllib.parse import quote

from django.core.mail import send_mail
from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import permissions, serializers, status
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import Hackathon, HackathonRegistration, Team, TeamInvitation, TeamMembership, User
from .permissions import IsStudent

logger = logging.getLogger(__name__)

INVITATION_DAYS = 14
YEAR_CHOICES = [("1", "1st Year"), ("2", "2nd Year"), ("3", "3rd Year"), ("4", "4th Year"), ("other", "Other")]
YEAR_LABELS = dict(YEAR_CHOICES)
BRANCH_SUGGESTIONS = [
    "CSE", "CSE (AI & ML)", "CSE (Data Science)", "CSE (Cyber Security)", "IT", "ECE", "EEE", "Civil", "Mechanical",
]
ACTIVE_STATUSES = (TeamInvitation.Status.PENDING, TeamInvitation.Status.SENT, TeamInvitation.Status.FAILED)


def digest(code):
    return hashlib.sha256(code.encode("utf-8")).hexdigest()


def host_college():
    from .certificate_render import institution

    return institution()["college"]


# ---------------------------------------------------------------- participant details

class ParticipantSerializer(serializers.Serializer):
    full_name = serializers.CharField(max_length=160, trim_whitespace=True)
    year_of_study = serializers.ChoiceField(choices=[key for key, _ in YEAR_CHOICES])
    branch = serializers.CharField(max_length=80, trim_whitespace=True)
    college = serializers.CharField(max_length=200, trim_whitespace=True)

    def validate_full_name(self, value):
        if len(value) < 2:
            raise serializers.ValidationError("Enter your full name.")
        return value


def participant_defaults(user):
    year = str(user.year_of_study) if user.year_of_study in (1, 2, 3, 4) else ""
    return {"full_name": user.full_name or "", "year_of_study": year, "branch": user.branch or "", "college": host_college()}


def resolve_participant(user, raw):
    """Validated participant details. Older clients that send none keep working: the profile
    values are stored as they are (the registration page always sends validated details)."""
    if not isinstance(raw, dict):
        defaults = participant_defaults(user)
        return {
            "full_name": defaults["full_name"][:160], "year_of_study": defaults["year_of_study"],
            "branch": defaults["branch"][:80], "college": "",
        }
    serializer = ParticipantSerializer(data=raw)
    if not serializer.is_valid():
        raise ValidationError({"participant": serializer.errors})
    return serializer.validated_data


def apply_participant(registration, details):
    registration.participant_name = details["full_name"]
    registration.participant_year = details["year_of_study"]
    registration.participant_branch = details["branch"]
    registration.participant_college = details["college"]


def participant_payload(registration, user):
    return {
        "full_name": (registration.participant_name if registration else "") or user.full_name,
        "year_of_study": registration.participant_year if registration else "",
        "year_label": YEAR_LABELS.get(registration.participant_year, "") if registration else "",
        "branch": (registration.participant_branch if registration else "") or user.branch,
        "college": registration.participant_college if registration else "",
    }


# ---------------------------------------------------------------- the fee for an entry

def per_person_fee(hackathon, participation_type):
    if participation_type == Team.ParticipationType.SOLO and hackathon.solo_registration_fee is not None:
        return Decimal(hackathon.solo_registration_fee)
    return Decimal(hackathon.registration_fee_per_person)


def legacy_single(team, hackathon, count):
    """Earlier portal versions let a one-member team pay on its own whenever solo entries were
    allowed. Entries made before this registration page (no saved participant details) keep that;
    entries made on the page choose solo or team explicitly, so a team must reach its minimum."""
    return (
        count == 1 and hackathon.allow_solo and team.participation_type == Team.ParticipationType.TEAM
        and not team.registrations.exclude(participant_college="").exists()
    )


def charged_as(team, hackathon, count):
    """A legacy one-member entry is charged as a solo entry, so it cannot undercut a solo fee."""
    if team.participation_type == Team.ParticipationType.SOLO or legacy_single(team, hackathon, count):
        return Team.ParticipationType.SOLO
    return Team.ParticipationType.TEAM


def size_problem(team, hackathon, count):
    """Why this entry cannot be paid for / confirmed yet, or "" when its size is within the rules."""
    if team.participation_type == Team.ParticipationType.SOLO:
        return "" if count == 1 else "A solo entry has exactly one participant."
    minimum = max(1, hackathon.min_team_size)
    if legacy_single(team, hackathon, count):
        return ""
    if count < minimum:
        missing = minimum - count
        return "The team needs {} more confirmed member{} (minimum {}).".format(missing, "" if missing == 1 else "s", minimum)
    if count > hackathon.max_team_size:
        return "The team has more than {} members.".format(hackathon.max_team_size)
    return ""


def team_fee(team):
    """What this entry pays: from the locked payment record once payment starts, otherwise from
    the confirmed members on the server (pending invitations are never charged)."""
    hackathon = team.hackathon
    confirmed = team.memberships.count()
    pending = active_email_invitations(team).count()
    payment = getattr(team, "payment", None)
    base = {
        "participation_type": team.participation_type,
        "fee_enabled": hackathon.registration_fee_enabled,
        "confirmed_members": confirmed,
        "pending_invitations": pending,
        "min_team_size": hackathon.min_team_size,
        "max_team_size": hackathon.max_team_size,
    }
    kind = charged_as(team, hackathon, confirmed)
    base["charged_as"] = kind
    if payment is not None:
        return dict(base, fee_per_person=str(payment.fee_per_person), charged_members=payment.participant_count,
                    amount_paise=payment.amount_paise, locked=True, payable=True, problem="")
    if not hackathon.registration_fee_enabled:
        return dict(base, fee_per_person="0.00", charged_members=confirmed, amount_paise=0, locked=False,
                    payable=False, problem=size_problem(team, hackathon, confirmed))
    fee = per_person_fee(hackathon, kind)
    charged = 1 if kind == Team.ParticipationType.SOLO else confirmed
    problem = size_problem(team, hackathon, confirmed)
    return dict(base, fee_per_person="{:.2f}".format(fee), charged_members=charged, amount_paise=int(fee * 100) * charged,
                locked=False, payable=not problem, problem=problem)


# ---------------------------------------------------------------- invitations

def active_email_invitations(team):
    return team.invitations.filter(status__in=ACTIVE_STATUSES, used_at__isnull=True, expires_at__gt=timezone.now()).exclude(email="")


def invitation_state(invitation):
    if invitation.used_at or invitation.status == TeamInvitation.Status.ACCEPTED:
        return "accepted"
    if invitation.status in (TeamInvitation.Status.DECLINED, TeamInvitation.Status.REVOKED):
        return invitation.status
    if invitation.expires_at <= timezone.now():
        return "expired"
    return invitation.status


def invitation_payload(invitation):
    return {
        "id": invitation.id,
        "email": invitation.email,
        "status": invitation_state(invitation),
        "expires_at": invitation.expires_at,
        "last_sent_at": invitation.last_sent_at,
        "send_attempts": invitation.send_attempts,
        "created_at": invitation.created_at,
        "can_resend": invitation_state(invitation) in ("pending", "sent", "failed", "expired"),
        "can_revoke": invitation_state(invitation) in ("pending", "sent", "failed"),
    }


def invite_url(code):
    from .certificate_render import public_site_url

    base = public_site_url()
    return "{}/hackathon-invite/{}".format(base, quote(code, safe="")) if base else ""


def team_changes_allowed(team):
    hackathon = team.hackathon
    if hasattr(team, "payment"):
        return "This team's roster is locked because payment has started."
    if team.participation_type == Team.ParticipationType.SOLO:
        return "This is a solo entry."
    if not hackathon.allow_teams:
        return "Team participation is disabled for this hackathon."
    if not hackathon.registration_open() and not hackathon.allow_team_changes_after_deadline:
        return "Team changes are closed for this hackathon."
    return ""


def normalise_emails(raw):
    if not isinstance(raw, list):
        raise ValidationError({"invite_emails": "Send a list of email addresses."})
    field = serializers.EmailField()
    emails, seen = [], set()
    for index, value in enumerate(raw):
        text = str(value or "").strip()
        if not text:
            continue
        try:
            email = field.run_validation(text).lower()
        except serializers.ValidationError:
            raise ValidationError({"invite_emails": "“{}” is not a valid email address.".format(text[:80])})
        if email in seen:
            raise ValidationError({"invite_emails": "{} is listed more than once.".format(email)})
        seen.add(email)
        emails.append(email)
    return emails


def create_email_invitations(team, emails, user):
    """Create invitations inside the caller's transaction (hackathon and team rows locked).
    Returns [(invitation, code)]; the emails are sent after the transaction commits."""
    if not emails:
        return []
    blocked = team_changes_allowed(team)
    if blocked:
        raise ValidationError({"invite_emails": blocked})
    hackathon = team.hackathon
    if user.email and user.email.lower() in emails:
        raise ValidationError({"invite_emails": "You are the team leader; invite your teammates, not yourself."})
    members = set(email.lower() for email in team.memberships.values_list("user__email", flat=True))
    active = set(email.lower() for email in active_email_invitations(team).values_list("email", flat=True))
    registered = set(
        email.lower() for email in HackathonRegistration.objects.filter(hackathon=hackathon, user__email__in=emails).values_list("user__email", flat=True)
    )
    for email in emails:
        if email in members:
            raise ValidationError({"invite_emails": "{} is already in this team.".format(email)})
        if email in registered:
            raise ValidationError({"invite_emails": "{} is already registered for this hackathon.".format(email)})
        if email in active:
            raise ValidationError({"invite_emails": "{} already has an active invitation. Use Resend instead.".format(email)})
    open_slots = hackathon.max_team_size - team.memberships.count() - len(active)
    if len(emails) > open_slots:
        raise ValidationError({"invite_emails": "The team can have at most {} members: {} more invitation{} allowed right now.".format(
            hackathon.max_team_size, max(0, open_slots), "" if open_slots == 1 else "s")})
    created = []
    for email in emails:
        code = secrets.token_urlsafe(18)
        invitation = TeamInvitation.objects.create(
            team=team, code_digest=digest(code), created_by=user, email=email,
            status=TeamInvitation.Status.PENDING, expires_at=timezone.now() + timedelta(days=INVITATION_DAYS),
        )
        created.append((invitation, code))
    return created


def invitation_email(invitation, code):
    team = invitation.team
    hackathon = team.hackathon
    leader = team.leader.full_name or team.leader.username
    link = invite_url(code)
    expires = timezone.localtime(invitation.expires_at).strftime("%d %B %Y, %I:%M %p")
    subject = "{} invited you to join {} for {}".format(leader, team.name, hackathon.title)
    lines = [
        "Hello,",
        "",
        "{} has invited you to join the team “{}” for {} on the SLTC Member Portal.".format(leader, team.name, hackathon.title),
        "",
        "Team size: {} to {} members. The team currently has {} confirmed member{}.".format(
            hackathon.min_team_size, hackathon.max_team_size, team.memberships.count(), "" if team.memberships.count() == 1 else "s"),
        "",
        "To accept:",
        "1. Open this link: {}".format(link) if link else "1. Sign in to the SLTC Member Portal.",
        "2. Sign in with this email address ({}). The invitation only works for this account.".format(invitation.email),
        "3. Enter your own details (name, year of study, branch and college) and choose Join team.",
        "",
        "Or enter this invitation code under Hackathons → Join an existing team:",
        "    {}".format(code),
        "",
        "This invitation expires on {} and can be used once.".format(expires),
        "You are only added to the team after you accept and complete your own registration.",
        "",
        "If you were not expecting this, you can ignore this email or decline the invitation from the link.",
        "",
        "— SLTC · Student-Led Tech Community",
    ]
    return subject, "\n".join(lines)


def send_invitation(invitation, code):
    """Send one invitation email and record the real outcome."""
    subject, body = invitation_email(invitation, code)
    try:
        sent = send_mail(subject, body, None, [invitation.email], fail_silently=False)
        ok = sent == 1
        error = "" if ok else "The mail server did not accept the message."
    except Exception as error_:  # noqa: BLE001 - any delivery failure is reported the same way
        logger.warning("Team invitation %s could not be emailed: %s", invitation.pk, error_)
        ok, error = False, "The email could not be sent. Check the address and retry."
    TeamInvitation.objects.filter(pk=invitation.pk).update(
        status=TeamInvitation.Status.SENT if ok else TeamInvitation.Status.FAILED,
        send_attempts=invitation.send_attempts + 1,
        last_sent_at=timezone.now() if ok else invitation.last_sent_at,
        last_error=error,
    )
    return ok


def send_all(created):
    results = {}
    for invitation, code in created:
        results[invitation.email] = send_invitation(invitation, code)
    return results


def locked_team(pk):
    """Lock the hackathon row, then the team (the order every roster change uses)."""
    initial = get_object_or_404(Team.objects.only("hackathon_id"), pk=pk)
    Hackathon.objects.select_for_update().get(pk=initial.hackathon_id)
    return get_object_or_404(Team.objects.select_for_update().select_related("hackathon", "leader"), pk=pk)


def can_view_team(user, team):
    return user.role == User.Role.LEAD or team.memberships.filter(user=user).exists()


class TeamInvitationsView(APIView):
    """GET the team's email invitations; POST {"emails": [...]} to invite more (leader only)."""

    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, pk):
        team = get_object_or_404(Team, pk=pk)
        if not can_view_team(request.user, team):
            raise PermissionDenied("Only this team's members can see its invitations.")
        return Response([invitation_payload(item) for item in team.invitations.exclude(email="")])

    def post(self, request, pk):
        if request.user.role != User.Role.STUDENT:
            raise PermissionDenied("Only the team leader can invite members.")
        emails = normalise_emails(request.data.get("emails"))
        if not emails:
            raise ValidationError({"invite_emails": "Enter at least one email address."})
        with transaction.atomic():
            team = locked_team(pk)
            if team.leader_id != request.user.id:
                raise PermissionDenied("Only the team leader can invite members.")
            created = create_email_invitations(team, emails, request.user)
        results = send_all(created)
        team.refresh_from_db()
        return Response({
            "sent": [email for email, ok in results.items() if ok],
            "failed": [email for email, ok in results.items() if not ok],
            "invitations": [invitation_payload(item) for item in team.invitations.exclude(email="")],
        }, status=status.HTTP_201_CREATED)


class TeamInvitationActionView(APIView):
    """Leader actions on one invitation: resend (a fresh code, the old link stops working) or revoke."""

    permission_classes = [permissions.IsAuthenticated, IsStudent]
    action = "resend"

    def post(self, request, pk):
        with transaction.atomic():
            invitation = get_object_or_404(TeamInvitation.objects.select_related("team"), pk=pk)
            team = locked_team(invitation.team_id)
            invitation = TeamInvitation.objects.select_for_update().get(pk=pk)
            if team.leader_id != request.user.id:
                raise PermissionDenied("Only the team leader can manage invitations.")
            if not invitation.email:
                raise ValidationError({"detail": "Shareable codes cannot be resent by email."})
            state = invitation_state(invitation)
            if self.action == "revoke":
                if state not in ("pending", "sent", "failed"):
                    raise ValidationError({"detail": "This invitation is no longer active."})
                invitation.status = TeamInvitation.Status.REVOKED
                invitation.save(update_fields=["status"])
                return Response(invitation_payload(invitation))
            if state not in ("pending", "sent", "failed", "expired"):
                raise ValidationError({"detail": "This invitation was {}; send a new one instead.".format(state)})
            blocked = team_changes_allowed(team)
            if blocked:
                raise ValidationError({"detail": blocked})
            if state == "expired":
                others = active_email_invitations(team).exclude(pk=invitation.pk).count()
                if team.memberships.count() + others >= team.hackathon.max_team_size:
                    raise ValidationError({"detail": "The team is full."})
            if HackathonRegistration.objects.filter(hackathon=team.hackathon, user__email__iexact=invitation.email).exists():
                raise ValidationError({"detail": "{} is already registered for this hackathon.".format(invitation.email)})
            code = secrets.token_urlsafe(18)
            invitation.code_digest = digest(code)
            invitation.expires_at = timezone.now() + timedelta(days=INVITATION_DAYS)
            invitation.status = TeamInvitation.Status.PENDING
            invitation.save(update_fields=["code_digest", "expires_at", "status"])
        ok = send_invitation(invitation, code)
        invitation.refresh_from_db()
        response = invitation_payload(invitation)
        response["sent"] = ok
        return Response(response)


def find_invitation(code, lock=False):
    """The invitation (or the team's legacy shareable code) behind ``code``."""
    code = str(code or "").strip()
    if not code or len(code) > 120:
        return None, None
    rows = TeamInvitation.objects.select_for_update() if lock else TeamInvitation.objects
    invitation = rows.select_related("team__hackathon", "team__leader").filter(code_digest=digest(code)).first()
    if invitation:
        return invitation, invitation.team
    team = Team.objects.select_related("hackathon", "leader").filter(invite_code_digest=digest(code)).first()
    return None, team


def join_problem(user, invitation, team):
    """Why ``user`` cannot join with this invitation ("" when they can)."""
    if team is None:
        return "This invitation code is invalid."
    hackathon = team.hackathon
    if invitation is not None:
        state = invitation_state(invitation)
        if state == "accepted":
            return "This invitation has already been used."
        if state == "expired":
            return "This invitation has expired. Ask the team leader to resend it."
        if state in ("declined", "revoked"):
            return "This invitation is no longer valid."
        if invitation.email and invitation.email.lower() != (user.email or "").lower():
            return "This invitation was sent to a different email address. Sign in with that account."
    if not hackathon.is_published:
        return "This hackathon is not accepting team members yet."
    blocked = team_changes_allowed(team)
    if blocked:
        return blocked
    if HackathonRegistration.objects.filter(hackathon=hackathon, user=user).exists():
        return "You are already registered for this hackathon."
    if team.memberships.count() >= hackathon.max_team_size:
        return "This team is full."
    return ""


class InvitationPreviewView(APIView):
    """What an invitation is for, before joining: only the team name, leader and size are shown."""

    permission_classes = [permissions.IsAuthenticated, IsStudent]

    def post(self, request):
        invitation, team = find_invitation(request.data.get("invite_code"))
        if team is None:
            raise ValidationError({"invite_code": "This invitation code is invalid."})
        problem = join_problem(request.user, invitation, team)
        if invitation is not None and invitation.email and invitation.email.lower() != (request.user.email or "").lower():
            # Someone else's invitation: confirm nothing about the team.
            raise ValidationError({"invite_code": problem})
        hackathon = team.hackathon
        members = team.memberships.count()
        return Response({
            "hackathon": {"id": hackathon.id, "title": hackathon.title, "registration_deadline": hackathon.registration_deadline},
            "team": {
                "name": team.name, "leader_name": team.leader.full_name or team.leader.username,
                "member_count": members, "max_team_size": hackathon.max_team_size, "min_team_size": hackathon.min_team_size,
                "spots_left": max(0, hackathon.max_team_size - members),
                "domain": team.selected_domain.name if team.selected_domain_id else None,
            },
            "invitation": {
                "personal": bool(invitation and invitation.email),
                "expires_at": invitation.expires_at if invitation else None,
                "status": invitation_state(invitation) if invitation else "shareable",
            },
            "can_join": not problem,
            "problem": problem,
        })


class InvitationDeclineView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsStudent]

    def post(self, request):
        with transaction.atomic():
            invitation, team = find_invitation(request.data.get("invite_code"), lock=True)
            if invitation is None or not invitation.email or invitation.email.lower() != (request.user.email or "").lower():
                raise ValidationError({"invite_code": "Only the invited person can decline this invitation."})
            if invitation_state(invitation) not in ("pending", "sent", "failed"):
                raise ValidationError({"invite_code": "This invitation is no longer active."})
            invitation.status = TeamInvitation.Status.DECLINED
            invitation.save(update_fields=["status"])
        return Response({"status": "declined"})


class RegistrationOptionsView(APIView):
    """Choices and prefilled details for the registration page."""

    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        return Response({
            "years": [{"value": key, "label": label} for key, label in YEAR_CHOICES],
            "branches": BRANCH_SUGGESTIONS,
            "host_college": host_college(),
            "participant": participant_defaults(request.user),
        })


def add_member(team, user, details, invitation=None):
    """Confirm ``user`` as a team member (called inside the join transaction)."""
    hackathon = team.hackathon
    TeamMembership.objects.create(team=team, hackathon=hackathon, user=user)
    registration = HackathonRegistration(
        user=user, hackathon=hackathon, team=team, team_name=team.name,
        payment_status=(HackathonRegistration.PaymentStatus.AWAITING_PAYMENT if hackathon.registration_fee_enabled
                        else HackathonRegistration.PaymentStatus.CONFIRMED),
    )
    apply_participant(registration, details)
    registration.save()
    if invitation is not None:
        invitation.used_at = timezone.now()
        invitation.status = TeamInvitation.Status.ACCEPTED
        invitation.accepted_by = user
        invitation.save(update_fields=["used_at", "status", "accepted_by"])
    return registration
