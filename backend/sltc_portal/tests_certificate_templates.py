"""Certificate Templates: uploads, Lead-only access, rendering, freezing at publication,
legacy certificates, verification and course certificate download permissions."""
import shutil
from io import BytesIO
from tempfile import mkdtemp

import pymupdf
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.utils import timezone
from PIL import Image
from rest_framework.test import APIClient

from . import certificate_render as engine
from .models import Certificate, CertificateReferenceDesign, CertificateTemplate, Course, User

PASSWORD = "SafePass!2026"


def pdf_bytes(pages=1, size=(842, 595)):
    document = pymupdf.open()
    for index in range(pages):
        page = document.new_page(width=size[0], height=size[1])
        page.draw_rect(pymupdf.Rect(20, 20, size[0] - 20, size[1] - 20), color=(0.06, 0.16, 0.32), width=6)
        page.insert_text((60, 80), "Reference artwork page {}".format(index + 1), fontsize=18)
    data = document.tobytes()
    document.close()
    return data


def image_bytes(fmt="PNG", size=(1600, 1131)):
    buffer = BytesIO()
    Image.new("RGB", size, (246, 240, 225)).save(buffer, format=fmt)
    return buffer.getvalue()


def pdf_text(data):
    document = pymupdf.open(stream=data, filetype="pdf")
    try:
        return " ".join(page.get_text() for page in document)
    finally:
        document.close()


def pdf_fonts(data):
    document = pymupdf.open(stream=data, filetype="pdf")
    try:
        return {font[3] for font in document.get_page_fonts(0)}
    finally:
        document.close()


@override_settings(SITE_URL="https://sltc.example.edu")
class CertificateTemplateTests(TestCase):
    def setUp(self):
        media_root = mkdtemp()
        self.addCleanup(shutil.rmtree, media_root, True)
        override = override_settings(MEDIA_ROOT=media_root)
        override.enable()
        self.addCleanup(override.disable)
        self.lead = self.user("tlead", User.Role.LEAD)
        self.other_lead = self.user("tlead2", User.Role.LEAD)
        self.student = self.user("tstudent", User.Role.STUDENT)
        self.second_student = self.user("tstudent2", User.Role.STUDENT)
        self.client = APIClient()
        self.client.force_authenticate(self.lead)

    def user(self, username, role):
        return User.objects.create_user(
            username=username, email="{}@example.com".format(username), password=PASSWORD,
            full_name=username.title() + " Person", role=role, branch="CSE", year_of_study=2,
        )

    def as_user(self, user):
        client = APIClient()
        client.force_authenticate(user)
        return client

    def upload(self, name, data, client=None):
        return (client or self.client).post(
            "/api/certificate-references/", {"file": SimpleUploadedFile(name, data)}, format="multipart",
        )

    def create_template(self, **extra):
        payload = {"name": "Winner Gold", "categories": ["hackathon", "course", "bootcamp"], "design": engine.default_design("royal-gold")}
        payload.update(extra)
        response = self.client.post("/api/certificate-templates/", payload, format="json")
        self.assertEqual(response.status_code, 201, response.data)
        return response.data

    def publish(self, template_id):
        response = self.client.post("/api/certificate-templates/{}/publish/".format(template_id), {}, format="json")
        self.assertEqual(response.status_code, 200, response.data)

    # ------------------------------------------------------------ uploads

    def test_reference_uploads_are_validated_by_content(self):
        cases = [
            ("fake.pdf", image_bytes(), "not a valid PDF"),
            ("fake.png", pdf_bytes(), "do not match"),
            ("fake.jpg", image_bytes("PNG"), "do not match"),
            ("pages.pdf", pdf_bytes(pages=2), "one-page PDF"),
            ("design.gif", b"GIF89a....", "PDF, PNG, JPG or JPEG"),
            ("tiny.png", image_bytes(size=(300, 200)), "at least 1000 pixels"),
        ]
        for name, data, message in cases:
            with self.subTest(name=name):
                response = self.upload(name, data)
                self.assertEqual(response.status_code, 400)
                self.assertIn(message, str(response.data))
        with self.settings():
            from . import certificate_templates

            original = certificate_templates.MAX_REFERENCE_BYTES
            certificate_templates.MAX_REFERENCE_BYTES = 64
            try:
                response = self.upload("big.pdf", pdf_bytes())
            finally:
                certificate_templates.MAX_REFERENCE_BYTES = original
        self.assertEqual(response.status_code, 400)
        self.assertIn("15 MB", str(response.data))
        self.assertEqual(CertificateReferenceDesign.objects.count(), 0)

    def test_reference_original_is_kept_unchanged_and_private(self):
        raw = pdf_bytes(size=(595, 842))
        response = self.upload("Portrait Design.pdf", raw)
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data["orientation"], "portrait")
        self.assertEqual((round(response.data["width_pt"]), round(response.data["height_pt"])), (595, 842))
        reference = CertificateReferenceDesign.objects.get()
        with reference.file.open("rb") as handle:
            self.assertEqual(handle.read(), raw)
        self.assertNotIn("Portrait Design", reference.file.name)
        download = self.client.get(response.data["file_url"])
        self.assertEqual(download.status_code, 200)
        self.assertEqual(b"".join(download.streaming_content), raw)
        self.assertEqual(self.as_user(self.student).get(response.data["file_url"]).status_code, 403)
        self.assertIn(APIClient().get(response.data["file_url"]).status_code, (401, 403))

    def test_image_reference_keeps_its_proportions(self):
        response = self.upload("square.jpg", image_bytes("JPEG", size=(1200, 1200)))
        self.assertEqual(response.status_code, 201, response.data)
        self.assertAlmostEqual(response.data["width_pt"], response.data["height_pt"], places=1)

    # ------------------------------------------------------------ access control

    def test_only_leads_reach_the_template_apis(self):
        template = self.create_template()
        student = self.as_user(self.student)
        anonymous = APIClient()
        urls = [
            ("get", "/api/certificate-templates/"),
            ("post", "/api/certificate-templates/"),
            ("get", "/api/certificate-templates/{}/".format(template["id"])),
            ("patch", "/api/certificate-templates/{}/".format(template["id"])),
            ("post", "/api/certificate-templates/{}/publish/".format(template["id"])),
            ("post", "/api/certificate-templates/{}/duplicate/".format(template["id"])),
            ("get", "/api/certificate-templates/{}/preview.png".format(template["id"])),
            ("get", "/api/certificate-templates/{}/test.pdf".format(template["id"])),
            ("post", "/api/certificate-templates/preview/"),
            ("get", "/api/certificate-references/"),
            ("get", "/api/certificate-designs/"),
            ("get", "/api/certificate-designs/options/"),
            ("post", "/api/certificate-designs/preview/"),
            ("get", "/api/certificate-designs/builtin/classic-gold/preview.png"),
        ]
        for method, url in urls:
            with self.subTest(url=url, method=method):
                self.assertEqual(getattr(student, method)(url, {}, format="json").status_code, 403)
                self.assertIn(getattr(anonymous, method)(url, {}, format="json").status_code, (401, 403))

    def test_only_the_creator_changes_a_template(self):
        template = self.create_template()
        other = self.as_user(self.other_lead)
        url = "/api/certificate-templates/{}/".format(template["id"])
        self.assertEqual(other.patch(url, {"name": "Taken over"}, format="json").status_code, 403)
        self.assertEqual(other.post(url + "publish/", {}, format="json").status_code, 403)
        self.assertEqual(other.post(url + "archive/", {}, format="json").status_code, 403)
        # Other Leads may still use and copy it.
        self.assertEqual(other.get(url + "preview.png").status_code, 200)
        copy = other.post(url + "duplicate/", {}, format="json")
        self.assertEqual(copy.status_code, 201)
        self.assertEqual(copy.data["status"], "draft")
        self.assertEqual(copy.data["duplicated_from"], template["id"])

    # ------------------------------------------------------------ rendering

    def test_every_builtin_renders_in_both_orientations_with_embedded_fonts(self):
        for key in engine.BUILTIN_DESIGNS:
            for orientation in ("landscape", "portrait"):
                with self.subTest(design=key, orientation=orientation):
                    pdf = engine.render_pdf(engine.default_design(key, orientation), engine.sample_data())
                    document = pymupdf.open(stream=pdf, filetype="pdf")
                    rect = document.load_page(0).rect
                    document.close()
                    self.assertEqual(rect.width > rect.height, orientation == "landscape")
                    text = pdf_text(pdf)
                    self.assertIn("Aanya Lakshmi Reddy", text)
                    self.assertIn("SLTC-202701-SAMPLE0001", text)
                    fonts = pdf_fonts(pdf)
                    self.assertTrue(any("Inter" in font for font in fonts), fonts)
                    design_fonts = engine.default_design(key, orientation)["fonts"].values()
                    if any(name.startswith(("cormorant", "playfair")) for name in design_fonts):  # the technology design is sans-serif only
                        self.assertTrue(any("Cormorant" in font or "Playfair" in font for font in fonts), fonts)

    def test_builtins_are_genuinely_different(self):
        images = {key: engine.pdf_to_png(engine.render_pdf(engine.default_design(key), engine.sample_data()), 300) for key in engine.BUILTIN_DESIGNS}
        self.assertEqual(len(set(images.values())), len(engine.BUILTIN_DESIGNS))

    def test_long_names_stay_on_the_page_at_a_readable_size(self):
        name = "Venkata Sai Lakshmi Narasimha Priyadarshini Annapurna Subrahmanyam"
        design = engine.default_design("classic-gold")
        pdf = engine.render_pdf(design, engine.sample_data({"recipient_name": name}))
        document = pymupdf.open(stream=pdf, filetype="pdf")
        page = document.load_page(0)
        spans = [span for block in page.get_text("dict")["blocks"] for line in block.get("lines", []) for span in line["spans"]]
        name_spans = [span for span in spans if span["text"].strip() and span["text"].strip() in name]
        self.assertTrue(name_spans)
        for span in name_spans:
            self.assertGreaterEqual(span["size"], engine.MIN_SIZES["name"] - 0.1)
            self.assertGreaterEqual(span["bbox"][0], 0)
            self.assertLessEqual(span["bbox"][2], page.rect.width)
        document.close()

    def test_qr_points_to_the_public_verification_page(self):
        self.assertEqual(engine.verify_url("SLTC-1"), "https://sltc.example.edu/verify-certificate/SLTC-1")
        # Without SITE_URL the portal's own configured address is used, so the QR is never left off.
        with self.settings(SITE_URL="", CSRF_TRUSTED_ORIGINS=["http://127.0.0.1:5173"]):
            self.assertEqual(engine.verify_url("SLTC-1"), "http://127.0.0.1:5173/verify-certificate/SLTC-1")
            pdf = engine.render_pdf(engine.default_design("classic-gold"), engine.sample_data())
            self.assertIn("Scan to verify", pdf_text(pdf))
        # With no address configured at all there is nothing real to encode, and no fake QR is drawn.
        with self.settings(SITE_URL="", CSRF_TRUSTED_ORIGINS=[]):
            self.assertEqual(engine.verify_url("SLTC-1"), "")
        pdf = engine.render_pdf(engine.default_design("classic-gold"), engine.sample_data())
        self.assertIn("Scan to verify", pdf_text(pdf))

    def test_reference_templates_render_previews_and_test_pdfs(self):
        for name, data in (("ref.pdf", pdf_bytes()), ("ref.png", image_bytes()), ("ref.jpg", image_bytes("JPEG"))):
            with self.subTest(reference=name):
                reference = self.upload(name, data).data
                self.assertEqual(self.client.get(reference["preview_url"]).status_code, 200)
                template = self.create_template(name="From " + name, reference_id=reference["id"], design={})
                self.assertEqual(template["design"]["background"], "reference")
                preview = self.client.get("/api/certificate-templates/{}/preview.png".format(template["id"]))
                self.assertEqual(preview.status_code, 200)
                self.assertEqual(preview["Content-Type"], "image/png")
                test_pdf = self.client.get(template["test_pdf_url"])
                self.assertEqual(test_pdf.status_code, 200)
                text = pdf_text(test_pdf.content)
                self.assertIn("Aanya Lakshmi Reddy", text)
                if name.endswith(".pdf"):
                    self.assertIn("Reference artwork page 1", text)  # vector artwork kept, not rasterised

    def test_editor_preview_is_the_pdf_it_prints(self):
        design = engine.default_design("technology")
        png = self.client.post("/api/certificate-templates/preview/", {"design": design, "sample": {"recipient_name": "Preview Person"}}, format="json")
        pdf = self.client.post("/api/certificate-templates/preview/?as=pdf", {"design": design, "sample": {"recipient_name": "Preview Person"}}, format="json")
        self.assertEqual(png.status_code, 200)
        self.assertEqual(pdf.status_code, 200)
        self.assertEqual(png.content, engine.pdf_to_png(pdf.content, 1100))

    def test_invalid_design_values_are_clamped_or_rejected(self):
        design = engine.default_design("minimal")
        design["fields"]["name"]["size"] = 4
        design["fields"]["name"]["x"] = 7
        design["colors"]["primary"] = "javascript:alert(1)"
        design["fonts"]["name"] = "great-vibes"  # decorative fonts are not allowed for the name
        normal = engine.normalize_design(design)
        self.assertGreaterEqual(normal["fields"]["name"]["size"], engine.MIN_SIZES["name"])
        self.assertLessEqual(normal["fields"]["name"]["x"], 1)
        self.assertRegex(normal["colors"]["primary"], r"^#[0-9A-F]{6}$")
        self.assertNotEqual(normal["fonts"]["name"], "great-vibes")

    # ------------------------------------------------------------ issuing and freezing

    def test_issuing_with_a_template_freezes_the_design_at_publication(self):
        template = self.create_template()
        self.publish(template["id"])
        response = self.client.post("/api/certificates/", {
            "certificate_type": "Winner", "event_name": "Template Event", "title": "Certificate of Excellence",
            "issue_date": timezone.localdate().isoformat(), "template_id": template["id"],
            "recipients": [{"name": self.student.full_name, "user_id": self.student.id}, {"name": self.second_student.full_name, "user_id": self.second_student.id}],
        }, format="json")
        self.assertEqual(response.status_code, 201, response.data)
        ids = [row["certificate_id"] for row in response.data]
        self.assertEqual(len(set(ids)), 2)
        certificates = list(Certificate.objects.filter(certificate_id__in=ids))
        for certificate in certificates:
            self.assertEqual(certificate.renderer, "v2")
            self.assertEqual(certificate.template_ref_id, template["id"])
            self.assertEqual(certificate.template_snapshot, {})  # drafts follow the template
        first = certificates[0]
        publish = self.client.patch("/api/certificates/{}/".format(first.id), {"status": "published"}, format="json")
        self.assertEqual(publish.status_code, 200, publish.data)
        first.refresh_from_db()
        self.assertEqual(first.template_version, 1)
        self.assertEqual(first.template_snapshot["base"], "royal-gold")
        before = self.client.get("/api/general-certificates/{}/download/".format(first.id)).content
        self.assertIn(first.recipient_name, pdf_text(before))
        self.assertIn(first.certificate_id, pdf_text(before))

        # Editing the published template bumps its version but leaves the issued certificate alone.
        changed = engine.default_design("minimal")
        patch = self.client.patch("/api/certificate-templates/{}/".format(template["id"]), {"design": changed}, format="json")
        self.assertEqual(patch.status_code, 200, patch.data)
        self.assertEqual(patch.data["version"], 2)
        first.refresh_from_db()
        self.assertEqual(first.template_version, 1)
        self.assertEqual(first.template_snapshot["base"], "royal-gold")
        after = self.client.get("/api/general-certificates/{}/download/".format(first.id)).content
        self.assertEqual(engine.pdf_to_png(before, 600), engine.pdf_to_png(after, 600))

    def test_only_published_matching_templates_can_be_issued(self):
        draft = self.create_template(name="Draft only")
        course_only = self.create_template(name="Course only", categories=["course"])
        self.publish(course_only["id"])
        base = {
            "certificate_type": "Participation", "event_name": "Event", "title": "Participation",
            "issue_date": timezone.localdate().isoformat(), "recipients": [{"name": "Manual Person"}],
        }
        self.assertEqual(self.client.post("/api/certificates/", dict(base, template_id=draft["id"]), format="json").status_code, 400)
        self.assertEqual(self.client.post("/api/certificates/", dict(base, template="no-such-design"), format="json").status_code, 400)
        ok = self.client.post("/api/certificates/", dict(base, template_id=course_only["id"]), format="json")
        self.assertEqual(ok.status_code, 201, ok.data)  # general certificates have no category restriction

    def test_issue_preview_matches_the_generated_certificate(self):
        common = {
            "template": "achievement", "title": "Certificate of Participation",
            "description": "is hereby recognized for successfully participating in", "event_name": "Preview Fest",
            "issue_date": "2027-03-01",
        }
        preview = self.client.post("/api/certificate-designs/preview/", dict(common, recipient_name=self.student.full_name), format="json")
        self.assertEqual(preview.status_code, 200)
        created = self.client.post("/api/certificates/", dict(
            common, certificate_type="Participation", recipients=[{"name": self.student.full_name, "user_id": self.student.id}],
        ), format="json")
        self.assertEqual(created.status_code, 201, created.data)
        certificate = Certificate.objects.get(certificate_id=created.data[0]["certificate_id"])
        data = engine.certificate_data(certificate)
        data["certificate_id"] = "SLTC-{}-PREVIEW".format(timezone.localdate().strftime("%Y%m"))
        data["verify_url"] = engine.verify_url(data["certificate_id"])
        expected = engine.pdf_to_png(engine.render_pdf(engine.default_design("achievement"), data), 1100)
        self.assertEqual(preview.content, expected)

    # ------------------------------------------------------------ existing certificates

    def test_legacy_certificates_keep_the_legacy_renderer(self):
        from . import views

        legacy = Certificate.objects.create(
            certificate_id="SLTC-202601-LEGACY0001", recipient=self.student, recipient_name=self.student.full_name,
            certificate_type="Participation", event_name="Old Event", title="Certificate of Participation",
            template="innovation", status=Certificate.Status.PUBLISHED, created_by=self.lead,
        )
        self.assertEqual(legacy.renderer, "legacy")
        calls = []
        original = engine.certificate_pdf
        engine.certificate_pdf = lambda certificate: calls.append(certificate) or original(certificate)
        try:
            pdf = views.build_general_certificate_pdf(legacy)
        finally:
            engine.certificate_pdf = original
        self.assertEqual(calls, [])
        self.assertIn("SLTC-202601-LEGACY0001", pdf_text(pdf))
        # Publishing paths never freeze a legacy certificate into the new engine.
        self.assertEqual(engine.freeze_design(legacy), [])
        response = self.as_user(self.student).get("/api/general-certificates/{}/download/".format(legacy.id))
        self.assertEqual(response.status_code, 200)
        png = self.as_user(self.student).get("/api/general-certificates/{}/download/?as=png".format(legacy.id))
        self.assertEqual(png["Content-Type"], "image/png")
        self.assertEqual(png.content, engine.pdf_to_png(response.content, 1100))

    def test_public_verification(self):
        certificate = Certificate.objects.create(
            certificate_id="SLTC-202601-VERIFY0001", recipient=self.student, recipient_name=self.student.full_name,
            registration_number="ROLL123", certificate_type="Participation", event_name="Verify Event",
            title="Certificate of Participation", status=Certificate.Status.PUBLISHED, created_by=self.lead,
        )
        anonymous = APIClient()
        data = anonymous.get("/api/certificates/verify/SLTC-202601-VERIFY0001/").data
        self.assertTrue(data["verified"])
        for key in ("certificate_id", "recipient_name", "certificate_title", "event_name", "issue_date", "organization", "status"):
            self.assertIn(key, data)
        self.assertEqual(data["event_type"], "Event")
        flat = str(data)
        for private in ("ROLL123", self.student.email, "'id'", "recipient"):
            self.assertNotIn(private, flat.replace("recipient_name", ""))
        certificate.status = Certificate.Status.REVOKED
        certificate.revoked_reason = "Issued in error"
        certificate.save()
        revoked = anonymous.get("/api/certificates/verify/SLTC-202601-VERIFY0001/").data
        self.assertEqual((revoked["verified"], revoked["status"], revoked["revoked_reason"]), (False, "revoked", "Issued in error"))
        self.assertNotIn("recipient_name", revoked)
        missing = anonymous.get("/api/certificates/verify/SLTC-NOPE/").data
        self.assertEqual((missing["verified"], missing["status"]), (False, "invalid"))

    # ------------------------------------------------------------ course download permissions

    def test_course_certificate_downloads_follow_course_management_rules(self):
        course = Course.objects.create(
            title="Permission Course", description="Course", created_by=self.lead, is_published=True,
            eligible_branches=["CSE"], eligible_years=[2],
        )
        created = self.client.post("/api/courses/{}/certificates/".format(course.id), {"user_ids": [self.student.id], "template": "ivory", "publish": True}, format="json")
        self.assertEqual(created.status_code, 201, created.data)
        certificate = Certificate.objects.get(course=course, recipient=self.student)
        self.assertEqual((certificate.renderer, certificate.template), ("v2", "ivory"))
        url = "/api/course-certificates/{}/download/".format(certificate.id)
        self.assertEqual(self.client.get(url).status_code, 200)  # the course creator
        self.assertEqual(self.as_user(self.other_lead).get(url).status_code, 404)  # a Lead with no role on the course
        self.assertEqual(self.as_user(self.student).get(url).status_code, 200)  # the student's own published certificate
        self.assertEqual(self.as_user(self.second_student).get(url).status_code, 404)  # someone else's
        course.instructor = self.other_lead
        course.save(update_fields=["instructor"])
        self.assertEqual(self.as_user(self.other_lead).get(url).status_code, 200)  # now the instructor
        superuser = self.user("tsuper", User.Role.LEAD)
        superuser.is_superuser = True
        superuser.save(update_fields=["is_superuser"])
        self.assertEqual(self.as_user(superuser).get(url).status_code, 200)

    def test_template_version_freezes_on_course_publication(self):
        template = self.create_template(name="Course Template", categories=["course"])
        self.publish(template["id"])
        course = Course.objects.create(
            title="Frozen Course", description="Course", created_by=self.lead, is_published=True,
            eligible_branches=["CSE"], eligible_years=[2],
        )
        created = self.client.post("/api/courses/{}/certificates/".format(course.id), {"user_ids": [self.student.id], "template_id": template["id"], "publish": True}, format="json")
        self.assertEqual(created.status_code, 201, created.data)
        certificate = Certificate.objects.get(course=course)
        self.assertEqual(certificate.status, Certificate.Status.PUBLISHED)
        self.assertEqual(certificate.template_version, 1)
        self.assertTrue(certificate.template_snapshot)
        hackathon_only = self.create_template(name="Hackathon only", categories=["hackathon"])
        self.publish(hackathon_only["id"])
        refused = self.client.post("/api/courses/{}/certificates/".format(course.id), {"user_ids": [self.second_student.id], "template_id": hackathon_only["id"]}, format="json")
        self.assertEqual(refused.status_code, 400)
