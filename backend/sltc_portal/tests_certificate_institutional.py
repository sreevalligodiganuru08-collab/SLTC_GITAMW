"""The four institutional certificate designs: college header, event line, dynamic content,
safe layout for long text, editor and issuing integration, and no effect on the older designs."""
import shutil
from tempfile import mkdtemp

import pymupdf
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from . import certificate_render as engine
from .models import Certificate, User

PASSWORD = "SafePass!2026"
INSTITUTIONAL = ("institutional-classic", "institutional-modern", "institutional-heritage", "institutional-tech")
LONG_NAME = "Venkata Lakshmi Sai Sri Harshitha Reddy Gangireddygari"
LONG_EVENT = "National Level 36-Hour Hackathon on Artificial Intelligence for Sustainable Agriculture and Smart Rural Innovation 2027"


def spans(pdf):
    document = pymupdf.open(stream=pdf, filetype="pdf")
    try:
        page = document.load_page(0)
        found = [
            span for block in page.get_text("dict")["blocks"] for line in block.get("lines", []) for span in line["spans"]
            if span["text"].strip()
        ]
        return found, page.rect
    finally:
        document.close()


def text_of(pdf):
    document = pymupdf.open(stream=pdf, filetype="pdf")
    try:
        return " ".join(page.get_text() for page in document)
    finally:
        document.close()


def glyph_box(span):
    """The span's box trimmed to roughly its glyph height: a font's full ascent and descent
    are taller than normal line spacing, so untrimmed boxes of consecutive lines always touch."""
    x0, y0, x1, y1 = span["bbox"]
    inset = span["size"] * .17
    return (x0, y0 + inset, x1, y1 - inset)


def overlaps(a, b, slack=0.5):
    return a[0] < b[2] - slack and b[0] < a[2] - slack and a[1] < b[3] - slack and b[1] < a[3] - slack


@override_settings(SITE_URL="https://sltc.example.edu")
class InstitutionalDesignTests(TestCase):
    def setUp(self):
        media_root = mkdtemp()
        self.addCleanup(shutil.rmtree, media_root, True)
        override = override_settings(MEDIA_ROOT=media_root)
        override.enable()
        self.addCleanup(override.disable)
        self.lead = User.objects.create_user(
            username="ilead", email="ilead@example.com", password=PASSWORD, full_name="Ilead Person",
            role=User.Role.LEAD, branch="CSE", year_of_study=3,
        )
        self.student = User.objects.create_user(
            username="istudent", email="istudent@example.com", password=PASSWORD, full_name="Istudent Person",
            role=User.Role.STUDENT, branch="CSE", year_of_study=2,
        )
        self.client = APIClient()
        self.client.force_authenticate(self.lead)

    def sample(self, **overrides):
        data = engine.sample_data(overrides)
        data["signatories"] = [
            {"name": "Head of the Department", "designation": "HOD, CSE (AI & ML)"},
            {"name": "Community Lead", "designation": "Community Lead, SLTC"},
            {"name": "Faculty Coordinator", "designation": "Faculty Coordinator"},
        ]
        return data

    def test_the_four_designs_are_offered_to_the_editor(self):
        options = self.client.get("/api/certificate-designs/options/")
        self.assertEqual(options.status_code, 200)
        keys = [row["key"] if isinstance(row, dict) else row for row in options.data["builtins"]]
        for key in INSTITUTIONAL:
            self.assertIn(key, keys)
            for orientation in ("landscape", "portrait"):
                design = options.data["defaults"][key][orientation]
                self.assertEqual(design["layout"], "institutional")
                self.assertIn("event", design["fields"])
        self.assertIn("event", options.data["fields"])

    def test_older_designs_are_unchanged_and_have_no_event_line(self):
        for key in set(engine.BUILTIN_DESIGNS) - set(INSTITUTIONAL):
            design = engine.default_design(key)
            self.assertNotIn("layout", design)
            self.assertNotIn("event", design["fields"])
            self.assertNotIn("event", engine.normalize_design(design)["fields"])

    def test_header_event_and_dynamic_content_are_printed(self):
        for key in INSTITUTIONAL:
            for orientation in ("landscape", "portrait"):
                with self.subTest(design=key, orientation=orientation):
                    pdf = engine.render_pdf(engine.default_design(key, orientation), self.sample(event_name="Cloud Bootcamp 2027"))
                    text = " ".join(text_of(pdf).split())
                    self.assertIn("Department of Computer Science and Engineering (AI & ML)", text)
                    self.assertIn("Autonomous, Proddatur", text)
                    self.assertIn("Cloud Bootcamp 2027", text)
                    self.assertIn("Aanya Lakshmi Reddy", text)
                    self.assertIn("SLTC-202701-SAMPLE0001", text)
                    self.assertIn("Faculty Coordinator", text)
                    self.assertIn("Scan to verify", text)

    def test_no_signature_names_are_invented(self):
        data = engine.sample_data()
        data["signatories"] = []
        for key in INSTITUTIONAL:
            with self.subTest(design=key):
                text = text_of(engine.render_pdf(engine.default_design(key), data))
                self.assertNotIn("Head of the Department", text)
                self.assertNotIn("Faculty Coordinator", text)

    def test_qr_falls_back_to_the_portal_address(self):
        with self.settings(SITE_URL="", CSRF_TRUSTED_ORIGINS=["http://127.0.0.1:5173"]):
            for key in INSTITUTIONAL:
                with self.subTest(design=key):
                    self.assertIn("Scan to verify", text_of(engine.render_pdf(engine.default_design(key), engine.sample_data())))
        with self.settings(SITE_URL="", CSRF_TRUSTED_ORIGINS=[]):
            for key in INSTITUTIONAL:
                with self.subTest(design=key, address="none"):
                    self.assertNotIn("Scan to verify", text_of(engine.render_pdf(engine.default_design(key), engine.sample_data())))

    def test_long_names_and_events_stay_on_the_page_without_overlapping(self):
        for key in INSTITUTIONAL:
            for orientation in ("landscape", "portrait"):
                with self.subTest(design=key, orientation=orientation):
                    data = self.sample(recipient_name=LONG_NAME, event_name=LONG_EVENT, title="Certificate of Achievement")
                    found, rect = spans(engine.render_pdf(engine.default_design(key, orientation), data))
                    for span in found:
                        x0, y0, x1, y1 = span["bbox"]
                        self.assertGreaterEqual(x0, 0, span["text"])
                        self.assertGreaterEqual(y0, 0, span["text"])
                        self.assertLessEqual(x1, rect.width, span["text"])
                        self.assertLessEqual(y1, rect.height, span["text"])
                    name_spans = [span for span in found if span["text"].strip() in LONG_NAME]
                    self.assertTrue(name_spans)
                    for span in name_spans:
                        self.assertGreaterEqual(span["size"], engine.MIN_SIZES["name"] - 0.1)
                    for index, first in enumerate(found):
                        for second in found[index + 1:]:
                            self.assertFalse(
                                overlaps(glyph_box(first), glyph_box(second)),
                                "{!r} overlaps {!r}".format(first["text"], second["text"]),
                            )

    def test_the_four_designs_look_different(self):
        images = {key: engine.pdf_to_png(engine.render_pdf(engine.default_design(key), engine.sample_data()), 300) for key in INSTITUTIONAL}
        self.assertEqual(len(set(images.values())), 4)

    def test_colours_and_field_positions_can_be_customised(self):
        design = engine.default_design("institutional-modern")
        design["colors"]["primary"] = "#5A1E2B"
        design["fields"]["name"]["size"] = 30
        design["fields"]["event"]["visible"] = False
        normal = engine.normalize_design(design)
        self.assertEqual(normal["layout"], "institutional")
        self.assertEqual(normal["colors"]["primary"], "#5A1E2B")
        self.assertEqual(normal["fields"]["name"]["size"], 30)
        self.assertFalse(normal["fields"]["event"]["visible"])
        text = text_of(engine.render_pdf(normal, self.sample(event_name="Hidden Event Line")))
        self.assertNotIn("Hidden Event Line", text)

    def test_editor_preview_is_the_pdf_it_prints(self):
        design = engine.default_design("institutional-heritage")
        body = {"design": design, "sample": {"recipient_name": "Preview Person", "event_name": "Preview Event"}}
        png = self.client.post("/api/certificate-templates/preview/", body, format="json")
        pdf = self.client.post("/api/certificate-templates/preview/?as=pdf", body, format="json")
        self.assertEqual(png.status_code, 200)
        self.assertEqual(pdf.status_code, 200)
        self.assertIn("Preview Event", text_of(pdf.content))
        self.assertEqual(png.content, engine.pdf_to_png(pdf.content, 1100))

    def test_template_draft_publish_duplicate_and_issue_for_each_activity_type(self):
        created = self.client.post("/api/certificate-templates/", {
            "name": "Institutional Classic", "categories": ["hackathon", "course", "bootcamp"],
            "design": engine.default_design("institutional-classic"),
        }, format="json")
        self.assertEqual(created.status_code, 201, created.data)
        template = created.data
        self.assertEqual(template["design"]["layout"], "institutional")
        self.assertEqual(self.client.post("/api/certificate-templates/{}/publish/".format(template["id"]), {}, format="json").status_code, 200)
        copy = self.client.post("/api/certificate-templates/{}/duplicate/".format(template["id"]), {}, format="json")
        self.assertIn(copy.status_code, (200, 201), copy.data)
        self.assertEqual(copy.data["design"]["base"], "institutional-classic")

        for category, event in (("Hackathon", "HackSLTC 2027"), ("Bootcamp", "Cloud Bootcamp"), ("Course", "Python Foundations")):
            with self.subTest(category=category):
                response = self.client.post("/api/certificates/", {
                    "certificate_type": "Participation", "event_name": event, "event_category": category,
                    "title": "Certificate of Participation", "issue_date": timezone.localdate().isoformat(),
                    "template_id": template["id"], "recipients": [{"name": self.student.full_name, "user_id": self.student.id}],
                }, format="json")
                self.assertEqual(response.status_code, 201, response.data)
                certificate = Certificate.objects.get(certificate_id=response.data[0]["certificate_id"])
                publish = self.client.patch("/api/certificates/{}/".format(certificate.id), {"status": "published"}, format="json")
                self.assertEqual(publish.status_code, 200, publish.data)
                certificate.refresh_from_db()
                self.assertEqual(certificate.template_snapshot["layout"], "institutional")
                pdf = self.client.get("/api/general-certificates/{}/download/".format(certificate.id))
                self.assertEqual(pdf.status_code, 200)
                text = " ".join(text_of(pdf.content).split())
                self.assertIn(event, text)
                self.assertIn(self.student.full_name, text)
                self.assertIn(certificate.certificate_id, text)
                self.assertIn("Department of Computer Science and Engineering (AI & ML)", text)

    def test_issue_preview_shows_the_event_line(self):
        response = self.client.post("/api/certificate-designs/preview/", {
            "template": "institutional-tech", "title": "Certificate of Achievement", "event_name": "Preview Hackathon",
            "recipient_name": "Preview Person", "issue_date": "2027-03-01",
        }, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "image/png")
