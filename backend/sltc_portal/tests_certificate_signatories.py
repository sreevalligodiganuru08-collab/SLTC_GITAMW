"""The "Customize certificate" signature options shared by hackathons, bootcamps and courses."""
import base64
import shutil
from datetime import date, timedelta
from io import BytesIO
from tempfile import mkdtemp

import pymupdf
from django.test import TestCase, override_settings
from django.utils import timezone
from PIL import Image, ImageDraw
from rest_framework.test import APIClient

from .models import (
    Bootcamp, BootcampAttendance, BootcampAttendanceSession, BootcampRegistration, Certificate, CertificateSignatory, Course, User,
)


def signature_png():
    buffer = BytesIO()
    image = Image.new("RGBA", (400, 140), (255, 255, 255, 0))
    ImageDraw.Draw(image).line((20, 100, 380, 30), fill=(16, 42, 82, 255), width=6)
    image.save(buffer, format="PNG")
    return "data:image/png;base64," + base64.b64encode(buffer.getvalue()).decode("ascii")


class CertificateSignatoryTests(TestCase):
    def setUp(self):
        media_root = mkdtemp()
        self.addCleanup(shutil.rmtree, media_root, True)
        override = override_settings(MEDIA_ROOT=media_root)
        override.enable()
        self.addCleanup(override.disable)
        self.lead = User.objects.create_user(
            username="siglead", email="siglead@example.com", password="SafePass!2026",
            full_name="Signature Lead", role=User.Role.LEAD,
        )
        self.student = User.objects.create_user(
            username="sigstudent", email="sigstudent@example.com", password="SafePass!2026",
            full_name="Signature Student", role=User.Role.STUDENT, branch="CSE", year_of_study=2,
        )
        self.client = APIClient()
        self.client.force_authenticate(self.lead)

    def general_payload(self, **extra):
        payload = {
            "certificate_type": "Participation Certificate",
            "event_name": "Signature event",
            "title": "Participation Certificate",
            "issue_date": timezone.localdate().isoformat(),
            "recipients": [{"name": self.student.full_name, "user_id": self.student.id}],
        }
        payload.update(extra)
        return payload

    def test_five_signatures_are_saved_returned_and_printed(self):
        png = signature_png()
        response = self.client.post("/api/certificates/", self.general_payload(signatories=[
            {"role": "community_lead", "name": "Asha Lead", "signature_data": png},
            {"role": "community_member", "signature_data": png},
            {"role": "hod", "name": "Dr. Ravi Kumar", "department": "Computer Science and Engineering", "signature_data": png},
            {"role": "faculty_coordinator", "name": "Prof. Meena"},
            {"role": "principal", "name": "Dr. Principal", "signature_data": png},
        ]), format="json")
        self.assertEqual(response.status_code, 201, response.data)
        certificate = Certificate.objects.get(pk=response.data[0]["id"])
        rows = list(certificate.signatories.all())
        self.assertEqual([row.role for row in rows], ["community_lead", "community_member", "hod", "faculty_coordinator", "principal"])
        self.assertEqual(rows[2].designation, "Head of the Department, Computer Science and Engineering")
        self.assertTrue(rows[0].signature and rows[2].signature and rows[4].signature)
        self.assertFalse(rows[3].signature)
        # The original two text fields follow the first two choices.
        self.assertEqual((certificate.signatory_name, certificate.second_signatory_name), ("Asha Lead", "Community Member"))
        payload = response.data[0]["signatories"]
        self.assertEqual(payload[2]["department"], "Computer Science and Engineering")
        self.assertTrue(payload[0]["signature_data"].startswith("data:image/png;base64,"))
        self.assertEqual(payload[3]["signature_data"], "")

        download = self.client.get("/api/general-certificates/{}/download/".format(certificate.pk))
        self.assertEqual(download.status_code, 200)
        page = pymupdf.open(stream=download.content, filetype="pdf")[0]
        text = page.get_text()
        for expected in ("Asha Lead", "Dr. Ravi Kumar", "Prof. Meena", "Dr. Principal", "Principal",
                         "Faculty Coordinator", certificate.certificate_id):
            self.assertIn(expected, text)
        self.assertIn("Computer Science", text)
        self.assertEqual(len(page.get_image_info()), 1 + 4)  # logo + four uploaded signatures placed

    def test_invalid_signature_choices_are_refused(self):
        cases = [
            ([{"role": "hod", "name": "Dr. X"}], "department"),
            ([{"role": "dean"}], "Unknown"),
            ([{"role": "principal"}, {"role": "principal"}], "twice"),
            ([], "at least one"),
            ([{"role": "community_lead", "signature_data": "data:image/png;base64,bm90LWEtcG5n"}], "invalid"),
            ([{"role": "course_instructor"}], "Unknown"),  # instructor is for course certificates only
        ]
        for signatories, message in cases:
            response = self.client.post("/api/certificates/", self.general_payload(signatories=signatories), format="json")
            self.assertEqual(response.status_code, 400, signatories)
            self.assertIn(message, str(response.data), signatories)
        self.assertFalse(Certificate.objects.exists())
        self.assertFalse(CertificateSignatory.objects.exists())

    def test_certificates_without_choices_keep_the_original_two_signatures(self):
        response = self.client.post("/api/certificates/", self.general_payload(
            community_lead_signature_data=signature_png(),
        ), format="json")
        self.assertEqual(response.status_code, 201, response.data)
        certificate = Certificate.objects.get(pk=response.data[0]["id"])
        self.assertFalse(certificate.signatories.exists())
        self.assertTrue(certificate.community_lead_signature)
        self.assertEqual(response.data[0]["signatories"], [])
        text = pymupdf.open(stream=self.client.get(
            "/api/general-certificates/{}/download/".format(certificate.pk)).content, filetype="pdf")[0].get_text()
        self.assertIn("Community Lead", text)
        self.assertIn("Community Member", text)

    def test_bootcamp_certificate_accepts_signatures(self):
        now = timezone.now()
        bootcamp = Bootcamp.objects.create(
            title="Signature Bootcamp", description="Bootcamp", created_by=self.lead,
            starts_at=now - timedelta(days=2), ends_at=now - timedelta(days=1),
            is_published=True, certificate_available=True,
        )
        registration = BootcampRegistration.objects.create(
            bootcamp=bootcamp, user=self.student, status=BootcampRegistration.Status.APPROVED,
        )
        # Eligibility comes from verified attendance: one session, attended.
        session = BootcampAttendanceSession.objects.create(
            bootcamp=bootcamp, title="Day 1", session_date=date.today(), created_by=self.lead, join_code="SIGNCODE",
        )
        BootcampAttendance.objects.create(
            session=session, registration=registration, method=BootcampAttendance.Method.MANUAL,
            marked_by=self.lead, reason="test",
        )
        response = self.client.post("/api/certificates/", self.general_payload(
            bootcamp_id=bootcamp.id,
            signatories=[{"role": "principal", "name": "Dr. Principal"}, {"role": "hod", "department": "IT"}],
        ), format="json")
        self.assertEqual(response.status_code, 201, response.data)
        certificate = Certificate.objects.get(pk=response.data[0]["id"])
        self.assertEqual(certificate.bootcamp_id, bootcamp.id)
        self.assertEqual([row.role for row in certificate.signatories.all()], ["principal", "hod"])
        self.assertEqual(certificate.second_signatory_designation, "Head of the Department, IT")

    def test_course_certificate_accepts_signatures_including_the_instructor(self):
        course = Course.objects.create(
            title="Signature Course", description="Course", created_by=self.lead, is_published=True,
            eligible_branches=["CSE"], eligible_years=[2],
        )
        response = self.client.post("/api/courses/{}/certificates/".format(course.id), {
            "user_ids": [self.student.id],
            "signatories": [
                {"role": "course_instructor", "name": "Instructor Name", "signature_data": signature_png()},
                {"role": "hod", "name": "Dr. HOD", "department": "CSE"},
                {"role": "faculty_coordinator"},
            ],
        }, format="json")
        self.assertEqual(response.status_code, 201, response.data)
        certificate = Certificate.objects.get(course=course)
        self.assertEqual([row.role for row in certificate.signatories.all()], ["course_instructor", "hod", "faculty_coordinator"])
        self.assertEqual(certificate.signatory_designation, "Course Instructor")
        download = self.client.get("/api/course-certificates/{}/download/".format(certificate.pk))
        self.assertEqual(download.status_code, 200)
        text = pymupdf.open(stream=download.content, filetype="pdf")[0].get_text()
        self.assertIn("Instructor Name", text)
        self.assertIn("Head of the Department, CSE", text)

        refused = self.client.post("/api/courses/{}/certificates/".format(course.id), {
            "user_ids": [self.student.id], "signatories": [{"role": "hod"}],
        }, format="json")
        self.assertEqual(refused.status_code, 400)
