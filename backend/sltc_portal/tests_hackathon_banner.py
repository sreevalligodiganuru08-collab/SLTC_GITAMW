import shutil
import tempfile
from datetime import timedelta

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from .models import Hackathon, User

PNG = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15\xc4\x89"
    b"\x00\x00\x00\rIDATx\x9cc\xf8\x0f\x00\x00\x01\x01\x00\x05\x18\xd8N\x00\x00\x00\x00IEND\xaeB`\x82"
)


class HackathonBannerKeptOnEditTests(TestCase):
    """Editing a hackathon without choosing a new image must keep its banner."""

    def setUp(self):
        self.media = tempfile.mkdtemp(prefix="sltc-banner-test-")
        self.override = override_settings(MEDIA_ROOT=self.media)
        self.override.enable()
        self.lead = User.objects.create_user(
            username="bannerlead", email="bannerlead@example.com", password="SafePass!2026",
            full_name="Banner Lead", role=User.Role.LEAD,
        )
        now = timezone.now()
        self.hackathon = Hackathon.objects.create(
            title="Sprint", description="x", created_by=self.lead,
            starts_at=now + timedelta(days=5), ends_at=now + timedelta(days=6),
            banner=SimpleUploadedFile("poster.png", PNG, content_type="image/png"),
        )
        self.original = self.hackathon.banner.name
        self.client = APIClient()
        self.client.force_authenticate(self.lead)

    def tearDown(self):
        self.override.disable()
        shutil.rmtree(self.media, ignore_errors=True)

    def test_null_banner_in_an_edit_keeps_the_current_banner(self):
        response = self.client.patch(
            "/api/hackathons/{}/".format(self.hackathon.pk), {"title": "Sprint 2026", "banner": None}, format="json",
        )
        self.assertEqual(response.status_code, 200, response.content)
        self.hackathon.refresh_from_db()
        self.assertEqual(self.hackathon.title, "Sprint 2026")
        self.assertEqual(self.hackathon.banner.name, self.original)
        self.assertEqual(response.json()["banner_download"], "/api/hackathons/{}/banner/".format(self.hackathon.pk))

    def test_edit_without_banner_field_keeps_the_current_banner(self):
        response = self.client.patch("/api/hackathons/{}/".format(self.hackathon.pk), {"venue_or_mode": "Online"}, format="json")
        self.assertEqual(response.status_code, 200, response.content)
        self.hackathon.refresh_from_db()
        self.assertEqual(self.hackathon.banner.name, self.original)

    def test_a_new_banner_file_replaces_the_old_one(self):
        upload = SimpleUploadedFile("fresh.png", PNG, content_type="image/png")
        response = self.client.patch("/api/hackathons/{}/".format(self.hackathon.pk), {"banner": upload}, format="multipart")
        self.assertEqual(response.status_code, 200, response.content)
        self.hackathon.refresh_from_db()
        self.assertNotEqual(self.hackathon.banner.name, self.original)
        self.assertIn("fresh", self.hackathon.banner.name)
