"""Canvas certificate designs: the six built-in designs, the editor's save/publish rules, real
issued certificates (ID printed, QR decoded from the PDF, verification page), template
management, image assets and reference-upload variations."""
import shutil
from copy import deepcopy
from io import BytesIO
from tempfile import mkdtemp
from urllib.parse import urlparse

import cv2
import numpy as np
import pymupdf
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.utils import timezone
from PIL import Image
from rest_framework.test import APIClient

from . import certificate_canvas as canvas
from . import certificate_canvas_designs as designs
from . import certificate_render as engine
from .models import Certificate, CertificateTemplate, User

PASSWORD = "SafePass!2026"
SITE = "https://sltc.example.edu"


def pdf_text(data):
    document = pymupdf.open(stream=data, filetype="pdf")
    try:
        return " ".join(page.get_text() for page in document)
    finally:
        document.close()


def decode_qr(pdf):
    """Every QR payload OpenCV can read from the first page of the PDF.

    OpenCV's detectors each miss some codes at some resolutions (phone scanners are far more
    forgiving), so several detector/resolution pairs are tried and their results combined.
    """
    document = pymupdf.open(stream=pdf, filetype="pdf")
    try:
        pages = {}
        for dpi in (150, 200, 300):
            pixmap = document[0].get_pixmap(dpi=dpi)
            image = np.frombuffer(pixmap.samples, dtype=np.uint8).reshape(pixmap.height, pixmap.width, pixmap.n)
            pages[dpi] = cv2.cvtColor(image, cv2.COLOR_RGB2GRAY if pixmap.n == 3 else cv2.COLOR_RGBA2GRAY)
    finally:
        document.close()
    detectors = [cv2.QRCodeDetector()] + ([cv2.QRCodeDetectorAruco()] if hasattr(cv2, "QRCodeDetectorAruco") else [])
    found = set()
    for detector in detectors:
        for gray in pages.values():
            text, _points, _ = detector.detectAndDecode(gray)
            if text:
                found.add(text)
            ok, texts, _points, _ = detector.detectAndDecodeMulti(gray)
            if ok:
                found.update(item for item in texts if item)
    return found


def png_bytes(size=(400, 200), color=(16, 42, 82, 255)):
    buffer = BytesIO()
    Image.new("RGBA", size, color).save(buffer, format="PNG")
    return buffer.getvalue()


def find(doc, predicate):
    return next(index for index, element in enumerate(doc["elements"]) if predicate(element))


def is_qr(element):
    return element["type"] == "qr"


def is_id(element):
    return element["type"] == "text" and "{{certificate_id}}" in element["text"]


@override_settings(SITE_URL=SITE)
class CanvasDesignTests(TestCase):
    def setUp(self):
        media_root = mkdtemp()
        self.addCleanup(shutil.rmtree, media_root, True)
        override = override_settings(MEDIA_ROOT=media_root)
        override.enable()
        self.addCleanup(override.disable)
        self.lead = self.user("clead", User.Role.LEAD)
        self.other_lead = self.user("clead2", User.Role.LEAD)
        self.student = self.user("cstudent", User.Role.STUDENT)
        self.client = APIClient()
        self.client.force_authenticate(self.lead)

    def user(self, username, role):
        return User.objects.create_user(
            username=username, email="{}@example.com".format(username), password=PASSWORD,
            full_name=username.title() + " Person", role=role, branch="CSE", year_of_study=2,
        )

    def create(self, doc, name="Canvas design", categories=("course", "bootcamp", "hackathon"), expect=201):
        response = self.client.post("/api/certificate-templates/", {"name": name, "categories": list(categories), "design": doc}, format="json")
        self.assertEqual(response.status_code, expect, response.data)
        return response.data

    # ------------------------------------------------------------ the six designs

    def test_six_distinct_designs_render_and_pass_the_publishing_rules(self):
        self.assertGreaterEqual(len(designs.DESIGNS), 6)
        for key in ("premium-institutional", "modern-editorial", "heritage-academic", "technology-innovation", "minimal-luxury", "creative-achievement"):
            self.assertIn(key, designs.DESIGNS)
        fingerprints = set()
        for key in designs.DESIGNS:
            doc = designs.design(key)
            self.assertEqual(canvas.normalize_canvas(doc), doc, key)  # what the editor saves is what prints
            self.assertEqual(canvas.publish_problems(doc), [], key)
            fingerprints.add(canvas.fingerprint(doc))
            text = " ".join(element.get("text", "") for element in doc["elements"])
            for field in ("{{recipient_name}}", "{{certificate_id}}", "{{event_name}}"):
                self.assertIn(field, text, key)
            sources = {element.get("src") for element in doc["elements"] if element["type"] == "image"}
            self.assertEqual(sources, {"asset:college-logo", "asset:sltc-logo"}, key)
            self.assertEqual(sum(element["type"] == "signatures" for element in doc["elements"]), 1, key)
        self.assertEqual(len(fingerprints), len(designs.DESIGNS))

    def test_designs_print_the_institution_header(self):
        for key in designs.DESIGNS:
            pdf = engine.render_pdf(designs.design(key), engine.sample_data())
            # letter-spaced headings extract with a space between letters, so compare without spaces
            text = "".join(pdf_text(pdf).split()).lower()
            for phrase in ("gouthamiinstituteoftechnology", "proddatur", "computerscienceandengineering"):
                self.assertIn(phrase, text, key)

    def test_long_names_and_titles_fit_their_boxes(self):
        from .certificate_templates import LONG_SAMPLE, canvas_sample

        data = canvas_sample(LONG_SAMPLE)
        values = canvas.field_values(data)
        for key in designs.DESIGNS:
            doc = designs.design(key)
            for element in doc["elements"]:
                if element["type"] != "text" or element["hidden"]:
                    continue
                text = canvas.resolve_text(element["text"], values)
                if not text.strip():
                    continue
                size, lines = canvas.layout_text(element, text)
                face = engine.FONTS[element["font"]][0]
                widest = max(canvas.text_width(line, face, size, element["tracking"]) for line in lines)
                self.assertLessEqual(widest, element["w"] + 0.5, (key, element["text"][:30]))
                self.assertLessEqual(len(lines) * size * element["lineHeight"], element["h"] + 0.5, (key, element["text"][:30]))
            pdf = engine.render_pdf(doc, data)
            self.assertIn(LONG_SAMPLE["recipient_name"].split()[-1], pdf_text(pdf))

    # ------------------------------------------------------------ issued certificates: ID, QR, verification

    def test_every_design_issues_a_certificate_with_its_id_and_a_scannable_qr(self):
        anonymous = APIClient()
        for key in designs.DESIGNS:
            template = self.create(designs.design(key), name="Design {}".format(key))
            published = self.client.post("/api/certificate-templates/{}/publish/".format(template["id"]), {}, format="json")
            self.assertEqual(published.status_code, 200, published.data)
            issued = self.client.post("/api/certificates/", {
                "certificate_type": "Participation", "event_name": "Canvas Event {}".format(key), "title": "Certificate of Participation",
                "issue_date": timezone.localdate().isoformat(), "template_id": template["id"],
                "recipients": [{"name": self.student.full_name, "user_id": self.student.id}],
            }, format="json")
            self.assertEqual(issued.status_code, 201, issued.data)
            row = issued.data[0]
            certificate = Certificate.objects.get(certificate_id=row["certificate_id"])
            publish = self.client.patch("/api/certificates/{}/".format(certificate.id), {"status": "published"}, format="json")
            self.assertEqual(publish.status_code, 200, publish.data)
            certificate.refresh_from_db()
            self.assertEqual(certificate.template_snapshot.get("format"), "canvas", key)

            pdf = self.client.get("/api/general-certificates/{}/download/".format(certificate.id)).content
            self.assertTrue(pdf.startswith(b"%PDF"), key)
            text = pdf_text(pdf)
            self.assertIn(certificate.certificate_id, text, key)
            self.assertIn(certificate.recipient_name, text, key)
            expected = "{}/verify-certificate/{}".format(SITE, certificate.certificate_id)
            self.assertEqual(decode_qr(pdf), {expected}, key)
            self.assertEqual(self.client.get("/api/certificates/{}/".format(certificate.id)).data["verify_url"], expected)

            # The address in the QR code opens a page backed by this API.
            path = urlparse(expected).path
            self.assertTrue(path.startswith("/verify-certificate/"))
            data = anonymous.get("/api/certificates/verify/{}/".format(path.rsplit("/", 1)[1])).data
            self.assertEqual((data["status"], data["verified"], data["recipient_name"]), ("published", True, certificate.recipient_name), key)
            self.assertEqual(data["verify_url"], expected)
            for field in ("college", "department", "event_name", "issue_date", "certificate_category", "organization"):
                self.assertTrue(data.get(field), (key, field))

    def test_verification_statuses(self):
        anonymous = APIClient()
        certificate = Certificate.objects.create(
            certificate_id="SLTC-202701-CANVAS0001", recipient=self.student, recipient_name=self.student.full_name,
            certificate_type="Participation", event_name="Verify Event", title="Certificate of Participation",
            status=Certificate.Status.PUBLISHED, created_by=self.lead,
        )
        self.assertEqual(anonymous.get("/api/certificates/verify/SLTC-202701-CANVAS0001/").data["status"], "published")
        revoke = self.client.patch("/api/certificates/{}/".format(certificate.id), {"status": "revoked", "revoked_reason": "Issued in error"}, format="json")
        self.assertEqual(revoke.status_code, 200, revoke.data)
        revoked = anonymous.get("/api/certificates/verify/SLTC-202701-CANVAS0001/").data
        self.assertEqual((revoked["status"], revoked["verified"], revoked["revoked_reason"]), ("revoked", False, "Issued in error"))
        self.assertTrue(revoked["revoked_at"])
        self.assertNotIn("recipient_name", revoked)
        self.assertEqual(anonymous.get("/api/certificates/verify/SLTC-202701-NOSUCH01/").data["status"], "invalid")
        for malformed in ("x", "bad%20id!", "SLTC_2027_ID", "-SLTC-1234", "A" * 60):
            response = anonymous.get("/api/certificates/verify/{}/".format(malformed))
            self.assertEqual(response.status_code, 200, malformed)
            self.assertEqual((response.data["status"], response.data["verified"]), ("malformed", False), malformed)
        draft = Certificate.objects.create(
            certificate_id="SLTC-202701-CANVAS0002", recipient=self.student, recipient_name=self.student.full_name,
            certificate_type="Participation", event_name="Verify Event", title="Certificate of Participation",
            status=Certificate.Status.DRAFT, created_by=self.lead,
        )
        self.assertEqual(anonymous.get("/api/certificates/verify/{}/".format(draft.certificate_id)).data["status"], "invalid")

    @override_settings(SITE_URL="", CSRF_TRUSTED_ORIGINS=["http://portal.example.test"])
    def test_qr_falls_back_to_the_portal_address_when_site_url_is_unset(self):
        self.assertEqual(engine.verify_url("SLTC-1"), "http://portal.example.test/verify-certificate/SLTC-1")
        pdf = engine.render_pdf(designs.design("minimal-luxury"), engine.sample_data())
        self.assertEqual(decode_qr(pdf), {"http://portal.example.test/verify-certificate/{}".format(engine.SAMPLE_DATA["certificate_id"])})

    # ------------------------------------------------------------ publishing rules

    def test_publishing_requires_a_visible_qr_code_and_certificate_id(self):
        base = designs.design("premium-institutional")
        cases = {}
        doc = deepcopy(base); del doc["elements"][find(doc, is_qr)]; cases["no qr"] = doc
        doc = deepcopy(base); doc["elements"][find(doc, is_qr)]["hidden"] = True; cases["hidden qr"] = doc
        doc = deepcopy(base); qr = doc["elements"][find(doc, is_qr)]; qr.update(w=40, h=52); cases["tiny qr"] = doc
        doc = deepcopy(base); doc["elements"][find(doc, is_qr)]["x"] = 2000; cases["qr off page"] = doc
        doc = deepcopy(base); doc["elements"][find(doc, is_qr)]["opacity"] = 0.5; cases["faint qr"] = doc
        doc = deepcopy(base); del doc["elements"][find(doc, is_id)]; cases["no id"] = doc
        doc = deepcopy(base); doc["elements"][find(doc, is_id)]["hidden"] = True; cases["hidden id"] = doc
        doc = deepcopy(base); doc["elements"][find(doc, is_id)].update(size=5, minSize=5); cases["tiny id"] = doc
        for label, doc in cases.items():
            template = self.create(doc, name=label)
            self.assertTrue(template["publish_problems"], label)
            response = self.client.post("/api/certificate-templates/{}/publish/".format(template["id"]), {}, format="json")
            self.assertEqual(response.status_code, 400, label)
            self.assertTrue(response.data["problems"], label)
            self.assertEqual(CertificateTemplate.objects.get(pk=template["id"]).status, "draft", label)
        check = self.client.post("/api/certificate-canvas/check/", {"design": cases["no qr"]}, format="json")
        self.assertTrue(any("QR" in problem for problem in check.data["problems"]))

    def test_qr_and_id_stay_movable(self):
        doc = designs.design("modern-editorial")
        qr = doc["elements"][find(doc, is_qr)]
        qr.update(x=40, y=40, w=90, h=105)
        ident = doc["elements"][find(doc, is_id)]
        ident.update(x=150, y=60, rotation=0)
        self.assertEqual(canvas.publish_problems(canvas.normalize_canvas(doc)), [])
        pdf = engine.render_pdf(doc, engine.sample_data())
        self.assertEqual(decode_qr(pdf), {engine.verify_url(engine.SAMPLE_DATA["certificate_id"])})

    def test_unsafe_values_are_cleaned(self):
        doc = designs.design("minimal-luxury")
        qr = doc["elements"][find(doc, is_qr)]
        qr.update(rotation=45, dark="#FFFFFF")
        doc["elements"].append({"type": "image", "src": "file:../../backend/.env", "x": 0, "y": 0, "w": 10, "h": 10})
        doc["elements"].append({"type": "image", "src": "https://evil.example/x.png", "x": 0, "y": 0, "w": 10, "h": 10})
        doc["elements"].append({"type": "script", "text": "alert(1)"})
        doc["elements"].append({"type": "text", "text": "x", "color": "red; }", "font": "../../etc", "size": 9999})
        clean = canvas.normalize_canvas(doc)
        clean_qr = clean["elements"][find(clean, is_qr)]
        self.assertEqual((clean_qr["rotation"], clean_qr["dark"]), (0.0, "#000000"))
        images = [element["src"] for element in clean["elements"] if element["type"] == "image"]
        self.assertTrue(all(src.startswith("asset:") for src in images))
        self.assertFalse(any(element["type"] == "script" for element in clean["elements"]))
        text = clean["elements"][-1]
        self.assertEqual((text["font"], text["size"]), ("inter", 160.0))
        self.assertRegex(text["color"], r"^#[0-9A-F]{6}$")

    # ------------------------------------------------------------ template management

    def test_template_lifecycle(self):
        doc = designs.design("heritage-academic")
        template = self.create(doc, name="Heritage")
        self.assertEqual((template["format"], template["status"], template["deletable"]), ("canvas", "draft", True))
        # an identical design for the same programs is refused, not saved twice
        duplicate = self.create(doc, name="Heritage again", expect=409)
        self.assertEqual(duplicate["existing_id"], template["id"])
        # ... but the same design for a different set of programs is fine
        self.create(doc, name="Heritage courses", categories=("course",))
        # duplicating twice reuses the untouched copy
        first = self.client.post("/api/certificate-templates/{}/duplicate/".format(template["id"]), {}, format="json")
        second = self.client.post("/api/certificate-templates/{}/duplicate/".format(template["id"]), {}, format="json")
        self.assertEqual(first.status_code, 201)
        self.assertEqual((second.status_code, second.data["id"], second.data.get("reused")), (200, first.data["id"], True))
        # rename + edit bumps the version
        edited = deepcopy(doc)
        edited["elements"][0]["fill"] = "#F3EBD8"
        patch = self.client.patch("/api/certificate-templates/{}/".format(template["id"]), {"name": "Heritage (renamed)", "design": edited}, format="json")
        self.assertEqual((patch.status_code, patch.data["name"], patch.data["version"]), (200, "Heritage (renamed)", 2))
        # publish -> unpublish -> publish
        for action, status in (("publish", "published"), ("unpublish", "draft"), ("publish", "published")):
            response = self.client.post("/api/certificate-templates/{}/{}/".format(template["id"], action), {}, format="json")
            self.assertEqual((response.status_code, response.data["status"]), (200, status), action)
        # published templates cannot be deleted; archive instead
        self.assertEqual(self.client.delete("/api/certificate-templates/{}/".format(template["id"])).status_code, 400)
        self.assertEqual(self.client.post("/api/certificate-templates/{}/archive/".format(template["id"]), {}, format="json").data["status"], "archived")
        # an unused draft can be deleted, by its owner only
        self.assertEqual(APIClient().delete("/api/certificate-templates/{}/".format(first.data["id"])).status_code, 403)
        other = APIClient()
        other.force_authenticate(self.other_lead)
        self.assertEqual(other.delete("/api/certificate-templates/{}/".format(first.data["id"])).status_code, 403)
        self.assertEqual(self.client.delete("/api/certificate-templates/{}/".format(first.data["id"])).status_code, 204)
        self.assertFalse(CertificateTemplate.objects.filter(pk=first.data["id"]).exists())

    def test_drafts_used_by_certificates_cannot_be_deleted(self):
        template = self.create(designs.design("creative-achievement"))
        self.client.post("/api/certificate-templates/{}/publish/".format(template["id"]), {}, format="json")
        self.client.post("/api/certificates/", {
            "certificate_type": "Winner", "event_name": "Used Event", "title": "Certificate of Achievement",
            "issue_date": timezone.localdate().isoformat(), "template_id": template["id"],
            "recipients": [{"name": self.student.full_name, "user_id": self.student.id}],
        }, format="json")
        self.client.post("/api/certificate-templates/{}/unpublish/".format(template["id"]), {}, format="json")
        response = self.client.delete("/api/certificate-templates/{}/".format(template["id"]))
        self.assertEqual(response.status_code, 400)
        self.assertTrue(CertificateTemplate.objects.filter(pk=template["id"]).exists())

    def test_editor_endpoints_are_lead_only(self):
        student = APIClient()
        student.force_authenticate(self.student)
        for path in ("/api/certificate-canvas/options/", "/api/certificate-canvas/designs/minimal-luxury/",
                     "/api/certificate-canvas/designs/minimal-luxury/preview.png", "/api/certificate-canvas/assets/builtin/sltc-logo.png"):
            self.assertEqual(student.get(path).status_code, 403, path)
            self.assertIn(APIClient().get(path).status_code, (401, 403), path)
        upload = student.post("/api/certificate-canvas/assets/", {"file": SimpleUploadedFile("a.png", png_bytes())}, format="multipart")
        self.assertEqual(upload.status_code, 403)
        options = self.client.get("/api/certificate-canvas/options/").data
        self.assertEqual(len(options["designs"]), len(designs.DESIGNS))
        self.assertEqual(options["qr"]["url"], engine.verify_url(engine.SAMPLE_DATA["certificate_id"]))
        self.assertIn("inter", options["fonts"])
        self.assertEqual(self.client.get("/api/certificate-canvas/designs/nope/").status_code, 404)
        preview = self.client.get("/api/certificate-canvas/designs/technology-innovation/preview.png?sample=long")
        self.assertEqual((preview.status_code, preview["Content-Type"]), (200, "image/png"))
        self.assertEqual(APIClient().get("/api/certificate-canvas/fonts/inter.ttf").status_code, 200)  # fonts are public (OFL)

    def test_image_uploads_are_validated_and_used_in_the_pdf(self):
        bad = self.client.post("/api/certificate-canvas/assets/", {"file": SimpleUploadedFile("a.png", b"not an image")}, format="multipart")
        self.assertEqual(bad.status_code, 400)
        tiny = self.client.post("/api/certificate-canvas/assets/", {"file": SimpleUploadedFile("a.png", png_bytes((8, 8)))}, format="multipart")
        self.assertEqual(tiny.status_code, 400)
        response = self.client.post("/api/certificate-canvas/assets/", {"file": SimpleUploadedFile("sig.png", png_bytes())}, format="multipart")
        self.assertEqual(response.status_code, 201, response.data)
        self.assertRegex(response.data["src"], r"^file:certificate-assets/[0-9a-f]{32}\.png$")
        self.assertEqual(response.data["natural"], [400, 200])
        self.assertEqual(self.client.get(response.data["url"]).status_code, 200)
        doc = designs.design("minimal-luxury")
        doc["elements"].append({"type": "image", "src": response.data["src"], "x": 20, "y": 20, "w": 100, "h": 50, "natural": [400, 200]})
        clean = canvas.normalize_canvas(doc)
        self.assertEqual(clean["elements"][-1]["src"], response.data["src"])
        pdf = engine.render_pdf(clean, engine.sample_data())
        document = pymupdf.open(stream=pdf, filetype="pdf")
        try:
            self.assertGreaterEqual(len(document[0].get_images()), 3)  # both logos and the upload
        finally:
            document.close()

    def test_draft_preview_uses_the_editor_sample(self):
        doc = designs.design("premium-institutional")
        response = self.client.post("/api/certificate-templates/preview/?as=pdf", {"design": doc, "sample": {"sample": "long"}}, format="json")
        self.assertEqual(response.status_code, 200)
        text = " ".join(pdf_text(response.content).split())
        self.assertIn("Gangireddygari", text)
        self.assertIn("Faculty Coordinator", text)  # the three sample signatories

    # ------------------------------------------------------------ reference uploads

    def test_reference_upload_becomes_three_editable_variations(self):
        legacy = engine.render_pdf(engine.default_design("royal-gold"), engine.sample_data({"recipient_name": "Reference Person"}))
        reference = self.client.post("/api/certificate-references/", {"file": SimpleUploadedFile("old.pdf", legacy)}, format="multipart")
        self.assertEqual(reference.status_code, 201, reference.data)
        response = self.client.post("/api/certificate-references/{}/generate/".format(reference.data["id"]), {}, format="json")
        self.assertEqual(response.status_code, 201, response.data)
        templates = response.data["templates"]
        self.assertEqual(len(templates), 3)
        self.assertEqual({item["variation"] for item in templates}, {"original", "modern", "premium"})
        self.assertEqual(len({canvas.fingerprint(item["design"]) for item in templates}), 3)
        for item in templates:
            self.assertEqual((item["format"], item["status"]), ("canvas", "draft"))
            self.assertEqual(item["publish_problems"], [], item["variation"])
            design = item["design"]
            self.assertTrue(design["meta"]["source"].startswith("reference"))
            self.assertTrue(design["meta"]["extraction"])
            self.assertTrue(any(element["type"] == "text" for element in design["elements"]))
            self.assertTrue(any("{{recipient_name}}" in element.get("text", "") for element in design["elements"]))
        # generating again reuses the drafts instead of duplicating them
        again = self.client.post("/api/certificate-references/{}/generate/".format(reference.data["id"]), {}, format="json")
        self.assertEqual(sorted(item["id"] for item in again.data["templates"]), sorted(item["id"] for item in templates))
        # a second, different upload gets its own drafts, even where a variation comes out the same
        other = self.client.post("/api/certificate-references/", {"file": SimpleUploadedFile("other.pdf", legacy + b"\n%%EOF\n")}, format="multipart")
        self.assertEqual(other.status_code, 201, other.data)
        others = self.client.post("/api/certificate-references/{}/generate/".format(other.data["id"]), {}, format="json").data["templates"]
        self.assertFalse({item["id"] for item in others} & {item["id"] for item in templates})
        self.assertTrue(all(item["name"].startswith(other.data["name"]) for item in others))
        # the original upload is kept byte for byte
        stored = b"".join(self.client.get(reference.data["file_url"]).streaming_content)
        self.assertEqual(stored, legacy)
