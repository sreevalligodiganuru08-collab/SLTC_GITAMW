"""API tests for the Bootcamps module (lead management and student workflows)."""

from datetime import timedelta
import shutil
from tempfile import mkdtemp

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from .models import Bootcamp, BootcampFeedback, BootcampRegistration, User


class BootcampApiTests(TestCase):
    def make_user(self, username, role):
        user = User.objects.create_user(
            username=username,
            email="{}@example.com".format(username),
            password="SafePass!2026",
            full_name=username.title(),
            role=role,
        )
        client = APIClient()
        client.force_authenticate(user=user)
        return user, client

    def setUp(self):
        self.lead, self.lead_client = self.make_user("bootlead", User.Role.LEAD)
        self.student, self.student_client = self.make_user("bootstudent", User.Role.STUDENT)

    def bootcamp_payload(self, **overrides):
        now = timezone.now()
        payload = {
            "title": "Web Development Bootcamp",
            "short_description": "Two days of hands-on web development.",
            "description": "Build and ship a small web application.",
            "starts_at": (now + timedelta(days=7)).isoformat(),
            "ends_at": (now + timedelta(days=8)).isoformat(),
            "registration_opens_at": (now - timedelta(days=1)).isoformat(),
            "registration_deadline": (now + timedelta(days=6)).isoformat(),
            "topics": ["React", "Django"],
            "agenda": ["Day 1: Frontend", "Day 2: Backend"],
            "instructor": "SLTC Lead",
            "venue_or_mode": "Lab 2",
            "eligibility": "CSE and IT, years 2 and 3",
            "eligible_departments": ["CSE", "IT"],
            "eligible_years": ["2", "3"],
            "max_participants": 1,
            "certificate_available": True,
            "is_published": True,
        }
        payload.update(overrides)
        return payload

    def registration_payload(self, **overrides):
        payload = {
            "student_name": "Boot Student",
            "college_id": "GITAM001",
            "department": "CSE",
            "year_of_study": "2",
            "phone_number": "9999999999",
        }
        payload.update(overrides)
        return payload

    def test_lead_creates_bootcamp_and_student_cannot(self):
        created = self.lead_client.post("/api/bootcamps/", self.bootcamp_payload(), format="json")
        self.assertEqual(created.status_code, 201, created.data)
        self.assertEqual(created.data["topics"], ["React", "Django"])
        self.assertEqual(created.data["eligible_departments"], ["CSE", "IT"])
        self.assertEqual(created.data["max_participants"], 1)

        denied = self.student_client.post("/api/bootcamps/", self.bootcamp_payload(), format="json")
        self.assertEqual(denied.status_code, 403)

        listed = self.student_client.get("/api/bootcamps/")
        self.assertEqual(listed.status_code, 200)
        self.assertIn(created.data["id"], [item["id"] for item in listed.data])

        edited = self.lead_client.patch(
            "/api/bootcamps/{}/".format(created.data["id"]), {"venue_or_mode": "Online"}, format="json"
        )
        self.assertEqual(edited.status_code, 200, edited.data)
        self.assertEqual(edited.data["venue_or_mode"], "Online")

    def test_lead_creates_bootcamp_with_banner_as_multipart(self):
        payload = self.bootcamp_payload()
        form = {key: value for key, value in payload.items() if not isinstance(value, list)}
        for key in ("topics", "agenda", "eligible_departments", "eligible_years"):
            form[key] = payload[key]
        form["banner"] = SimpleUploadedFile("banner.png", b"\x89PNG\r\n\x1a\nbanner", content_type="image/png")
        # Windows keeps a served file locked until the response is garbage collected, so the
        # temporary media folder is removed without failing on such files.
        media_root = mkdtemp()
        self.addCleanup(shutil.rmtree, media_root, True)
        with override_settings(MEDIA_ROOT=media_root):
            created = self.lead_client.post("/api/bootcamps/", form, format="multipart")
            self.assertEqual(created.status_code, 201, created.data)
            poster = self.student_client.get("/api/bootcamps/{}/banner/".format(created.data["id"]))
            self.assertEqual(poster.status_code, 200)
            self.assertEqual(poster["Content-Type"], "image/png")
            self.assertEqual(b"".join(poster.streaming_content), b"\x89PNG\r\n\x1a\nbanner")
            self.assertIn(self.client.get("/api/bootcamps/{}/banner/".format(created.data["id"])).status_code, (401, 403))
            Bootcamp.objects.filter(pk=created.data["id"]).update(is_published=False)
            self.assertEqual(self.student_client.get("/api/bootcamps/{}/banner/".format(created.data["id"])).status_code, 404)
            self.assertEqual(self.lead_client.get("/api/bootcamps/{}/banner/".format(created.data["id"])).status_code, 200)
            bad = dict(form, banner=SimpleUploadedFile("poster.gif", b"GIF89a", content_type="image/gif"))
            self.assertEqual(self.lead_client.post("/api/bootcamps/", bad, format="multipart").status_code, 400)
        self.assertEqual(created.data["topics"], ["React", "Django"])
        # The poster is private media, served through the bootcamp banner endpoint.
        self.assertNotIn("banner", created.data)
        self.assertTrue(created.data["banner_download"].startswith("/api/bootcamps/{}/banner/".format(created.data["id"])))

    def test_registration_eligibility_duplicates_review_and_capacity(self):
        bootcamp_id = self.lead_client.post("/api/bootcamps/", self.bootcamp_payload(), format="json").data["id"]
        register_url = "/api/bootcamps/{}/register/".format(bootcamp_id)

        wrong_department = self.student_client.post(
            register_url, self.registration_payload(department="MECH"), format="json"
        )
        self.assertEqual(wrong_department.status_code, 400)
        wrong_year = self.student_client.post(
            register_url, self.registration_payload(year_of_study="4"), format="json"
        )
        self.assertEqual(wrong_year.status_code, 400)

        registered = self.student_client.post(register_url, self.registration_payload(), format="json")
        self.assertEqual(registered.status_code, 201, registered.data)
        self.assertEqual(registered.data["status"], "pending")
        self.assertEqual(registered.data["college_id"], "GITAM001")

        duplicate = self.student_client.post(register_url, self.registration_payload(), format="json")
        self.assertEqual(duplicate.status_code, 400)

        lead_register = self.lead_client.post(register_url, self.registration_payload(), format="json")
        self.assertEqual(lead_register.status_code, 403)

        activity = self.student_client.get("/api/activity/")
        self.assertEqual(activity.status_code, 200)
        self.assertEqual([row["id"] for row in activity.data["bootcamps"]], [registered.data["id"]])

        detail_url = "/api/bootcamp-registrations/{}/".format(registered.data["id"])
        student_review = self.student_client.patch(detail_url, {"status": "approved"}, format="json")
        self.assertEqual(student_review.status_code, 403)

        lead_list = self.lead_client.get("/api/bootcamp-registrations/")
        self.assertEqual(lead_list.status_code, 200)
        self.assertEqual(len(lead_list.data), 1)

        approved = self.lead_client.patch(
            detail_url,
            {"status": "approved", "attendance_status": "present", "participation_status": "completed"},
            format="json",
        )
        self.assertEqual(approved.status_code, 200, approved.data)
        self.assertEqual(approved.data["status"], "approved")
        # Certificate eligibility now comes only from verified session attendance.
        self.assertFalse(approved.data["certificate_eligible"])

        _, other_client = self.make_user("secondstudent", User.Role.STUDENT)
        full = other_client.post(register_url, self.registration_payload(), format="json")
        self.assertEqual(full.status_code, 400)

    def test_registration_rejected_after_deadline(self):
        now = timezone.now()
        bootcamp = Bootcamp.objects.create(
            title="Closed bootcamp", description="Closed", starts_at=now + timedelta(days=2),
            ends_at=now + timedelta(days=3), registration_deadline=now - timedelta(minutes=1),
            is_published=True, created_by=self.lead,
        )
        response = self.student_client.post(
            "/api/bootcamps/{}/register/".format(bootcamp.pk), self.registration_payload(), format="json"
        )
        self.assertEqual(response.status_code, 400)

    def test_feedback_rules(self):
        now = timezone.now()
        ended = Bootcamp.objects.create(
            title="Finished bootcamp", description="Done", starts_at=now - timedelta(days=3),
            ends_at=now - timedelta(days=2), is_published=True, created_by=self.lead,
        )
        upcoming = Bootcamp.objects.create(
            title="Upcoming bootcamp", description="Soon", starts_at=now + timedelta(days=3),
            ends_at=now + timedelta(days=4), is_published=True, created_by=self.lead,
        )
        ratings = {"overall_rating": 5, "content_rating": 4, "instructor_rating": 5, "organization_rating": 4}

        not_registered = self.student_client.post(
            "/api/bootcamp-feedback/", dict(ratings, bootcamp=ended.pk), format="json"
        )
        self.assertEqual(not_registered.status_code, 400)

        BootcampRegistration.objects.create(
            user=self.student, bootcamp=ended, status=BootcampRegistration.Status.APPROVED
        )
        BootcampRegistration.objects.create(
            user=self.student, bootcamp=upcoming, status=BootcampRegistration.Status.APPROVED
        )
        too_early = self.student_client.post(
            "/api/bootcamp-feedback/", dict(ratings, bootcamp=upcoming.pk), format="json"
        )
        self.assertEqual(too_early.status_code, 400)

        bad_rating = self.student_client.post(
            "/api/bootcamp-feedback/", dict(ratings, bootcamp=ended.pk, overall_rating=6), format="json"
        )
        self.assertEqual(bad_rating.status_code, 400)

        submitted = self.student_client.post(
            "/api/bootcamp-feedback/", dict(ratings, bootcamp=ended.pk, comments="Great"), format="json"
        )
        self.assertEqual(submitted.status_code, 201, submitted.data)
        self.assertEqual(BootcampFeedback.objects.count(), 1)

        duplicate = self.student_client.post(
            "/api/bootcamp-feedback/", dict(ratings, bootcamp=ended.pk), format="json"
        )
        self.assertEqual(duplicate.status_code, 400)

        lead_post = self.lead_client.post(
            "/api/bootcamp-feedback/", dict(ratings, bootcamp=ended.pk), format="json"
        )
        self.assertEqual(lead_post.status_code, 403)

        _, other_client = self.make_user("otherstudent", User.Role.STUDENT)
        self.assertEqual(other_client.get("/api/bootcamp-feedback/").data, [])
        self.assertEqual(len(self.student_client.get("/api/bootcamp-feedback/").data), 1)
        self.assertEqual(len(self.lead_client.get("/api/bootcamp-feedback/").data), 1)

    def test_feedback_rejects_malformed_input_without_crashing(self):
        now = timezone.now()
        ended = Bootcamp.objects.create(
            title="Finished bootcamp", description="Done", starts_at=now - timedelta(days=3),
            ends_at=now - timedelta(days=2), is_published=True, created_by=self.lead,
        )
        BootcampRegistration.objects.create(
            user=self.student, bootcamp=ended, status=BootcampRegistration.Status.APPROVED
        )
        ratings = {"overall_rating": 5, "content_rating": 4, "instructor_rating": 5, "organization_rating": 4}

        for bad_bootcamp in ("abc", [1], None):
            response = self.student_client.post(
                "/api/bootcamp-feedback/", dict(ratings, bootcamp=bad_bootcamp), format="json"
            )
            self.assertEqual(response.status_code, 400, bad_bootcamp)

        for bad_rating in ("abc", "4.5", 4.7, None, True, "", 0, 6):
            response = self.student_client.post(
                "/api/bootcamp-feedback/", dict(ratings, bootcamp=ended.pk, content_rating=bad_rating), format="json"
            )
            self.assertEqual(response.status_code, 400, bad_rating)
            self.assertIn("between 1 and 5", response.data["detail"])
        missing = dict(ratings, bootcamp=ended.pk)
        del missing["organization_rating"]
        self.assertEqual(
            self.student_client.post("/api/bootcamp-feedback/", missing, format="json").status_code, 400
        )
        self.assertEqual(BootcampFeedback.objects.count(), 0)

        # Numeric strings, as sent by HTML forms, are still accepted.
        accepted = self.student_client.post(
            "/api/bootcamp-feedback/",
            {"bootcamp": str(ended.pk), "overall_rating": "5", "content_rating": "4",
             "instructor_rating": "3", "organization_rating": "2"},
            format="json",
        )
        self.assertEqual(accepted.status_code, 201, accepted.data)
        self.assertEqual(accepted.data["content_rating"], 4)
