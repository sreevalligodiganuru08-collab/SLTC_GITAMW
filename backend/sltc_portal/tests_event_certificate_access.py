"""Who may read hackathon, bootcamp and general certificate records.

GET /api/certificates/<id>/ and the PDF download follow each event's existing management rules;
the public verification endpoint is unchanged.
"""
import shutil
from datetime import timedelta
from tempfile import mkdtemp

from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from .models import Bootcamp, Certificate, Hackathon, User

PASSWORD = "SafePass!2026"


class EventCertificateAccessTests(TestCase):
    def setUp(self):
        media_root = mkdtemp()
        self.addCleanup(shutil.rmtree, media_root, True)
        override = override_settings(MEDIA_ROOT=media_root)
        override.enable()
        self.addCleanup(override.disable)
        self.hackathon_lead = self.user("ahacklead", User.Role.LEAD)
        self.bootcamp_lead = self.user("abootlead", User.Role.LEAD)
        self.unrelated = self.user("aunrelated", User.Role.LEAD)
        self.attendance_admin = self.user("aattendance", User.Role.LEAD, is_staff=True)
        self.superuser = self.user("asuper", User.Role.LEAD, is_superuser=True, is_staff=True)
        self.student = self.user("astudent", User.Role.STUDENT)
        self.other_student = self.user("astudent2", User.Role.STUDENT)
        now = timezone.now()
        self.hackathon = Hackathon.objects.create(
            title="Access Hackathon", description="Hackathon", created_by=self.hackathon_lead, is_published=True,
            registration_opens_at=now - timedelta(days=5), starts_at=now - timedelta(days=2), ends_at=now - timedelta(days=1),
        )
        self.bootcamp = Bootcamp.objects.create(
            title="Access Bootcamp", description="Bootcamp", created_by=self.bootcamp_lead,
            starts_at=now - timedelta(days=2), ends_at=now - timedelta(days=1), is_published=True, certificate_available=True,
        )
        self.hackathon_certificate = self.certificate("SLTC-202601-ACCESSHACK", hackathon=self.hackathon, created_by=self.hackathon_lead)
        self.bootcamp_certificate = self.certificate("SLTC-202601-ACCESSBOOT", bootcamp=self.bootcamp, created_by=self.bootcamp_lead)
        # Issued by an attendance administrator on someone else's bootcamp.
        self.admin_issued = self.certificate("SLTC-202601-ACCESSADMN", bootcamp=self.bootcamp, created_by=self.attendance_admin)
        self.general_certificate = self.certificate("SLTC-202601-ACCESSGENL", created_by=self.unrelated)
        self.draft = self.certificate("SLTC-202601-ACCESSDRFT", hackathon=self.hackathon, created_by=self.hackathon_lead, status=Certificate.Status.DRAFT)

    def user(self, username, role, **extra):
        user = User.objects.create_user(
            username=username, email="{}@example.com".format(username), password=PASSWORD,
            full_name=username.title() + " Person", role=role, branch="CSE", year_of_study=2,
        )
        for key, value in extra.items():
            setattr(user, key, value)
        if extra:
            user.save()
        return user

    def certificate(self, certificate_id, status=Certificate.Status.PUBLISHED, **extra):
        return Certificate.objects.create(
            certificate_id=certificate_id, recipient=self.student, recipient_name=self.student.full_name,
            certificate_type="Participation", event_name="Access Event", title="Certificate of Participation",
            status=status, **extra,
        )

    def get(self, user, certificate):
        client = APIClient()
        client.force_authenticate(user)
        detail = client.get("/api/certificates/{}/".format(certificate.id)).status_code
        download = client.get("/api/general-certificates/{}/download/".format(certificate.id)).status_code
        return detail, download

    def test_hackathon_certificates(self):
        self.assertEqual(self.get(self.hackathon_lead, self.hackathon_certificate), (200, 200))
        self.assertEqual(self.get(self.superuser, self.hackathon_certificate), (200, 200))
        self.assertEqual(self.get(self.unrelated, self.hackathon_certificate), (404, 404))
        self.assertEqual(self.get(self.bootcamp_lead, self.hackathon_certificate), (404, 404))
        # Attendance administrators manage bootcamps, not hackathons.
        self.assertEqual(self.get(self.attendance_admin, self.hackathon_certificate), (404, 404))

    def test_bootcamp_certificates(self):
        for certificate in (self.bootcamp_certificate, self.admin_issued):
            with self.subTest(certificate=certificate.certificate_id):
                self.assertEqual(self.get(self.bootcamp_lead, certificate), (200, 200))
                self.assertEqual(self.get(self.attendance_admin, certificate), (200, 200))
                self.assertEqual(self.get(self.superuser, certificate), (200, 200))
                self.assertEqual(self.get(self.unrelated, certificate), (404, 404))
                self.assertEqual(self.get(self.hackathon_lead, certificate), (404, 404))

    def test_certificates_without_an_event(self):
        self.assertEqual(self.get(self.unrelated, self.general_certificate), (200, 200))  # its issuer
        self.assertEqual(self.get(self.superuser, self.general_certificate), (200, 200))
        self.assertEqual(self.get(self.hackathon_lead, self.general_certificate), (404, 404))

    def test_students_see_only_their_own_published_certificates(self):
        for certificate in (self.hackathon_certificate, self.bootcamp_certificate, self.general_certificate):
            with self.subTest(certificate=certificate.certificate_id):
                self.assertEqual(self.get(self.student, certificate), (200, 200))
                self.assertEqual(self.get(self.other_student, certificate), (404, 404))
        self.assertEqual(self.get(self.student, self.draft), (404, 404))

    def test_listing_and_management_rules_are_unchanged(self):
        def listed(user):
            client = APIClient()
            client.force_authenticate(user)
            return {row["certificate_id"] for row in client.get("/api/certificates/").data}

        self.assertEqual(listed(self.hackathon_lead), {"SLTC-202601-ACCESSHACK", "SLTC-202601-ACCESSDRFT"})
        self.assertEqual(listed(self.bootcamp_lead), {"SLTC-202601-ACCESSBOOT", "SLTC-202601-ACCESSADMN"})
        self.assertEqual(listed(self.unrelated), {"SLTC-202601-ACCESSGENL"})
        self.assertEqual(listed(self.student), {"SLTC-202601-ACCESSHACK", "SLTC-202601-ACCESSBOOT", "SLTC-202601-ACCESSADMN", "SLTC-202601-ACCESSGENL"})
        client = APIClient()
        client.force_authenticate(self.unrelated)
        refused = client.patch("/api/certificates/{}/".format(self.draft.id), {"status": "published"}, format="json")
        self.assertEqual(refused.status_code, 400)
        self.draft.refresh_from_db()
        self.assertEqual(self.draft.status, Certificate.Status.DRAFT)

    def test_public_verification_is_unchanged(self):
        anonymous = APIClient()
        data = anonymous.get("/api/certificates/verify/SLTC-202601-ACCESSHACK/").data
        self.assertTrue(data["verified"])
        self.assertEqual(data["recipient_name"], self.student.full_name)
        self.assertEqual(data["event_type"], "Hackathon")
        draft = anonymous.get("/api/certificates/verify/SLTC-202601-ACCESSDRFT/").data
        self.assertEqual((draft["verified"], draft["status"]), (False, "invalid"))
        self.assertIn(anonymous.get("/api/certificates/{}/".format(self.hackathon_certificate.id)).status_code, (401, 403))
