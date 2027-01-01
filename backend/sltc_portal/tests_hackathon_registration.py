"""Single-page hackathon registration: solo and team entries, participant details, emailed
invitations, joining by link or code, the live roster and the dynamic payment amount."""
import importlib
import re
from datetime import timedelta
from decimal import Decimal
from smtplib import SMTPException
from unittest.mock import patch

from django.apps import apps as django_apps
from django.core import mail
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from .hackathon_registration import digest, team_fee
from .models import (
    Hackathon, HackathonDomain, HackathonRegistration, Team, TeamInvitation, TeamMembership, TeamPayment, User,
)
from .serializers import HackathonSerializer

DETAILS = {"full_name": "Alice Student", "year_of_study": "2", "branch": "ECE", "college": "Example Engineering College"}


def details(name, **extra):
    return dict(DETAILS, full_name=name, **extra)


ORDERS = {}


def gateway(method, path, payload=None, *args, **kwargs):
    """A stand-in for Razorpay's test API that echoes the order it is asked to create."""
    if method == "POST" and path == "/orders":
        order = {"id": "order_test_{}".format(payload["receipt"].replace("-", "_")), "receipt": payload["receipt"],
                 "amount": payload["amount"], "currency": payload["currency"], "status": "created"}
        ORDERS[order["id"]] = order
        return order
    if path.startswith("/orders/") and "/payments" not in path:
        return ORDERS[path.split("/")[2]]
    return {"items": []}


@override_settings(
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    DEFAULT_FROM_EMAIL="portal@example.com",
    SITE_URL="https://portal.example.com",
    RAZORPAY_MODE="test", RAZORPAY_KEY_ID="rzp_test_placeholder", RAZORPAY_KEY_SECRET="test-secret-only",
    RAZORPAY_WEBHOOK_SECRET="webhook-test-secret",
)
class HackathonRegistrationTests(TestCase):
    def setUp(self):
        cache.clear()  # payment-order throttling is per test
        self.lead = User.objects.create_user(username="lead", email="lead@example.com", password="x", full_name="Lead", role=User.Role.LEAD)
        self.users = {
            name: User.objects.create_user(
                username=name, email="{}@example.com".format(name), password="x",
                full_name=name.title() + " Student", role=User.Role.STUDENT,
            )
            for name in ("alice", "bob", "cara", "dan", "erin")
        }
        self.hackathon = self.make_hackathon()
        self.client = APIClient()

    def make_hackathon(self, **extra):
        now = timezone.now()
        values = dict(
            title="Build Sprint", description="Test", created_by=self.lead,
            starts_at=now + timedelta(days=2), ends_at=now + timedelta(days=3), is_published=True,
            registration_fee_enabled=True, registration_fee_per_person=Decimal("100.00"),
            solo_registration_fee=Decimal("150.00"), allow_solo=True, allow_teams=True,
            min_team_size=2, max_team_size=4, registration_deadline=now + timedelta(days=1),
        )
        values.update(extra)
        hackathon = Hackathon.objects.create(**values)
        HackathonDomain.objects.create(hackathon=hackathon, name="Open Innovation")
        return hackathon

    def as_user(self, name):
        self.client.force_authenticate(user=self.lead if name == "lead" else self.users[name])
        return self.client

    def create_team(self, name="alice", invite_emails=(), team_name="Night Owls", hackathon=None):
        response = self.as_user(name).post(
            "/api/hackathons/{}/teams/".format((hackathon or self.hackathon).pk),
            {"participation_type": "team", "name": team_name, "participant": details(name.title()),
             "invite_emails": list(invite_emails)},
            format="json",
        )
        return response

    def code_from_email(self, message):
        return re.search(r"^    (\S+)$", message.body, re.M).group(1)

    def join(self, name, code):
        return self.as_user(name).post(
            "/api/hackathons/teams/join/", {"invite_code": code, "participant": details(name.title())}, format="json"
        )

    # ------------------------------------------------------------------ configuration

    def test_solo_fee_is_optional_and_validated(self):
        base = HackathonSerializer(self.hackathon).data
        for value, ok in ((None, True), ("80.00", True), ("0", False), ("-1", False)):
            payload = {key: base[key] for key in ("title", "description", "starts_at", "ends_at", "registration_fee_enabled",
                                                    "registration_fee_per_person", "allow_solo", "allow_teams",
                                                    "min_team_size", "max_team_size", "domain_selection_mode")}
            payload["solo_registration_fee"] = value
            payload["domains"] = ["Open Innovation"]
            payload["problem_statement_reveal_at"] = timezone.now() + timedelta(days=2)
            serializer = HackathonSerializer(instance=self.hackathon, data=payload, partial=True)
            self.assertEqual(serializer.is_valid(), ok, (value, serializer.errors))

    def test_options_prefill_the_profile_without_assuming_a_branch(self):
        self.users["alice"].branch = ""
        self.users["alice"].year_of_study = 3
        self.users["alice"].save()
        data = self.as_user("alice").get("/api/hackathon-registration/options/").data
        self.assertEqual(data["participant"]["full_name"], "Alice Student")
        self.assertEqual(data["participant"]["year_of_study"], "3")
        self.assertEqual(data["participant"]["branch"], "")
        self.assertIn("other", [row["value"] for row in data["years"]])

    # ------------------------------------------------------------------ solo

    def test_solo_registration_saves_details_and_charges_the_solo_fee(self):
        response = self.as_user("alice").post(
            "/api/hackathons/{}/teams/".format(self.hackathon.pk),
            {"participation_type": "solo", "participant": details("Alice Verified", year_of_study="other", branch="Biotech")},
            format="json",
        )
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data["participation_type"], "solo")
        self.assertNotIn("invite_code", response.data)
        self.assertEqual(TeamInvitation.objects.filter(team_id=response.data["id"]).count(), 0)
        registration = HackathonRegistration.objects.get(user=self.users["alice"], hackathon=self.hackathon)
        self.assertEqual((registration.participant_name, registration.participant_year, registration.participant_branch),
                         ("Alice Verified", "other", "Biotech"))
        self.users["alice"].refresh_from_db()
        self.assertEqual(self.users["alice"].full_name, "Alice Student")  # the profile is not rewritten
        self.assertEqual(response.data["fee"]["amount_paise"], 15000)
        self.assertTrue(response.data["fee"]["payable"])
        with patch("sltc_portal.payments.razorpay_request", side_effect=gateway):
            paid = self.client.post("/api/teams/{}/payment/order/".format(response.data["id"]),
                                    {"expected_amount_paise": 15000}, format="json")
        self.assertEqual(paid.status_code, 200, paid.data)
        self.assertEqual(paid.data["payment"]["amount_paise"], 15000)
        self.assertEqual(paid.data["payment"]["participant_count"], 1)
        # a solo entry cannot invite anyone
        invited = self.client.post("/api/teams/{}/invitations/".format(response.data["id"]), {"emails": ["bob@example.com"]}, format="json")
        self.assertEqual(invited.status_code, 400)

    def test_solo_uses_the_per_person_fee_when_no_solo_fee_is_set(self):
        hackathon = self.make_hackathon(title="No solo rate", solo_registration_fee=None)
        response = self.as_user("alice").post("/api/hackathons/{}/teams/".format(hackathon.pk),
                                              {"participation_type": "solo", "participant": DETAILS}, format="json")
        self.assertEqual(response.data["fee"]["amount_paise"], 10000)

    def test_participation_mode_is_enforced(self):
        team_only = self.make_hackathon(title="Teams only", allow_solo=False)
        solo_only = self.make_hackathon(title="Solo only", allow_teams=False, min_team_size=1, max_team_size=1)
        client = self.as_user("alice")
        solo = client.post("/api/hackathons/{}/teams/".format(team_only.pk), {"participation_type": "solo", "participant": DETAILS}, format="json")
        self.assertEqual(solo.status_code, 400)
        team = client.post("/api/hackathons/{}/teams/".format(solo_only.pk),
                           {"participation_type": "team", "name": "X", "participant": DETAILS}, format="json")
        self.assertEqual(team.status_code, 400)
        self.assertEqual(Team.objects.filter(hackathon__in=[team_only, solo_only]).count(), 0)

    def test_participant_details_are_validated_on_the_server(self):
        for bad in ({"year_of_study": "7"}, {"college": ""}, {"branch": "  "}, {"full_name": "A"}):
            response = self.as_user("alice").post(
                "/api/hackathons/{}/teams/".format(self.hackathon.pk),
                {"participation_type": "solo", "participant": dict(DETAILS, **bad)}, format="json",
            )
            self.assertEqual(response.status_code, 400, bad)
            self.assertIn("participant", response.data)
        self.assertFalse(HackathonRegistration.objects.filter(hackathon=self.hackathon).exists())

    def test_duplicate_participant_and_closed_deadline_are_rejected(self):
        self.assertEqual(self.create_team().status_code, 201)
        again = self.as_user("alice").post("/api/hackathons/{}/teams/".format(self.hackathon.pk),
                                           {"participation_type": "solo", "participant": DETAILS}, format="json")
        self.assertEqual(again.status_code, 400)
        closed = self.make_hackathon(title="Closed", registration_deadline=timezone.now() - timedelta(minutes=1))
        late = self.as_user("bob").post("/api/hackathons/{}/teams/".format(closed.pk),
                                        {"participation_type": "solo", "participant": DETAILS}, format="json")
        self.assertEqual(late.status_code, 400)

    # ------------------------------------------------------------------ create a team + invitations

    def test_create_team_emails_each_invitee_a_personal_link(self):
        response = self.create_team(invite_emails=["Bob@Example.com", "cara@example.com"])
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(sorted(response.data["invitations_sent"]), ["bob@example.com", "cara@example.com"])
        self.assertEqual(len(mail.outbox), 2)
        message = mail.outbox[0]
        self.assertIn("Night Owls", message.subject)
        for text in ("Build Sprint", "Night Owls", "Alice Student", "https://portal.example.com/hackathon-invite/", "expires", "2 to 4 members"):
            self.assertIn(text, message.body)
        code = self.code_from_email(message)
        self.assertIn(code, message.body.split("hackathon-invite/")[1].split()[0])
        invitation = TeamInvitation.objects.get(code_digest=digest(code))
        self.assertEqual(invitation.status, TeamInvitation.Status.SENT)
        self.assertEqual(invitation.send_attempts, 1)
        self.assertNotIn(code, str(TeamInvitation.objects.values()))  # only the digest is stored
        # invited is not confirmed
        team = Team.objects.get(pk=response.data["id"])
        fee = team_fee(team)
        self.assertEqual((fee["confirmed_members"], fee["pending_invitations"]), (1, 2))
        self.assertFalse(fee["payable"])
        roster = response.data["roster"]
        self.assertEqual([(row["role"], row["status"]) for row in roster], [("leader", "confirmed")])
        self.assertEqual(sorted(item["status"] for item in response.data["invitations"]), ["sent", "sent"])

    def test_invitation_emails_are_validated(self):
        HackathonRegistration.objects.create(user=self.users["dan"], hackathon=self.hackathon, team_name="Other")
        cases = [
            (["not-an-email"], "valid email"),
            (["bob@example.com", "BOB@example.com"], "more than once"),
            (["alice@example.com"], "leader"),
            (["dan@example.com"], "already registered"),
            (["bob@example.com", "cara@example.com", "erin@example.com", "x@example.com"], "at most 4"),
        ]
        for emails, message in cases:
            response = self.create_team(invite_emails=emails)
            self.assertEqual(response.status_code, 400, emails)
            self.assertIn(message, str(response.data))
        self.assertFalse(Team.objects.filter(hackathon=self.hackathon).exists())  # nothing half-created
        self.assertEqual(len(mail.outbox), 0)

    def test_more_invitations_respect_active_ones_and_capacity(self):
        team_id = self.create_team(invite_emails=["bob@example.com"]).data["id"]
        url = "/api/teams/{}/invitations/".format(team_id)
        again = self.client.post(url, {"emails": ["bob@example.com"]}, format="json")
        self.assertEqual(again.status_code, 400)
        self.assertIn("already has an active invitation", str(again.data))
        more = self.client.post(url, {"emails": ["cara@example.com", "dan@example.com"]}, format="json")
        self.assertEqual(more.status_code, 201, more.data)
        full = self.client.post(url, {"emails": ["erin@example.com"]}, format="json")
        self.assertEqual(full.status_code, 400)
        # only the leader may invite
        self.assertEqual(self.join("bob", self.code_from_email(mail.outbox[0])).status_code, 201)
        stranger = self.as_user("bob").post(url, {"emails": ["erin@example.com"]}, format="json")
        self.assertEqual(stranger.status_code, 403)

    def test_failed_email_is_reported_and_resend_rotates_the_code(self):
        with patch("sltc_portal.hackathon_registration.send_mail", side_effect=SMTPException("down")):
            response = self.create_team(invite_emails=["bob@example.com"])
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["invitations_failed"], ["bob@example.com"])
        self.assertEqual(response.data["invitations_sent"], [])
        invitation = TeamInvitation.objects.get(email="bob@example.com")
        self.assertEqual(invitation.status, TeamInvitation.Status.FAILED)
        self.assertTrue(invitation.last_error)
        self.assertIsNone(invitation.last_sent_at)
        old_digest = invitation.code_digest
        resent = self.client.post("/api/team-invitations/{}/resend/".format(invitation.pk), {}, format="json")
        self.assertEqual(resent.status_code, 200, resent.data)
        self.assertTrue(resent.data["sent"])
        self.assertEqual(resent.data["status"], "sent")
        invitation.refresh_from_db()
        self.assertNotEqual(invitation.code_digest, old_digest)
        self.assertEqual(TeamInvitation.objects.filter(email="bob@example.com").count(), 1)  # no duplicate invite
        self.assertEqual(invitation.send_attempts, 2)
        # another student cannot resend or revoke
        self.assertEqual(self.as_user("cara").post("/api/team-invitations/{}/revoke/".format(invitation.pk)).status_code, 403)

    # ------------------------------------------------------------------ joining

    def test_join_through_the_emailed_link_confirms_the_member(self):
        self.create_team(invite_emails=["bob@example.com"])
        code = self.code_from_email(mail.outbox[0])
        preview = self.as_user("bob").post("/api/hackathons/teams/invitation/", {"invite_code": code}, format="json")
        self.assertEqual(preview.status_code, 200, preview.data)
        self.assertEqual(preview.data["team"]["name"], "Night Owls")
        self.assertEqual(preview.data["team"]["leader_name"], "Alice Student")
        self.assertTrue(preview.data["can_join"])
        self.assertNotIn("email", str(preview.data["team"]))
        # someone else learns nothing about the team
        other = self.as_user("cara").post("/api/hackathons/teams/invitation/", {"invite_code": code}, format="json")
        self.assertEqual(other.status_code, 400)
        self.assertNotIn("Night Owls", str(other.data))
        self.assertEqual(self.join("cara", code).status_code, 400)
        joined = self.join("bob", code)
        self.assertEqual(joined.status_code, 201, joined.data)
        self.assertEqual(joined.data["member_count"], 2)
        invitation = TeamInvitation.objects.get(email="bob@example.com")
        self.assertEqual((invitation.status, invitation.accepted_by_id), (TeamInvitation.Status.ACCEPTED, self.users["bob"].id))
        self.assertEqual(HackathonRegistration.objects.get(user=self.users["bob"]).participant_name, "Bob")
        roster = {row["full_name"]: row for row in joined.data["roster"]}
        self.assertEqual(roster["Bob"]["status"], "confirmed")
        self.assertEqual(roster["Bob"]["branch"], "ECE")
        self.assertEqual(roster["Bob"]["year_label"], "2nd Year")
        self.assertEqual(roster["Bob"]["role"], "member")
        # a used invitation cannot be reused
        reused = self.join("bob", code)
        self.assertEqual(reused.status_code, 400)
        self.assertIn("already been used", str(reused.data))

    def test_join_by_entering_the_shareable_code(self):
        code = self.create_team().data["invite_code"]
        joined = self.join("cara", code)
        self.assertEqual(joined.status_code, 201, joined.data)
        self.assertEqual(self.join("dan", code).status_code, 400)  # one-time

    def test_invalid_expired_revoked_and_declined_codes(self):
        self.create_team(invite_emails=["bob@example.com", "cara@example.com"])
        bob_code, cara_code = (self.code_from_email(message) for message in mail.outbox)
        self.assertIn("invalid", str(self.join("bob", "not-a-real-code").data))
        TeamInvitation.objects.filter(email="bob@example.com").update(expires_at=timezone.now() - timedelta(minutes=1))
        self.assertIn("expired", str(self.join("bob", bob_code).data))
        invitation = TeamInvitation.objects.get(email="bob@example.com")
        self.assertEqual(self.as_user("alice").post("/api/team-invitations/{}/resend/".format(invitation.pk)).status_code, 200)
        self.assertIn("expired", str(self.join("bob", bob_code).data))  # the old code stays dead after a resend
        declined = self.as_user("cara").post("/api/hackathons/teams/invitation/decline/", {"invite_code": cara_code}, format="json")
        self.assertEqual(declined.status_code, 200)
        self.assertIn("no longer valid", str(self.join("cara", cara_code).data))
        new_bob_code = self.code_from_email(mail.outbox[-1])
        revoked = self.as_user("alice").post("/api/team-invitations/{}/revoke/".format(invitation.pk))
        self.assertEqual(revoked.status_code, 200)
        self.assertIn("no longer valid", str(self.join("bob", new_bob_code).data))
        self.assertEqual(Team.objects.get(name="Night Owls").memberships.count(), 1)

    def test_full_team_locked_team_and_closed_registration_block_joining(self):
        hackathon = self.make_hackathon(title="Small", max_team_size=2)
        created = self.create_team(hackathon=hackathon, invite_emails=["bob@example.com"])
        bob_code = self.code_from_email(mail.outbox[0])
        shareable = created.data["invite_code"]
        self.assertEqual(self.join("cara", shareable).status_code, 201)
        full = self.join("bob", bob_code)
        self.assertEqual(full.status_code, 400)
        self.assertIn("full", str(full.data))

        team_id = self.create_team(name="dan", team_name="Lockers", invite_emails=["erin@example.com"]).data["id"]
        erin_code = self.code_from_email(mail.outbox[-1])
        team = Team.objects.get(pk=team_id)
        TeamPayment.objects.create(hackathon=self.hackathon, team=team, paying_user=self.users["dan"],
                                   fee_per_person=Decimal("100"), participant_count=1, amount_paise=10000)
        locked = self.join("erin", erin_code)
        self.assertEqual(locked.status_code, 400)
        self.assertIn("locked", str(locked.data))
        more = self.as_user("dan").post("/api/teams/{}/invitations/".format(team_id), {"emails": ["x@example.com"]}, format="json")
        self.assertEqual(more.status_code, 400)

        self.create_team(name="bob", team_name="Late")
        late_code = self.as_user("bob").post("/api/teams/{}/invite/".format(Team.objects.get(name="Late").pk)).data["invite_code"]
        Hackathon.objects.filter(pk=self.hackathon.pk).update(registration_deadline=timezone.now() - timedelta(minutes=1))
        self.assertIn("closed", str(self.join("erin", late_code).data))

    def test_roster_is_only_shown_to_team_members_and_leads(self):
        team_id = self.create_team(invite_emails=["bob@example.com"]).data["id"]
        self.assertEqual(self.as_user("cara").get("/api/teams/{}/invitations/".format(team_id)).status_code, 403)
        self.assertEqual(self.as_user("cara").get("/api/hackathons/{}/teams/".format(self.hackathon.pk)).data, [])
        lead_view = self.as_user("lead").get("/api/hackathons/{}/teams/".format(self.hackathon.pk)).data
        self.assertEqual(lead_view[0]["roster"][0]["college"], "Example Engineering College")
        self.assertEqual(lead_view[0]["invitations"][0]["email"], "bob@example.com")
        self.assertEqual(lead_view[0]["fee"]["pending_invitations"], 1)
        registrations = self.as_user("lead").get("/api/hackathon-registrations/")
        self.assertEqual(registrations.status_code, 200)
        rows = registrations.data["results"] if isinstance(registrations.data, dict) else registrations.data
        self.assertEqual(rows[0]["participant_branch"], "ECE")
        self.assertEqual(self.as_user("cara").get("/api/hackathon-registrations/").status_code, 403)

    # ------------------------------------------------------------------ payment

    def build_team(self, size, hackathon=None):
        hackathon = hackathon or self.hackathon
        names = list(self.users)[:size]
        created = self.create_team(name=names[0], hackathon=hackathon, invite_emails=["{}@example.com".format(n) for n in names[1:]])
        self.assertEqual(created.status_code, 201, created.data)
        for message, name in zip(mail.outbox[-(size - 1):] if size > 1 else [], names[1:]):
            self.assertEqual(self.join(name, self.code_from_email(message)).status_code, 201)
        self.as_user(names[0])
        return created.data["id"]

    @patch("sltc_portal.payments.razorpay_request", side_effect=gateway)
    def test_team_amount_follows_confirmed_members(self, request):
        for size, hackathon in ((2, self.hackathon), (3, self.make_hackathon(title="Three")), (4, self.make_hackathon(title="Max"))):
            with self.subTest(size=size):
                team_id = self.build_team(size, hackathon)
                fee = self.client.get("/api/hackathons/{}/teams/".format(hackathon.pk)).data[0]["fee"]
                self.assertEqual((fee["charged_members"], fee["amount_paise"], fee["payable"]), (size, size * 10000, True))
                paid = self.client.post("/api/teams/{}/payment/order/".format(team_id), {"expected_amount_paise": size * 10000}, format="json")
                self.assertEqual(paid.status_code, 200, paid.data)
                self.assertEqual(paid.data["payment"]["participant_count"], size)
                self.assertEqual(request.call_args_list[-1].args[2]["amount"], size * 10000)

    @patch("sltc_portal.payments.razorpay_request", side_effect=gateway)
    def test_pending_invites_are_not_charged_and_a_short_team_cannot_pay(self, request):
        team_id = self.create_team(invite_emails=["bob@example.com", "cara@example.com"]).data["id"]
        blocked = self.client.post("/api/teams/{}/payment/order/".format(team_id), {}, format="json")
        self.assertEqual(blocked.status_code, 400)
        self.assertIn("1 more confirmed member", str(blocked.data))
        request.assert_not_called()
        self.assertEqual(self.join("bob", self.code_from_email(mail.outbox[0])).status_code, 201)
        self.as_user("alice")
        fee = team_fee(Team.objects.get(pk=team_id))
        self.assertEqual((fee["confirmed_members"], fee["pending_invitations"], fee["amount_paise"]), (2, 1, 20000))

    @patch("sltc_portal.payments.razorpay_request", side_effect=gateway)
    def test_stale_amount_is_refused_and_payment_locks_the_roster(self, request):
        team_id = self.build_team(2)
        stale = self.client.post("/api/teams/{}/payment/order/".format(team_id), {"expected_amount_paise": 30000}, format="json")
        self.assertEqual(stale.status_code, 409)
        self.assertFalse(TeamPayment.objects.filter(team_id=team_id).exists())
        request.assert_not_called()
        first = self.client.post("/api/teams/{}/payment/order/".format(team_id), {"expected_amount_paise": 20000}, format="json")
        self.assertEqual(first.status_code, 200, first.data)
        # a second attempt reuses the same order and amount
        second = self.client.post("/api/teams/{}/payment/order/".format(team_id), {"expected_amount_paise": 20000}, format="json")
        self.assertEqual(second.status_code, 200, second.data)
        self.assertEqual(TeamPayment.objects.filter(team_id=team_id).count(), 1)
        locked = self.client.post("/api/teams/{}/invitations/".format(team_id), {"emails": ["cara@example.com"]}, format="json")
        self.assertEqual(locked.status_code, 400)
        fee = team_fee(Team.objects.get(pk=team_id))
        self.assertTrue(fee["locked"])
        self.assertEqual(fee["amount_paise"], 20000)

    def test_only_the_leader_can_start_payment(self):
        team_id = self.build_team(2)
        response = self.as_user("bob").post("/api/teams/{}/payment/order/".format(team_id), {}, format="json")
        self.assertIn(response.status_code, (400, 403))
        self.assertFalse(TeamPayment.objects.filter(team_id=team_id).exists())

    # ------------------------------------------------------------------ compatibility

    @patch("sltc_portal.payments.razorpay_request", side_effect=gateway)
    def test_existing_one_member_entries_still_pay_as_solo(self, request):
        team = Team.objects.create(hackathon=self.hackathon, name="Legacy", leader=self.users["erin"])
        TeamMembership.objects.create(team=team, hackathon=self.hackathon, user=self.users["erin"])
        HackathonRegistration.objects.create(user=self.users["erin"], hackathon=self.hackathon, team=team, team_name="Legacy")
        fee = team_fee(team)
        self.assertTrue(fee["payable"])
        self.assertEqual(fee["amount_paise"], 15000)  # charged as solo, never below the solo fee
        self.as_user("erin")
        paid = self.client.post("/api/teams/{}/payment/order/".format(team.pk), {}, format="json")
        self.assertEqual(paid.status_code, 200, paid.data)
        # a team made on the new page must reach its minimum instead
        new_team = self.create_team(name="dan", team_name="New").data
        self.assertFalse(new_team["fee"]["payable"])

    def test_register_without_participant_details_still_works(self):
        response = self.as_user("alice").post("/api/hackathons/{}/teams/".format(self.hackathon.pk), {"name": "Old client"}, format="json")
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(HackathonRegistration.objects.get(user=self.users["alice"]).participant_name, "Alice Student")

    def test_migration_labels_existing_rows_without_changing_anything_else(self):
        migration = importlib.import_module("sltc_portal.migrations.0030_hackathon_registration_details")
        solo_only = self.make_hackathon(title="Old solo", allow_teams=False, min_team_size=1, max_team_size=1)
        old_solo = Team.objects.create(hackathon=solo_only, name="Alice (solo)", leader=self.users["alice"])
        TeamMembership.objects.create(team=old_solo, hackathon=solo_only, user=self.users["alice"])
        kept = Team.objects.create(hackathon=self.hackathon, name="Real team", leader=self.users["bob"])
        used = TeamInvitation.objects.create(team=kept, code_digest="a" * 64, created_by=self.users["bob"],
                                             expires_at=timezone.now(), used_at=timezone.now())
        migration.label_existing_rows(django_apps, None)
        old_solo.refresh_from_db()
        kept.refresh_from_db()
        used.refresh_from_db()
        self.assertEqual(old_solo.participation_type, "solo")
        self.assertEqual(kept.participation_type, "team")
        self.assertEqual(used.status, "accepted")
        self.assertEqual(Team.objects.count(), 2)
