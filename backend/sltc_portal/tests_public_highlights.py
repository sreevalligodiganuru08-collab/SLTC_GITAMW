"""GET /api/public/highlights/: the homepage guide's public list of ongoing and upcoming events."""
from datetime import timedelta
from decimal import Decimal

from django.core.cache import cache
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from .models import Bootcamp, BootcampRegistration, Course, Hackathon, Team, User

URL = "/api/public/highlights/"


class PublicHighlightsTests(TestCase):
    def setUp(self):
        cache.clear()
        self.client = APIClient()
        self.lead = User.objects.create_user("plead", "plead@example.com", "SafePass!2026", role=User.Role.LEAD)
        self.now = timezone.now()

    def bootcamp(self, title, start_days, end_days, **extra):
        return Bootcamp.objects.create(
            title=title, description="Long description " * 30, created_by=self.lead, is_published=extra.pop("is_published", True),
            starts_at=self.now + timedelta(days=start_days), ends_at=self.now + timedelta(days=end_days), **extra,
        )

    def hackathon(self, title, start_days, end_days, **extra):
        return Hackathon.objects.create(
            title=title, description="A build challenge.", created_by=self.lead, is_published=extra.pop("is_published", True),
            starts_at=self.now + timedelta(days=start_days), ends_at=self.now + timedelta(days=end_days), **extra,
        )

    def get(self):
        response = self.client.get(URL)
        self.assertEqual(response.status_code, 200)
        return response.json()

    def test_anonymous_visitors_get_ongoing_and_upcoming_published_items_only(self):
        self.bootcamp("Live Bootcamp", -1, 2)
        self.bootcamp("Next Bootcamp", 5, 7)
        self.bootcamp("Past Bootcamp", -9, -3)
        self.bootcamp("Draft Bootcamp", 3, 4, is_published=False)
        self.hackathon("Next Hack", 10, 11)
        self.hackathon("Draft Hack", 10, 11, is_published=False)
        today = timezone.localdate()
        Course.objects.create(title="Running Course", description="d", created_by=self.lead, is_published=True,
                              starts_on=today - timedelta(days=3), ends_on=today + timedelta(days=30))
        Course.objects.create(title="Open Course", description="d", created_by=self.lead, is_published=True)
        Course.objects.create(title="Later Course", description="d", created_by=self.lead, is_published=True,
                              starts_on=today + timedelta(days=9))
        Course.objects.create(title="Finished Course", description="d", created_by=self.lead, is_published=True,
                              ends_on=today - timedelta(days=1))
        Course.objects.create(title="Draft Course", description="d", created_by=self.lead, is_published=False)

        data = self.get()
        self.assertEqual([b["title"] for b in data["bootcamps"]], ["Live Bootcamp", "Next Bootcamp"])
        self.assertEqual([b["phase"] for b in data["bootcamps"]], ["ongoing", "upcoming"])
        self.assertEqual([h["title"] for h in data["hackathons"]], ["Next Hack"])
        self.assertEqual({c["title"]: c["phase"] for c in data["courses"]},
                         {"Running Course": "ongoing", "Open Course": "ongoing", "Later Course": "upcoming"})

    def test_registration_state_follows_the_window_and_capacity(self):
        self.bootcamp("Open", 5, 6, registration_deadline=self.now + timedelta(days=2))
        self.bootcamp("Closed", 5, 6, registration_deadline=self.now - timedelta(hours=1))
        self.bootcamp("Not yet", 5, 6, registration_opens_at=self.now + timedelta(days=1))
        full = self.bootcamp("Full", 5, 6, max_participants=1)
        student = User.objects.create_user("pstudent", "ps@example.com", "SafePass!2026", role=User.Role.STUDENT)
        BootcampRegistration.objects.create(bootcamp=full, user=student, status=BootcampRegistration.Status.APPROVED)
        data = {b["title"]: b for b in self.get()["bootcamps"]}
        self.assertTrue(data["Open"]["registration_open"])
        self.assertFalse(data["Closed"]["registration_open"])
        self.assertFalse(data["Not yet"]["registration_open"])
        self.assertFalse(data["Full"]["registration_open"])
        self.assertTrue(data["Full"]["registration_full"])

    def test_hackathon_details_and_limits(self):
        paid = self.hackathon("Paid", 5, 6, registration_fee_enabled=True, registration_fee_per_person=Decimal("50.00"),
                              min_team_size=2, max_team_size=4, registration_limit=1)
        Team.objects.create(hackathon=paid, name="First", leader=self.lead)
        self.hackathon("Closed door", 5, 6, allow_teams=False, allow_solo=False)
        data = {h["title"]: h for h in self.get()["hackathons"]}
        self.assertEqual(data["Paid"]["fee_per_person"], "50.00")
        self.assertEqual(data["Paid"]["team_size"], {"min": 2, "max": 4})
        self.assertFalse(data["Paid"]["registration_open"])
        self.assertTrue(data["Paid"]["registration_full"])
        self.assertFalse(data["Closed door"]["registration_open"])

    def test_only_visitor_facing_fields_are_exposed(self):
        self.bootcamp("Bootcamp", 5, 6, instructor="Someone", eligibility="Only CSE")
        item = self.get()["bootcamps"][0]
        self.assertEqual(set(item), {"kind", "id", "title", "summary", "starts", "ends", "phase", "registration_open",
                                     "registration_full", "registration_deadline", "venue_or_mode"})
        self.assertLessEqual(len(item["summary"]), 180)
        self.assertTrue(item["summary"].endswith("…"))

    def test_read_only_and_works_with_a_signed_in_session(self):
        self.assertEqual(self.client.post(URL, {}).status_code, 405)
        self.client.force_login(self.lead)
        self.assertEqual(self.client.get(URL).status_code, 200)
