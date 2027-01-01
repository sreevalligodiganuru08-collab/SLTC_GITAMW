"""Certificate Templates: the Lead's shared library for course, bootcamp and hackathon certificates.

Every endpoint here is Lead-only and checked on the server. Templates are shared: any Lead can
use a published one, but only its creator (or a superuser) can change, publish or archive it.
Reference uploads are stored privately and never deleted while a template or a published
certificate still relies on them (archiving only hides them from the picker).
"""
import hashlib
import io
import os
import uuid
from datetime import date

from django.core.files.base import ContentFile
from django.db import transaction
from django.http import FileResponse, Http404, HttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import permissions, serializers, status
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from . import certificate_render as engine
from .models import CertificateReferenceDesign, CertificateSignatory, CertificateTemplate, User

CertificateSignatoryRole = CertificateSignatory.Role

CATEGORIES = ("course", "bootcamp", "hackathon")
MAX_REFERENCE_BYTES = 15 * 1024 * 1024
MAX_IMAGE_PIXELS = 40_000_000
REFERENCE_TYPES = {".pdf": "pdf", ".png": "image", ".jpg": "image", ".jpeg": "image"}
A4_LONG_PT = 841.8898


def require_lead(user):
    if not user.is_authenticated or user.role != User.Role.LEAD:
        raise PermissionDenied("Only SLTC Leads can manage certificate templates.")


def can_edit(user, item):
    owner = item.created_by_id if isinstance(item, CertificateTemplate) else item.uploaded_by_id
    return user.is_superuser or owner == user.id


def require_editor(user, item):
    if not can_edit(user, item):
        raise PermissionDenied("Only the Lead who created this can change it.")


# ---------------------------------------------------------------- issuing

def design_choice(data, category=None):
    """Certificate fields for the design picked on an issuing screen.

    ``template_id`` picks a published library template; ``template`` a built-in design. New
    certificates always use the template engine; old rows keep renderer="legacy".
    """
    template_id = data.get("template_id")
    if template_id not in (None, "", "null"):
        try:
            template = CertificateTemplate.objects.get(pk=int(template_id), status=CertificateTemplate.Status.PUBLISHED)
        except (CertificateTemplate.DoesNotExist, TypeError, ValueError):
            raise ValidationError({"template_id": "Choose a published certificate template."})
        if category and template.categories and category not in template.categories:
            raise ValidationError({"template_id": "This template is not offered for {} certificates.".format(category)})
        return {"renderer": "v2", "template_ref": template, "template": template.name[:40]}
    key = str(data.get("template") or "classic-gold")
    if key not in engine.BUILTIN_DESIGNS:
        raise ValidationError({"template": "Choose one of the certificate designs."})
    return {"renderer": "v2", "template_ref": None, "template": key}


# ---------------------------------------------------------------- reference uploads

def inspect_reference(uploaded):
    """Validate an upload by its contents and return (kind, width_pt, height_pt, raw bytes)."""
    if not uploaded or uploaded.size <= 0:
        raise ValidationError({"file": "Choose a PDF, PNG or JPEG reference design."})
    if uploaded.size > MAX_REFERENCE_BYTES:
        raise ValidationError({"file": "Reference designs must be 15 MB or smaller."})
    extension = os.path.splitext(uploaded.name or "")[1].lower()
    if extension not in REFERENCE_TYPES:
        raise ValidationError({"file": "Upload a PDF, PNG, JPG or JPEG file."})
    raw = uploaded.read()
    kind = REFERENCE_TYPES[extension]
    if kind == "pdf":
        if not raw.startswith(b"%PDF-"):
            raise ValidationError({"file": "This file is not a valid PDF."})
        import pymupdf

        try:
            document = pymupdf.open(stream=raw, filetype="pdf")
        except Exception as error:
            raise ValidationError({"file": "The PDF could not be read."}) from error
        try:
            if document.needs_pass or document.is_encrypted:
                raise ValidationError({"file": "Password-protected PDFs cannot be used."})
            if document.page_count != 1:
                raise ValidationError({"file": "Upload a one-page PDF: this one has {} pages.".format(document.page_count)})
            rect = document.load_page(0).rect
            width, height = float(rect.width), float(rect.height)
        finally:
            document.close()
        if not (144 <= width <= 2600 and 144 <= height <= 2600):
            raise ValidationError({"file": "The PDF page size is not supported for certificates."})
        return kind, width, height, raw
    is_png = raw.startswith(b"\x89PNG\r\n\x1a\n")
    is_jpeg = raw.startswith(b"\xff\xd8\xff")
    if not ((extension == ".png" and is_png) or (extension in (".jpg", ".jpeg") and is_jpeg)):
        raise ValidationError({"file": "The file contents do not match its {} extension.".format(extension.upper().lstrip("."))})
    from PIL import Image

    try:
        with Image.open(io.BytesIO(raw)) as image:
            image.verify()
        with Image.open(io.BytesIO(raw)) as image:
            pixel_w, pixel_h = image.size
    except Exception as error:
        raise ValidationError({"file": "The image is damaged or could not be read."}) from error
    if pixel_w * pixel_h > MAX_IMAGE_PIXELS:
        raise ValidationError({"file": "The image is too large (over 40 megapixels)."})
    if max(pixel_w, pixel_h) < 1000:
        raise ValidationError({"file": "Use an image at least 1000 pixels on its long side so the certificate prints sharply."})
    # Keep the image's own proportions on an A4-long page.
    scale = A4_LONG_PT / max(pixel_w, pixel_h)
    return kind, round(pixel_w * scale, 2), round(pixel_h * scale, 2), raw


def reference_payload(reference, user):
    return {
        "id": reference.id,
        "name": reference.name,
        "original_name": reference.original_name,
        "kind": reference.kind,
        "size_bytes": reference.size_bytes,
        "width_pt": reference.width_pt,
        "height_pt": reference.height_pt,
        "orientation": reference.orientation,
        "is_archived": reference.is_archived,
        "uploaded_by": reference.uploaded_by.full_name or reference.uploaded_by.username,
        "can_edit": can_edit(user, reference),
        "created_at": reference.created_at,
        "file_url": "/api/certificate-references/{}/file/".format(reference.id),
        "preview_url": "/api/certificate-references/{}/preview.png".format(reference.id),
    }


class ReferenceListView(APIView):
    permission_classes = [permissions.IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser]

    def get(self, request):
        require_lead(request.user)
        references = CertificateReferenceDesign.objects.select_related("uploaded_by")
        if request.query_params.get("archived") != "1":
            references = references.filter(is_archived=False)
        return Response([reference_payload(item, request.user) for item in references])

    def post(self, request):
        require_lead(request.user)
        uploaded = request.FILES.get("file")
        kind, width, height, raw = inspect_reference(uploaded)
        extension = os.path.splitext(uploaded.name)[1].lower()
        name = str(request.data.get("name") or "").strip()[:160] or os.path.splitext(os.path.basename(uploaded.name))[0][:160]
        reference = CertificateReferenceDesign(
            name=name or "Reference design",
            original_name=os.path.basename(uploaded.name)[:255],
            kind=kind,
            content_type="application/pdf" if kind == "pdf" else "image/png" if extension == ".png" else "image/jpeg",
            size_bytes=len(raw),
            sha256=hashlib.sha256(raw).hexdigest(),
            width_pt=width,
            height_pt=height,
            uploaded_by=request.user,
        )
        # The original bytes are stored unchanged, under a random name.
        reference.file.save("{}{}".format(uuid.uuid4().hex, extension), ContentFile(raw), save=False)
        reference.save()
        return Response(reference_payload(reference, request.user), status=status.HTTP_201_CREATED)


class ReferenceFileView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, pk):
        require_lead(request.user)
        reference = get_object_or_404(CertificateReferenceDesign, pk=pk)
        try:
            reference.file.open("rb")
        except (FileNotFoundError, OSError):
            raise Http404
        return FileResponse(reference.file, as_attachment=True, filename=reference.original_name, content_type=reference.content_type)


class ReferencePreviewView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, pk):
        require_lead(request.user)
        reference = get_object_or_404(CertificateReferenceDesign, pk=pk)
        design = engine.normalize_design({"logo": False, "qr": False, "fields": {key: {"visible": False} for key in engine.FIELD_KEYS}}, reference)
        return png_response(engine.render_pdf(design, engine.sample_data()), width=640)


class ReferenceArchiveView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, pk):
        require_lead(request.user)
        reference = get_object_or_404(CertificateReferenceDesign, pk=pk)
        require_editor(request.user, reference)
        reference.is_archived = str(request.data.get("restore") or "") not in ("1", "true", "True")
        reference.save(update_fields=["is_archived"])
        return Response(reference_payload(reference, request.user))


# ---------------------------------------------------------------- templates

class TemplateWriteSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=120)
    description = serializers.CharField(max_length=300, required=False, allow_blank=True)
    categories = serializers.ListField(child=serializers.ChoiceField(choices=CATEGORIES), required=False)
    design = serializers.DictField(required=False)
    reference_id = serializers.IntegerField(required=False, allow_null=True)


def template_payload(template, user):
    return {
        "id": template.id,
        "name": template.name,
        "description": template.description,
        "status": template.status,
        "categories": list(template.categories or []),
        "design": engine.template_design(template),
        "reference": reference_payload(template.reference, user) if template.reference_id else None,
        "version": template.version,
        "duplicated_from": template.duplicated_from_id,
        "created_by": template.created_by.full_name or template.created_by.username,
        "can_edit": can_edit(user, template),
        "issued_count": template.certificates.filter(status="published").count(),
        "created_at": template.created_at,
        "updated_at": template.updated_at,
        "published_at": template.published_at,
        "preview_url": "/api/certificate-templates/{}/preview.png?v={}".format(template.id, template.version),
        "test_pdf_url": "/api/certificate-templates/{}/test.pdf".format(template.id),
    }


def resolve_reference(reference_id):
    if reference_id in (None, ""):
        return None
    reference = CertificateReferenceDesign.objects.filter(pk=reference_id).first()
    if reference is None or reference.is_archived:
        raise ValidationError({"reference_id": "Choose an available reference design."})
    return reference


class TemplateListView(APIView):
    permission_classes = [permissions.IsAuthenticated]
    parser_classes = [JSONParser]

    def get(self, request):
        require_lead(request.user)
        templates = CertificateTemplate.objects.select_related("created_by", "reference", "reference__uploaded_by")
        status_filter = request.query_params.get("status")
        if status_filter in CertificateTemplate.Status.values:
            templates = templates.filter(status=status_filter)
        elif status_filter != "all":
            templates = templates.exclude(status=CertificateTemplate.Status.ARCHIVED)
        category = request.query_params.get("category")
        search = str(request.query_params.get("search") or "").strip()
        rows = [template for template in templates if not category or not template.categories or category in template.categories]
        if search:
            rows = [template for template in rows if search.lower() in (template.name + " " + template.description).lower()]
        return Response([template_payload(template, request.user) for template in rows])

    def post(self, request):
        require_lead(request.user)
        serializer = TemplateWriteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        reference = resolve_reference(data.get("reference_id"))
        template = CertificateTemplate.objects.create(
            name=data["name"].strip(),
            description=data.get("description", "").strip(),
            categories=sorted(set(data.get("categories") or CATEGORIES)),
            design=engine.normalize_design(data.get("design") or {}, reference),
            reference=reference,
            created_by=request.user,
            updated_by=request.user,
        )
        return Response(template_payload(template, request.user), status=status.HTTP_201_CREATED)


class TemplateDetailView(APIView):
    permission_classes = [permissions.IsAuthenticated]
    parser_classes = [JSONParser]

    def get(self, request, pk):
        require_lead(request.user)
        return Response(template_payload(get_object_or_404(CertificateTemplate, pk=pk), request.user))

    def patch(self, request, pk):
        require_lead(request.user)
        with transaction.atomic():
            template = get_object_or_404(CertificateTemplate.objects.select_for_update(), pk=pk)
            require_editor(request.user, template)
            if template.status == CertificateTemplate.Status.ARCHIVED:
                raise ValidationError({"detail": "Restore this template before editing it."})
            serializer = TemplateWriteSerializer(data=request.data, partial=True)
            serializer.is_valid(raise_exception=True)
            data = serializer.validated_data
            changed_design = False
            if "reference_id" in request.data:
                template.reference = resolve_reference(data.get("reference_id"))
                changed_design = True
            if "design" in data or changed_design:
                design = engine.normalize_design(data.get("design", template.design), template.reference)
                changed_design = changed_design or design != engine.template_design(template)
                template.design = design
            for field in ("name", "description"):
                if field in data:
                    setattr(template, field, data[field].strip())
            if "categories" in data:
                template.categories = sorted(set(data["categories"] or CATEGORIES))
            if changed_design:
                # Published certificates froze their own copy, so this only reaches drafts and new ones.
                template.version += 1
            template.updated_by = request.user
            template.save()
        return Response(template_payload(template, request.user))


class TemplateDuplicateView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, pk):
        require_lead(request.user)
        source = get_object_or_404(CertificateTemplate, pk=pk)
        copy = CertificateTemplate.objects.create(
            name=(str(request.data.get("name") or "").strip() or "{} (copy)".format(source.name))[:120],
            description=source.description,
            categories=list(source.categories or []),
            design=engine.template_design(source),
            reference=source.reference if source.reference_id and not source.reference.is_archived else None,
            duplicated_from=source,
            created_by=request.user,
            updated_by=request.user,
        )
        return Response(template_payload(copy, request.user), status=status.HTTP_201_CREATED)


class TemplateStatusView(APIView):
    """POST .../publish/, .../archive/ or .../restore/."""

    permission_classes = [permissions.IsAuthenticated]
    action = None

    def post(self, request, pk):
        require_lead(request.user)
        template = get_object_or_404(CertificateTemplate, pk=pk)
        require_editor(request.user, template)
        if self.action == "publish":
            if template.reference_id and template.reference.is_archived:
                raise ValidationError({"detail": "Its reference design is archived. Choose another before publishing."})
            template.status = CertificateTemplate.Status.PUBLISHED
            template.published_at = template.published_at or timezone.now()
        elif self.action == "archive":
            template.status = CertificateTemplate.Status.ARCHIVED
        else:
            template.status = CertificateTemplate.Status.DRAFT
        template.updated_by = request.user
        template.save(update_fields=["status", "published_at", "updated_by", "updated_at"])
        return Response(template_payload(template, request.user))


def png_response(pdf, width=1100):
    response = HttpResponse(engine.pdf_to_png(pdf, width), content_type="image/png")
    response["Cache-Control"] = "private, max-age=60"
    return response


def preview_sample(request):
    raw = request.data.get("sample") if hasattr(request, "data") and isinstance(request.data, dict) else None
    return engine.sample_data(raw if isinstance(raw, dict) else request.query_params)


class TemplatePreviewView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, pk):
        require_lead(request.user)
        template = get_object_or_404(CertificateTemplate, pk=pk)
        width = 640 if request.query_params.get("size") == "thumb" else 1100
        return png_response(engine.render_pdf(engine.template_design(template), preview_sample(request)), width)


class TemplateTestPdfView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, pk):
        require_lead(request.user)
        template = get_object_or_404(CertificateTemplate, pk=pk)
        response = HttpResponse(engine.render_pdf(engine.template_design(template), preview_sample(request)), content_type="application/pdf")
        response["Content-Disposition"] = 'attachment; filename="template-{}-test.pdf"'.format(template.id)
        return response


class DraftPreviewView(APIView):
    """Preview an unsaved design while the Lead edits it (PNG, or PDF with ?as=pdf)."""

    permission_classes = [permissions.IsAuthenticated]
    parser_classes = [JSONParser]

    def post(self, request):
        require_lead(request.user)
        reference = resolve_reference(request.data.get("reference_id"))
        design = engine.normalize_design(request.data.get("design") or {}, reference)
        pdf = engine.render_pdf(design, preview_sample(request))
        if request.query_params.get("as") == "pdf":
            response = HttpResponse(pdf, content_type="application/pdf")
            response["Content-Disposition"] = 'attachment; filename="certificate-test.pdf"'
            return response
        return png_response(pdf)


# ---------------------------------------------------------------- choosing a design when issuing

class DesignListView(APIView):
    """Built-in designs plus published library templates, for the issuing screens."""

    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        require_lead(request.user)
        category = request.query_params.get("category")
        builtins = [
            {"kind": "builtin", "key": key, "name": preset["label"], "preview_url": "/api/certificate-designs/builtin/{}/preview.png".format(key)}
            for key, preset in engine.BUILTIN_DESIGNS.items()
        ]
        templates = [
            {"kind": "template", "id": template.id, "name": template.name, "version": template.version,
             "description": template.description, "preview_url": "/api/certificate-templates/{}/preview.png?size=thumb&v={}".format(template.id, template.version)}
            for template in CertificateTemplate.objects.filter(status=CertificateTemplate.Status.PUBLISHED).order_by("name")
            if not category or not template.categories or category in template.categories
        ]
        return Response({"builtins": builtins, "templates": templates})


class BuiltinPreviewView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, key):
        require_lead(request.user)
        if key not in engine.BUILTIN_DESIGNS:
            raise Http404
        width = 640 if request.query_params.get("size") != "full" else 1100
        return png_response(engine.render_pdf(engine.default_design(key), preview_sample(request)), width)


class IssuePreviewView(APIView):
    """The certificate an issuing screen is about to generate, drawn by the same code as the PDF.

    The screen sends the same wording it will submit; the wording rules (event name appended to
    the description, date ranges, signature blocks) are the ones certificate_data applies to a
    stored certificate. Only the certificate ID is a placeholder until generation.
    """

    permission_classes = [permissions.IsAuthenticated]
    parser_classes = [JSONParser]

    def post(self, request):
        require_lead(request.user)
        from .certificate_signatories import COURSE_ROLES, parse_signatories

        data = request.data
        choice = design_choice(data)
        design = engine.template_design(choice["template_ref"]) if choice["template_ref"] else engine.default_design(choice["template"])
        sample = engine.sample_data()

        def text(key, limit=400):
            return str(data.get(key) or "").strip()[:limit]

        def day(key):
            try:
                return date.fromisoformat(text(key, 10)) if text(key, 10) else None
            except ValueError:
                return None

        sample.update({
            "title": text("title", 200) or sample["title"],
            "recipient_name": text("recipient_name", 200) or "Student Name",
            "description": engine.description_text(text("description"), text("event_name", 200)),
            # the institutional designs print the event name on its own line above the student's name
            "event_name": text("event_name", 200),
            "description_plain": engine.description_text(text("description"), None),
            "achievement": text("achievement_statement"),
            "dates": engine.dates_text(day("start_date"), day("end_date"), text("event_category", 60)),
            "team_id": text("team_id", 60) or None,
            "issue_date": day("issue_date") or timezone.localdate(),
            "certificate_id": "SLTC-{}-PREVIEW".format(timezone.localdate().strftime("%Y%m")),
        })
        sample["verify_url"] = engine.verify_url(sample["certificate_id"])
        parsed = parse_signatories(data.get("signatories"), COURSE_ROLES) if data.get("signatories") else None
        # Without chosen signatures a certificate prints the two default signature lines.
        sample["signatories"] = [
            {"name": "Community Lead", "designation": "Community Lead", "image": None},
            {"name": "Community Member", "designation": "Community Member", "image": None},
        ]
        if parsed:
            sample["signatories"] = [
                {"name": row["name"] or CertificateSignatoryRole(row["role"]).label, "designation": row["designation"], "image": row["signature"] or None}
                for row in parsed
            ]
        return png_response(engine.render_pdf(design, sample))


class DesignOptionsView(APIView):
    """Fonts, borders, patterns and the default layout per built-in design, for the editor."""

    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        require_lead(request.user)
        return Response({
            "builtins": [{"key": key, "name": preset["label"]} for key, preset in engine.BUILTIN_DESIGNS.items()],
            "fonts": {role: [{"key": key, "label": engine.FONTS[key][2]} for key in keys] for role, keys in engine.FONT_ROLES.items()},
            "borders": list(engine.BORDERS),
            "patterns": list(engine.PATTERNS),
            "fields": list(engine.FIELD_KEYS),
            "min_sizes": engine.MIN_SIZES,
            "max_sizes": engine.MAX_SIZES,
            "defaults": {key: {orientation: engine.default_design(key, orientation) for orientation in ("landscape", "portrait")} for key in engine.BUILTIN_DESIGNS},
            "categories": list(CATEGORIES),
        })
