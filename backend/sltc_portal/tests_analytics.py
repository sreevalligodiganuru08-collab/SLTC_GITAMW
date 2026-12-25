from datetime import datetime, timedelta, timezone as dt_timezone
from unittest import mock, skipUnless

from django.db import connection
from django.db.models import Count
from django.db.models.functions import TruncMonth
from django.test import TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from rest_framework.test import APIClient

from .models import Hackathon, HackathonRegistration, User

FIXED_NOW = datetime(2027, 2, 15, 12, 0, tzinfo=dt_timezone.utc)

# UTC registration times -> calendar month in India (UTC+05:30).
REGISTRATIONS_UTC = [
    datetime(2026, 8, 1, 9, 0),     # older than 180 days: excluded
    datetime(2026, 11, 10, 8, 0),   # Nov 2026
    datetime(2026, 11, 30, 19, 0),  # 1 Dec 00:30 IST -> Dec 2026
    datetime(2026, 12, 31, 18, 0),  # 31 Dec 23:30 IST -> Dec 2026
    datetime(2026, 12, 31, 18, 45), # 1 Jan 2027 00:15 IST -> Jan 2027 (year transition)
    datetime(2027, 1, 5, 6, 0),     # Jan 2027
    datetime(2027, 1, 20, 23, 0),   # 21 Jan 04:30 IST -> Jan 2027
    datetime(2027, 2, 1, 10, 0),    # Feb 2027
]
EXPECTED_MONTHS = [
    {"month": "Nov 2026", "total": 1},
    {"month": "Dec 2026", "total": 2},
    {"month": "Jan 2027", "total": 3},
    {"month": "Feb 2027", "total": 1},
]
RESPONSE_KEYS = {
    "students", "courses", "bootcamp_registrations", "hackathon_registrations",
    "hackathon_submissions", "hackathons_total", "hackathons_active", "hackathons_upcoming",
    "hackathon_teams", "pending_hackathon_reviews", "published_hackathon_results",
    "registrations_by_month", "hackathon_participation_by_domain", "hackathon_submission_statuses",
}


@override_settings(TIME_ZONE="Asia/Kolkata", USE_TZ=True)
class AnalyticsRegistrationsByMonthTests(TestCase):
    def setUp(self):
        self.lead = User.objects.create_user(
            username="analyticslead", email="analyticslead@example.com", password="SafePass!2026",
            full_name="Analytics Lead", role=User.Role.LEAD,
        )
        self.client = APIClient()
        self.client.force_authenticate(user=self.lead)
        hackathon = Hackathon.objects.create(
            title="Analytics test", description="Test only.", created_by=self.lead,
            starts_at=FIXED_NOW, ends_at=FIXED_NOW + timedelta(days=1), is_published=True,
        )
        for index, registered_at in enumerate(REGISTRATIONS_UTC):
            student = User.objects.create_user(
                username="analytics{}".format(index), email="analytics{}@example.com".format(index),
                password="SafePass!2026", full_name="Student {}".format(index), role=User.Role.STUDENT,
            )
            registration = HackathonRegistration.objects.create(
                user=student, hackathon=hackathon, team_name="Team {}".format(index)
            )
            # registered_at is auto_now_add, so set it explicitly afterwards.
            HackathonRegistration.objects.filter(pk=registration.pk).update(
                registered_at=registered_at.replace(tzinfo=dt_timezone.utc)
            )

    def get_analytics(self):
        with mock.patch("django.utils.timezone.now", return_value=FIXED_NOW):
            with CaptureQueriesContext(connection) as queries:
                response = self.client.get("/api/analytics/")
        return response, queries

    def test_registrations_are_grouped_by_indian_calendar_month(self):
        response, _ = self.get_analytics()
        self.assertEqual(response.status_code, 200, getattr(response, "data", None))
        self.assertEqual(response.data["registrations_by_month"], EXPECTED_MONTHS)

    def test_response_structure_is_unchanged(self):
        response, _ = self.get_analytics()
        self.assertEqual(set(response.data), RESPONSE_KEYS)
        for item in response.data["registrations_by_month"]:
            self.assertEqual(set(item), {"month", "total"})
            self.assertIsInstance(item["month"], str)
            self.assertIsInstance(item["total"], int)
        self.assertEqual(response.data["hackathon_registrations"], len(REGISTRATIONS_UTC))

    def test_no_database_time_zone_conversion_is_needed(self):
        # MySQL needs its time zone tables for CONVERT_TZ with a named zone; the view must not use it.
        response, queries = self.get_analytics()
        self.assertEqual(response.status_code, 200)
        self.assertFalse([q["sql"] for q in queries.captured_queries if "CONVERT_TZ" in q["sql"].upper()])

    @skipUnless(connection.vendor == "sqlite", "SQLite can run the original TruncMonth query for comparison.")
    def test_totals_match_the_original_truncmonth_query(self):
        original = HackathonRegistration.objects.filter(
            registered_at__gte=FIXED_NOW - timedelta(days=180)
        ).annotate(month=TruncMonth("registered_at")).values("month").annotate(
            total=Count("id")
        ).order_by("month")
        original_months = [{"month": row["month"].strftime("%b %Y"), "total": row["total"]} for row in original]
        response, _ = self.get_analytics()
        self.assertEqual(original_months, EXPECTED_MONTHS)
        self.assertEqual(response.data["registrations_by_month"], original_months)
