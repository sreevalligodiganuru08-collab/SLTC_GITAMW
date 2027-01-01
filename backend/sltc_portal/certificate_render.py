"""One rendering engine for every certificate design (built-in, customised or reference-based).

The browser preview is a PNG of the very PDF this module draws, so preview and download
cannot drift apart. Certificates made before the engine existed (``renderer == "legacy"``)
keep printing through ``views.build_general_certificate_pdf`` unchanged.

A *design* is a plain dict (stored on CertificateTemplate.design, and frozen into
Certificate.template_snapshot at publication)::

    {
      "base": "classic-gold",            # one of BUILTIN_DESIGNS: background, border, ornaments
      "orientation": "landscape",        # or "portrait"
      "page_size": "A4",                 # "A4", "Letter" or "reference" (the upload's own size)
      "background": "builtin",           # or "reference"
      "reference": {...} | None,         # filled in from CertificateReferenceDesign
      "colors": {"background", "primary", "accent", "text", "muted"},
      "border": "double",                # double | single | thick | band | none
      "decorations": {"corners": bool, "seal": bool, "pattern": "none|dots|grid|rays|waves"},
      "logo": True, "qr": True,
      "fonts": {"title", "name", "body", "accent"},   # keys of FONTS
      "fields": {name: {"x", "y", "w", "size", "align", "visible", "color"}},
    }

The four *institutional* designs (``layout == "institutional"``) add the college and department
header, a programme/event line and their own frame artwork. They are drawn by
``_draw_institutional_frame`` / ``_draw_institutional_overlay``; every other design goes through
the original ``_draw_frame`` / ``_draw_overlay`` untouched, so existing templates, snapshots and
issued certificates print exactly as before.

Field positions are fractions of the page: ``x`` is the anchor (centre for centred text),
``y`` the first baseline measured from the top, ``w`` the text box width.
"""
import copy
import hashlib
import os
from datetime import date
from io import BytesIO

from django.conf import settings
from django.utils import timezone

FONT_DIR = os.path.join(os.path.dirname(__file__), "certificate_fonts")

# key -> (ReportLab name, file, label shown to Leads)
FONTS = {
    "playfair-semibold": ("SLTC-PlayfairDisplay-SemiBold", "PlayfairDisplay-SemiBold.ttf", "Playfair Display SemiBold"),
    "playfair-bold": ("SLTC-PlayfairDisplay-Bold", "PlayfairDisplay-Bold.ttf", "Playfair Display Bold"),
    "cormorant-medium": ("SLTC-Cormorant-Medium", "CormorantGaramond-Medium.ttf", "Cormorant Garamond Medium"),
    "cormorant-semibold": ("SLTC-Cormorant-SemiBold", "CormorantGaramond-SemiBold.ttf", "Cormorant Garamond SemiBold"),
    "cormorant-bold": ("SLTC-Cormorant-Bold", "CormorantGaramond-Bold.ttf", "Cormorant Garamond Bold"),
    "cormorant-medium-italic": ("SLTC-Cormorant-MediumItalic", "CormorantGaramond-MediumItalic.ttf", "Cormorant Garamond Medium Italic"),
    "cormorant-semibold-italic": ("SLTC-Cormorant-SemiBoldItalic", "CormorantGaramond-SemiBoldItalic.ttf", "Cormorant Garamond SemiBold Italic"),
    "greatvibes": ("SLTC-GreatVibes", "GreatVibes-Regular.ttf", "Great Vibes (decorative)"),
    "inter": ("SLTC-Inter-Regular", "Inter-Regular.ttf", "Inter Regular"),
    "inter-medium": ("SLTC-Inter-Medium", "Inter-Medium.ttf", "Inter Medium"),
    "inter-semibold": ("SLTC-Inter-SemiBold", "Inter-SemiBold.ttf", "Inter SemiBold"),
    "inter-bold": ("SLTC-Inter-Bold", "Inter-Bold.ttf", "Inter Bold"),
}
FONT_ROLES = {
    # Decorative Great Vibes is offered only for the "presented to" line, never for names or IDs.
    "title": ("playfair-semibold", "playfair-bold", "cormorant-bold", "cormorant-semibold", "inter-bold"),
    "name": ("cormorant-semibold-italic", "cormorant-medium-italic", "cormorant-bold", "cormorant-semibold", "playfair-semibold", "inter-semibold"),
    "body": ("inter", "inter-medium", "cormorant-medium"),
    "accent": ("greatvibes", "cormorant-medium-italic", "inter-medium"),
}
_registered = False


def register_fonts():
    global _registered
    if _registered:
        return
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont

    for face, filename, _label in FONTS.values():
        pdfmetrics.registerFont(TTFont(face, os.path.join(FONT_DIR, filename)))
    _registered = True


def font(key, role):
    if key not in FONT_ROLES[role]:
        key = FONT_ROLES[role][0]
    return FONTS[key][0]


def bold_body(body_key):
    return FONTS["inter-semibold"][0] if body_key.startswith("inter") else FONTS["cormorant-bold"][0]


# ---------------------------------------------------------------- designs

NAVY, DEEP_NAVY, GOLD, IVORY, CREAM, MUTED, TEAL, ROYAL = (
    "#102A52", "#071B3A", "#C99A35", "#FFFEFA", "#F8F5EC", "#5C6A80", "#0F766E", "#1E40AF",
)

BUILTIN_DESIGNS = {
    "classic-gold": {"label": "Classic Gold", "colors": {"background": CREAM, "primary": NAVY, "accent": GOLD, "text": DEEP_NAVY, "muted": MUTED}, "border": "double", "decorations": {"corners": True, "seal": False, "pattern": "none"}},
    "royal-gold": {"label": "Royal Blue & Gold", "colors": {"background": IVORY, "primary": NAVY, "accent": GOLD, "text": DEEP_NAVY, "muted": MUTED, "extra": ROYAL}, "border": "double", "decorations": {"corners": False, "seal": False, "pattern": "rays"}},
    "modern-navy": {"label": "Premium Navy", "colors": {"background": IVORY, "primary": NAVY, "accent": GOLD, "text": DEEP_NAVY, "muted": MUTED}, "border": "band", "decorations": {"corners": False, "seal": False, "pattern": "none"}},
    "minimal": {"label": "Modern Minimal", "colors": {"background": "#FFFFFF", "primary": NAVY, "accent": GOLD, "text": DEEP_NAVY, "muted": MUTED}, "border": "single", "decorations": {"corners": False, "seal": False, "pattern": "none"}},
    "achievement": {"label": "Academic Excellence", "colors": {"background": CREAM, "primary": NAVY, "accent": GOLD, "text": DEEP_NAVY, "muted": MUTED}, "border": "thick", "decorations": {"corners": False, "seal": True, "pattern": "none"}},
    "technology": {"label": "Modern Technology", "colors": {"background": "#FFFFFF", "primary": NAVY, "accent": GOLD, "text": DEEP_NAVY, "muted": MUTED, "extra": "#2563EB"}, "border": "single", "decorations": {"corners": False, "seal": False, "pattern": "grid"}},
    "ivory": {"label": "Elegant Ivory", "colors": {"background": "#FBF7EE", "primary": NAVY, "accent": GOLD, "text": DEEP_NAVY, "muted": MUTED}, "border": "double", "decorations": {"corners": True, "seal": False, "pattern": "none"}},
    "innovation": {"label": "Creative Innovation", "colors": {"background": "#FFFFFF", "primary": NAVY, "accent": GOLD, "text": DEEP_NAVY, "muted": MUTED, "extra": TEAL}, "border": "single", "decorations": {"corners": False, "seal": False, "pattern": "waves"}},
    # Institutional designs: college + department header, programme line, own frame artwork.
    "institutional-classic": {
        "label": "Classic Institutional", "layout": "institutional",
        "colors": {"background": "#FBF6EA", "primary": NAVY, "accent": GOLD, "text": DEEP_NAVY, "muted": MUTED},
        "border": "double", "decorations": {"corners": True, "seal": False, "pattern": "none"},
        "fonts": {"title": "playfair-bold", "name": "cormorant-semibold-italic", "body": "inter", "accent": "cormorant-medium-italic"},
    },
    "institutional-modern": {
        "label": "Modern Academic", "layout": "institutional",
        "colors": {"background": "#FFFFFF", "primary": NAVY, "accent": GOLD, "text": DEEP_NAVY, "muted": MUTED, "extra": "#E9EEF6"},
        "border": "single", "decorations": {"corners": False, "seal": False, "pattern": "none"},
        "fonts": {"title": "inter-bold", "name": "playfair-semibold", "body": "inter", "accent": "inter-medium"},
    },
    "institutional-heritage": {
        "label": "Premium Heritage", "layout": "institutional",
        "colors": {"background": "#FFFCF4", "primary": NAVY, "accent": GOLD, "text": DEEP_NAVY, "muted": MUTED},
        "border": "thick", "decorations": {"corners": True, "seal": False, "pattern": "none"},
        "fonts": {"title": "cormorant-bold", "name": "cormorant-semibold-italic", "body": "cormorant-medium", "accent": "greatvibes"},
    },
    "institutional-tech": {
        "label": "Technology Innovation", "layout": "institutional",
        "colors": {"background": "#FFFDF8", "primary": NAVY, "accent": GOLD, "text": DEEP_NAVY, "muted": MUTED, "extra": "#3A5A8C"},
        "border": "single", "decorations": {"corners": False, "seal": False, "pattern": "grid"},
        "fonts": {"title": "inter-bold", "name": "inter-semibold", "body": "inter", "accent": "inter-medium"},
    },
}
INSTITUTIONAL_STYLES = ("institutional-classic", "institutional-modern", "institutional-heritage", "institutional-tech")
BORDERS = ("double", "single", "thick", "band", "none")
PATTERNS = ("none", "dots", "grid", "rays", "waves")
# "event" (programme / event name) exists only on institutional designs.
FIELD_KEYS = ("logo", "organization", "title", "event", "presented", "name", "description", "signatures", "footer", "qr")
ALIGNS = ("left", "center", "right")
COLOR_KEYS = ("background", "primary", "accent", "text", "muted", "extra")

DEFAULT_FIELDS = {
    "landscape": {
        "logo": {"x": .5, "y": .065, "size": .135},
        "organization": {"x": .5, "y": .245, "w": .8, "size": 12},
        "title": {"x": .5, "y": .345, "w": .8, "size": 30},
        "presented": {"x": .5, "y": .435, "w": .7, "size": 22},
        "name": {"x": .5, "y": .535, "w": .74, "size": 40},
        "description": {"x": .5, "y": .615, "w": .66, "size": 12},
        "signatures": {"x": .47, "y": .81, "w": .7, "size": 10.5},
        "footer": {"x": .5, "y": .925, "w": .8, "size": 9.5},
        "qr": {"x": .895, "y": .715, "size": .095},
    },
    "portrait": {
        "logo": {"x": .5, "y": .06, "size": .1},
        "organization": {"x": .5, "y": .2, "w": .84, "size": 12},
        "title": {"x": .5, "y": .29, "w": .84, "size": 30},
        "presented": {"x": .5, "y": .37, "w": .8, "size": 22},
        "name": {"x": .5, "y": .455, "w": .82, "size": 38},
        "description": {"x": .5, "y": .53, "w": .76, "size": 12},
        "signatures": {"x": .5, "y": .84, "w": .84, "size": 10.5},
        "footer": {"x": .5, "y": .935, "w": .84, "size": 9.5},
        "qr": {"x": .85, "y": .675, "size": .1},
    },
}
# Institutional layout. "logo" places the pair of logos (x = centre of the pair, w = distance
# between the two logo centres, size = logo height); "organization" is the college and
# department text between them.
INSTITUTIONAL_FIELDS = {
    "landscape": {
        "logo": {"x": .5, "y": .078, "size": .15, "w": .64},
        "organization": {"x": .5, "y": .118, "w": .44, "size": 17},
        "title": {"x": .5, "y": .375, "w": .8, "size": 31},
        "event": {"x": .5, "y": .44, "w": .72, "size": 18},
        "presented": {"x": .5, "y": .505, "w": .7, "size": 15},
        "name": {"x": .5, "y": .592, "w": .72, "size": 40},
        "description": {"x": .5, "y": .655, "w": .64, "size": 12},
        "signatures": {"x": .45, "y": .842, "w": .64, "size": 10.5},
        "footer": {"x": .45, "y": .928, "w": .7, "size": 9.5},
        "qr": {"x": .868, "y": .712, "size": .1},
    },
    "portrait": {
        "logo": {"x": .5, "y": .062, "size": .08, "w": .68},
        "organization": {"x": .5, "y": .086, "w": .46, "size": 14},
        "title": {"x": .5, "y": .275, "w": .82, "size": 28},
        "event": {"x": .5, "y": .33, "w": .78, "size": 17},
        "presented": {"x": .5, "y": .392, "w": .78, "size": 15},
        "name": {"x": .5, "y": .462, "w": .8, "size": 36},
        "description": {"x": .5, "y": .522, "w": .74, "size": 12},
        "signatures": {"x": .5, "y": .735, "w": .84, "size": 10.5},
        "footer": {"x": .5, "y": .94, "w": .84, "size": 9.5},
        "qr": {"x": .5, "y": .8, "size": .1},
    },
}
# Per-style adjustments to the institutional layout (same keys as above).
INSTITUTIONAL_FIELD_TWEAKS = {
    "institutional-heritage": {
        "landscape": {"title": {"size": 34}, "name": {"size": 42}, "signatures": {"y": .822}, "footer": {"y": .9}, "qr": {"y": .69}},
        "portrait": {"title": {"size": 31}, "signatures": {"y": .725}, "footer": {"y": .922}, "qr": {"y": .785}},
    },
    "institutional-tech": {"landscape": {"title": {"size": 29}, "name": {"size": 36}}, "portrait": {"title": {"size": 26}, "name": {"size": 33}}},
    "institutional-modern": {"landscape": {"title": {"size": 28}}, "portrait": {"title": {"size": 25}}},
}
# The navy band on "modern-navy" sits on the left edge, so its text block moves right.
BASE_FIELD_SHIFT = {"modern-navy": .055}
MIN_SIZES = {"organization": 10, "title": 20, "event": 12, "presented": 13, "name": 22, "description": 11, "signatures": 10, "footer": 9}
MAX_SIZES = {"organization": 22, "title": 44, "event": 28, "presented": 34, "name": 60, "description": 16, "signatures": 14, "footer": 13}
PAGE_SIZES = {"A4": (595.2756, 841.8898), "Letter": (612.0, 792.0)}


def _hex(value, fallback):
    value = str(value or "").strip()
    if len(value) == 7 and value.startswith("#"):
        try:
            int(value[1:], 16)
            return value.upper()
        except ValueError:
            pass
    return fallback


def _num(value, fallback, low, high):
    try:
        value = float(value)
    except (TypeError, ValueError):
        return fallback
    return max(low, min(high, value))


def default_design(base="classic-gold", orientation="landscape"):
    base = base if base in BUILTIN_DESIGNS else "classic-gold"
    orientation = orientation if orientation in DEFAULT_FIELDS else "landscape"
    preset = BUILTIN_DESIGNS[base]
    if preset.get("layout") == "institutional":
        return _institutional_default(base, orientation, preset)
    fields = copy.deepcopy(DEFAULT_FIELDS[orientation])
    shift = BASE_FIELD_SHIFT.get(base, 0) if orientation == "landscape" else 0
    for key, spec in fields.items():
        if key != "qr":
            spec["x"] = round(spec["x"] + shift, 4)
            if "w" in spec and shift:
                spec["w"] = round(spec["w"] - 2 * shift, 4)
        spec.setdefault("align", "center")
        spec.setdefault("visible", True)
    return {
        "base": base,
        "orientation": orientation,
        "page_size": "A4",
        "background": "builtin",
        "reference": None,
        "colors": dict(preset["colors"]),
        "border": preset["border"],
        "decorations": dict(preset["decorations"]),
        "logo": True,
        "qr": True,
        "fonts": {"title": "playfair-semibold", "name": "cormorant-semibold-italic", "body": "inter", "accent": "greatvibes"},
        "fields": fields,
    }


def _institutional_default(base, orientation, preset):
    fields = copy.deepcopy(INSTITUTIONAL_FIELDS[orientation])
    for key, tweak in INSTITUTIONAL_FIELD_TWEAKS.get(base, {}).get(orientation, {}).items():
        fields[key].update(tweak)
    for spec in fields.values():
        spec.setdefault("align", "center")
        spec.setdefault("visible", True)
    return {
        "base": base,
        "layout": "institutional",
        "orientation": orientation,
        "page_size": "A4",
        "background": "builtin",
        "reference": None,
        "colors": dict(preset["colors"]),
        "border": preset["border"],
        "decorations": dict(preset["decorations"]),
        "logo": True,
        "qr": True,
        "fonts": dict(preset["fonts"]),
        "fields": fields,
    }


def normalize_design(raw, reference=None):
    """Return a complete, safe design from Lead input. Unknown keys are dropped."""
    raw = raw if isinstance(raw, dict) else {}
    if raw.get("format") == "canvas":
        # element-based designs from the visual editor (certificate_canvas.py)
        from .certificate_canvas import normalize_canvas

        return normalize_canvas(raw)
    orientation = raw.get("orientation") if raw.get("orientation") in DEFAULT_FIELDS else "landscape"
    if reference is not None:
        orientation = reference.orientation
    design = default_design(raw.get("base"), orientation)
    preset_colors = design["colors"]
    colors = raw.get("colors") if isinstance(raw.get("colors"), dict) else {}
    design["colors"] = {key: _hex(colors.get(key), preset_colors.get(key, NAVY)) for key in COLOR_KEYS if key in colors or key in preset_colors}
    if raw.get("border") in BORDERS:
        design["border"] = raw["border"]
    decorations = raw.get("decorations") if isinstance(raw.get("decorations"), dict) else {}
    design["decorations"] = {
        "corners": bool(decorations.get("corners", design["decorations"]["corners"])),
        "seal": bool(decorations.get("seal", design["decorations"]["seal"])),
        "pattern": decorations.get("pattern") if decorations.get("pattern") in PATTERNS else design["decorations"]["pattern"],
    }
    design["logo"] = bool(raw.get("logo", True))
    design["qr"] = bool(raw.get("qr", True))
    fonts = raw.get("fonts") if isinstance(raw.get("fonts"), dict) else {}
    design["fonts"] = {role: (fonts.get(role) if fonts.get(role) in FONT_ROLES[role] else design["fonts"][role]) for role in FONT_ROLES}
    if raw.get("page_size") in ("A4", "Letter"):
        design["page_size"] = raw["page_size"]
    fields = raw.get("fields") if isinstance(raw.get("fields"), dict) else {}
    for key, defaults in design["fields"].items():
        given = fields.get(key) if isinstance(fields.get(key), dict) else {}
        spec = dict(defaults)
        spec["x"] = round(_num(given.get("x"), defaults["x"], 0.02, 0.98), 4)
        spec["y"] = round(_num(given.get("y"), defaults["y"], 0.02, 0.98), 4)
        if "w" in defaults:
            spec["w"] = round(_num(given.get("w"), defaults["w"], 0.15, 0.96), 4)
        if key in ("logo", "qr"):
            spec["size"] = round(_num(given.get("size"), defaults["size"], 0.04, 0.3), 4)
        else:
            spec["size"] = round(_num(given.get("size"), defaults["size"], MIN_SIZES[key], MAX_SIZES[key]), 2)
        spec["align"] = given.get("align") if given.get("align") in ALIGNS else defaults.get("align", "center")
        spec["visible"] = bool(given.get("visible", defaults.get("visible", True)))
        if given.get("color") in COLOR_KEYS:
            spec["color"] = given["color"]
        design["fields"][key] = spec
    if reference is not None:
        design["background"] = "reference"
        design["page_size"] = "reference"
        design["reference"] = reference_payload(reference)
        # A reference brings its own artwork: no built-in border or ornaments unless asked for.
        if not raw.get("keep_builtin_frame"):
            design["border"] = raw.get("border") if raw.get("border") in BORDERS else "none"
            design["decorations"] = {"corners": bool(decorations.get("corners", False)), "seal": bool(decorations.get("seal", False)), "pattern": decorations.get("pattern") if decorations.get("pattern") in PATTERNS else "none"}
    return design


def reference_payload(reference):
    return {
        "id": reference.id,
        "file": reference.file.name,
        "sha256": reference.sha256,
        "kind": reference.kind,
        "width_pt": reference.width_pt,
        "height_pt": reference.height_pt,
    }


def page_dimensions(design):
    if design.get("background") == "reference" and design.get("reference"):
        return float(design["reference"]["width_pt"]), float(design["reference"]["height_pt"])
    short, long_ = PAGE_SIZES.get(design.get("page_size"), PAGE_SIZES["A4"])
    return (long_, short) if design.get("orientation") != "portrait" else (short, long_)


# ---------------------------------------------------------------- data

# Institutional header text for the institutional designs (settings.CERTIFICATE_INSTITUTION may
# override any of the three lines).
INSTITUTION = {
    "college": "Gouthami Institute of Technology and Management for Women",
    "place": "Autonomous, Proddatur",
    "department": "Department of Computer Science and Engineering (AI & ML)",
}
ASSET_DIR = os.path.join(os.path.dirname(__file__), "certificate_assets")
# Transparent-background copy of public/assets/gitamw-college-emblem.png (see certificate_assets/README.md).
COLLEGE_LOGO = os.path.join(ASSET_DIR, "gitamw-emblem.png")


def institution():
    configured = getattr(settings, "CERTIFICATE_INSTITUTION", None) or {}
    return {key: str(configured.get(key) or value) for key, value in INSTITUTION.items()}


SAMPLE_DATA = {
    "title": "Certificate of Completion",
    "organization": "STUDENT-LED TECH COMMUNITY",
    "college": "",
    "presented": "This certificate is proudly presented to",
    "recipient_name": "Aanya Lakshmi Reddy",
    "description": "has successfully completed the course requirements in Full-Stack Web Development.",
    "event_name": "Full-Stack Web Development",
    "description_plain": "has successfully completed the course requirements.",
    "achievement": "",
    "dates": "Course dates: 6 January 2027 – 5 February 2027",
    "certificate_id": "SLTC-202701-SAMPLE0001",
    "team_id": None,
    "issue_date": date(2027, 2, 10),
    "verify_url": "",
    "signatories": [
        {"name": "Community Lead", "designation": "Community Lead, SLTC", "image": None},
        {"name": "Faculty Coordinator", "designation": "Faculty Coordinator", "image": None},
    ],
}


def public_site_url():
    """The public address of the portal, used for certificate QR codes.

    SITE_URL is the deployed address and always wins. Without it (local development) the
    portal's own configured frontend address is used: the first trusted origin, which is where
    /verify-certificate/ is served. A QR code is therefore never left off a certificate.
    """
    base = str(getattr(settings, "SITE_URL", "") or "").strip().rstrip("/")
    if base:
        return base
    for origin in getattr(settings, "CSRF_TRUSTED_ORIGINS", None) or []:
        origin = str(origin or "").strip().rstrip("/")
        if origin.startswith(("http://", "https://")) and "*" not in origin:
            return origin
    return ""


def verify_url(certificate_id):
    """The public verification page for one certificate; the QR code encodes exactly this."""
    from urllib.parse import quote

    base = public_site_url()
    return "{}/verify-certificate/{}".format(base, quote(str(certificate_id), safe="-_")) if base and certificate_id else ""


QR_MIN_PT = 56.0  # about 2 cm: comfortably scannable from print


def draw_qr(page, url, left, bottom, size, dark="#000000"):
    """Draw a real, scannable QR code for ``url`` with its white quiet zone.

    ``left``/``bottom`` are ReportLab page coordinates of the square (quiet zone included).
    Error correction is level M. The modules are always dark on white, whatever the design's
    colours, so the code keeps its contrast.
    """
    from reportlab.graphics import renderPDF
    from reportlab.graphics.barcode.qr import QrCodeWidget
    from reportlab.graphics.shapes import Drawing
    from reportlab.lib.colors import HexColor

    if not url:
        return False
    size = max(float(size), QR_MIN_PT)
    widget = QrCodeWidget(url, barLevel="M", barBorder=4)
    widget.barFillColor = HexColor(dark if _is_dark(dark) else "#000000")
    x0, y0, x1, y1 = widget.getBounds()
    drawing = Drawing(size, size, transform=[size / (x1 - x0), 0, 0, size / (y1 - y0), 0, 0])
    drawing.add(widget)
    page.saveState()
    page.setFillColor(HexColor("#FFFFFF"))
    page.setFillAlpha(1)
    page.rect(left, bottom, size, size, fill=1, stroke=0)
    renderPDF.draw(drawing, page, left, bottom)
    page.restoreState()
    return True


def _is_dark(hex_value):
    value = str(hex_value or "").lstrip("#")
    if len(value) != 6:
        return False
    r, g, b = (int(value[i:i + 2], 16) for i in (0, 2, 4))
    return (0.2126 * r + 0.7152 * g + 0.0722 * b) < 90


def _date_text(value):
    return value.strftime("%d %B %Y").lstrip("0") if value else ""


DEFAULT_DESCRIPTION = "is hereby recognized for outstanding participation and contribution."


def description_text(description, event_name):
    description = str(description or DEFAULT_DESCRIPTION)
    return "{}{}.".format(description.rstrip("."), " in {}".format(event_name) if event_name else "")


def dates_text(start, end, event_category):
    if start and end and start != end:
        dates = "{} – {}".format(_date_text(start), _date_text(end))
    else:
        dates = _date_text(start or end)
    return "{}: {}".format("Course dates" if event_category == "Course" else "Event dates", dates) if dates else ""


def certificate_data(certificate):
    """The text and images printed on a stored certificate."""
    from .certificate_signatories import pdf_signatories
    from .views import CERTIFICATE_COLLEGE_NAME

    message = description_text(certificate.description, certificate.event_name)
    start, end = certificate.event_date, certificate.completion_date
    if certificate.hackathon_id and certificate.hackathon:
        start = timezone.localtime(certificate.hackathon.starts_at).date()
        end = timezone.localtime(certificate.hackathon.ends_at).date()
    dates = dates_text(start, end, certificate.event_category)
    rows = pdf_signatories(certificate)
    if rows:
        signatories = [{"name": row.name or row.get_role_display(), "designation": row.designation, "image": row.signature or None} for row in rows]
    else:
        signatories = [
            {"name": certificate.signatory_name or "Community Lead", "designation": certificate.signatory_designation or "Community Lead", "image": certificate.community_lead_signature or None},
            {"name": certificate.second_signatory_name or "Community Member", "designation": certificate.second_signatory_designation or "Community Member", "image": certificate.community_member_signature or None},
        ]
    return {
        "title": certificate.title or certificate.certificate_type,
        "organization": "STUDENT-LED TECH COMMUNITY",
        "college": certificate.college or CERTIFICATE_COLLEGE_NAME,
        "presented": "This certificate is proudly presented to",
        "recipient_name": certificate.recipient_name,
        "description": message,
        # Institutional designs print the event on its own line, so they use the plain description.
        "event_name": certificate.event_name or "",
        "description_plain": description_text(certificate.description, None) if certificate.event_name else message,
        "institution": institution(),
        "achievement": certificate.achievement_statement or "",
        "dates": dates,
        "certificate_id": certificate.certificate_id,
        "team_id": certificate.team_id,
        "issue_date": certificate.issue_date or timezone.localtime(certificate.created_at).date(),
        "verify_url": verify_url(certificate.certificate_id),
        "signatories": signatories,
    }


def sample_data(overrides=None):
    from .views import CERTIFICATE_COLLEGE_NAME

    data = dict(SAMPLE_DATA, college=CERTIFICATE_COLLEGE_NAME, verify_url=verify_url(SAMPLE_DATA["certificate_id"]), institution=institution())
    for key in ("title", "recipient_name", "description", "achievement", "dates", "event_name"):
        value = (overrides or {}).get(key)
        if isinstance(value, str) and value.strip():
            data[key] = value.strip()[:400]
    if isinstance((overrides or {}).get("description"), str) and overrides["description"].strip():
        data["description_plain"] = data["description"]
    return data


# ---------------------------------------------------------------- drawing

def _color(design, spec, default_key):
    from reportlab.lib.colors import HexColor

    colors = design["colors"]
    return HexColor(colors.get(spec.get("color") or default_key, colors.get(default_key, NAVY)))


def _lines(text, face, size, width):
    from reportlab.lib.utils import simpleSplit

    return simpleSplit(text, face, size, width) or [""]


def _draw_lines(page, lines, face, size, spec, page_w, baseline, leading):
    """Draw lines from ``baseline`` downwards; ``x`` is the left edge, centre or right edge by alignment."""
    align = spec.get("align", "center")
    x = spec["x"] * page_w
    for line in lines:
        if align == "left":
            page.drawString(x, baseline, line)
        elif align == "right":
            page.drawRightString(x, baseline, line)
        else:
            page.drawCentredString(x, baseline, line)
        baseline -= leading
    return baseline


def fit_text(text, face, size, minimum, width, max_lines):
    """Shrink from ``size`` until the text fits ``max_lines``; below the minimum it wraps instead."""
    from reportlab.pdfbase.pdfmetrics import stringWidth

    size = float(size)
    while size > minimum:
        lines = _lines(text, face, size, width)
        if len(lines) <= max_lines and all(stringWidth(line, face, size) <= width for line in lines):
            return size, lines
        size -= .5
    return minimum, _lines(text, face, minimum, width)


def _draw_frame(page, design, w, h):
    from reportlab.lib.colors import Color, HexColor

    colors = design["colors"]
    primary, accent = HexColor(colors["primary"]), HexColor(colors["accent"])
    extra = HexColor(colors.get("extra", colors["primary"]))
    base = design.get("base")
    unit = min(w, h)
    if design.get("background") != "reference":
        page.setFillColor(HexColor(colors["background"]))
        page.rect(0, 0, w, h, fill=1, stroke=0)

    pattern = design["decorations"].get("pattern", "none")
    if pattern == "grid":
        # Fine navy grid fading in from the right, as on the Modern Technology preview.
        page.saveState()
        step = unit * .04
        x = w * .55
        while x < w:
            page.setStrokeColor(Color(primary.red, primary.green, primary.blue, alpha=min(.16, .16 * (x - w * .55) / (w * .3))))
            page.setLineWidth(.4)
            page.line(x, 0, x, h)
            x += step
        y = 0
        while y < h:
            page.setStrokeColor(Color(primary.red, primary.green, primary.blue, alpha=.07))
            page.line(w * .7, y, w, y)
            y += step
        page.setFillColor(Color(extra.red, extra.green, extra.blue, alpha=.08))
        page.circle(w * .9, h * .85, unit * .2, fill=1, stroke=0)
        page.restoreState()
    elif pattern == "dots":
        page.saveState()
        page.setFillColor(Color(accent.red, accent.green, accent.blue, alpha=.35))
        step = unit * .035
        for row in range(6):
            for col in range(6):
                page.circle(w - unit * .09 - col * step, h - unit * .09 - row * step, unit * .0035, fill=1, stroke=0)
                page.circle(unit * .09 + col * step, unit * .09 + row * step, unit * .0035, fill=1, stroke=0)
        page.restoreState()
    elif pattern == "rays":
        # Royal Blue & Gold: a royal-blue corner sweep with a gold arc.
        page.saveState()
        page.setFillColor(extra)
        path = page.beginPath()
        path.moveTo(w * .84, 0)
        path.lineTo(w, 0)
        path.lineTo(w, h * .26)
        path.close()
        page.drawPath(path, fill=1, stroke=0)
        path = page.beginPath()
        path.moveTo(0, h)
        path.lineTo(w * .16, h)
        path.lineTo(0, h * .8)
        path.close()
        page.drawPath(path, fill=1, stroke=0)
        page.setStrokeColor(accent)
        page.setLineWidth(1.6)
        page.ellipse(w * .82, -h * .22, w * 1.12, h * .3, fill=0, stroke=1)
        page.restoreState()
    elif pattern == "waves":
        # Creative Innovation: layered teal and gold ribbons across the top-right corner.
        page.saveState()
        for index, (tone, alpha) in enumerate(((extra, .9), (accent, .85), (primary, .9))):
            page.setFillColor(Color(tone.red, tone.green, tone.blue, alpha=alpha))
            path = page.beginPath()
            offset = index * unit * .05
            path.moveTo(w * .62 + offset, h)
            path.curveTo(w * .78 + offset, h * .93, w * .86 + offset, h * .97, w, h * .78 - offset)
            path.lineTo(w, h)
            path.close()
            page.drawPath(path, fill=1, stroke=0)
        page.setFillColor(Color(extra.red, extra.green, extra.blue, alpha=.12))
        path = page.beginPath()
        path.moveTo(0, h * .2)
        path.curveTo(w * .12, h * .16, w * .2, h * .05, w * .3, 0)
        path.lineTo(0, 0)
        path.close()
        page.drawPath(path, fill=1, stroke=0)
        page.restoreState()

    border = design.get("border", "none")
    m = unit * .04
    if border == "double":
        page.setStrokeColor(accent)
        page.setLineWidth(1.6)
        page.rect(m, m, w - 2 * m, h - 2 * m, fill=0, stroke=1)
        page.setStrokeColor(primary)
        page.setLineWidth(.8)
        page.rect(m + 7, m + 7, w - 2 * m - 14, h - 2 * m - 14, fill=0, stroke=1)
    elif border == "single":
        page.setStrokeColor(primary)
        page.setLineWidth(1)
        page.rect(m, m, w - 2 * m, h - 2 * m, fill=0, stroke=1)
        page.setStrokeColor(accent)
        page.setLineWidth(.5)
        page.rect(m + 4, m + 4, w - 2 * m - 8, h - 2 * m - 8, fill=0, stroke=1)
    elif border == "thick":
        page.setStrokeColor(primary)
        page.setLineWidth(9)
        page.rect(m + 4.5, m + 4.5, w - 2 * m - 9, h - 2 * m - 9, fill=0, stroke=1)
        page.setStrokeColor(accent)
        page.setLineWidth(1.4)
        page.rect(m + 12, m + 12, w - 2 * m - 24, h - 2 * m - 24, fill=0, stroke=1)
    elif border == "band":
        band = w * .11 if w > h else w * .08
        page.setFillColor(primary)
        page.rect(0, 0, band, h, fill=1, stroke=0)
        page.setFillColor(accent)
        page.rect(band, 0, 3, h, fill=1, stroke=0)
        page.setStrokeColor(primary)
        page.setLineWidth(.8)
        page.rect(band + m * .6, m, w - band - m * 1.6, h - 2 * m, fill=0, stroke=1)

    if design["decorations"].get("corners"):
        page.saveState()
        page.setStrokeColor(accent)
        page.setLineWidth(1.4)
        inset, arm = m + 16, unit * .07
        for cx, cy, dx, dy in ((inset, inset, 1, 1), (w - inset, inset, -1, 1), (inset, h - inset, 1, -1), (w - inset, h - inset, -1, -1)):
            page.line(cx, cy, cx + dx * arm, cy)
            page.line(cx, cy, cx, cy + dy * arm)
            page.circle(cx + dx * 6, cy + dy * 6, 2.2, fill=0, stroke=1)
        page.restoreState()
    if design["decorations"].get("seal"):
        page.saveState()
        cx, cy, r = w * (.87 if w > h else .82), h * (.8 if w > h else .875), unit * .06
        page.setFillColor(accent)
        page.circle(cx, cy, r, fill=1, stroke=0)
        page.setStrokeColor(HexColor(colors["background"]))
        page.setLineWidth(1)
        page.circle(cx, cy, r * .8, fill=0, stroke=1)
        page.setFillColor(primary)
        page.circle(cx, cy, r * .55, fill=1, stroke=0)
        page.setFillColor(accent)
        page.setFont(FONTS["playfair-bold"][0], r * .38)
        page.drawCentredString(cx, cy - r * .13, "SLTC")
        page.restoreState()


def _image_reader(source):
    from reportlab.lib.utils import ImageReader

    if source is None:
        return None
    if isinstance(source, (bytes, bytearray)):
        return ImageReader(BytesIO(source))
    try:
        source.open("rb")
        data = source.read()
    except (FileNotFoundError, OSError, ValueError):
        return None
    finally:
        try:
            source.close()
        except (OSError, ValueError, AttributeError):
            pass
    return ImageReader(BytesIO(data)) if data else None


def _draw_overlay(page, design, data, w, h):
    from reportlab.lib.colors import HexColor
    from reportlab.lib.utils import ImageReader

    fields, fonts = design["fields"], design["fonts"]
    body_face = font(fonts["body"], "body")

    spec = fields["logo"]
    logo_path = os.path.join(settings.BASE_DIR.parent, "public", "assets", "sltc-primary-logo.png")
    if design.get("logo") and spec["visible"] and os.path.exists(logo_path):
        size = spec["size"] * h
        page.drawImage(ImageReader(logo_path), spec["x"] * w - size / 2, h * (1 - spec["y"]) - size,
                       width=size, height=size, preserveAspectRatio=True, mask="auto")

    spec = fields["organization"]
    if spec["visible"]:
        page.setFillColor(_color(design, spec, "primary"))
        face = bold_body(fonts["body"])
        page.setFont(face, spec["size"])
        baseline = h * (1 - spec["y"])
        _draw_lines(page, [data["organization"]], face, spec["size"], spec, w, baseline, 0)
        if data.get("college"):
            small = max(9.5, spec["size"] - 2)
            page.setFont(body_face, small)
            page.setFillColor(_color(design, {}, "muted"))
            lines = _lines(data["college"], body_face, small, spec["w"] * w)[:2]
            _draw_lines(page, lines, body_face, small, spec, w, baseline - small * 1.5, small * 1.3)

    spec = fields["title"]
    if spec["visible"]:
        face = font(fonts["title"], "title")
        size, lines = fit_text(str(data["title"]).upper(), face, spec["size"], MIN_SIZES["title"], spec["w"] * w, 2)
        page.setFont(face, size)
        page.setFillColor(_color(design, spec, "primary"))
        _draw_lines(page, lines[:2], face, size, spec, w, h * (1 - spec["y"]), size * 1.12)

    spec = fields["presented"]
    if spec["visible"]:
        face = font(fonts["accent"], "accent")
        page.setFont(face, spec["size"])
        page.setFillColor(_color(design, spec, "accent" if fonts["accent"] == "greatvibes" else "muted"))
        _draw_lines(page, [data["presented"]], face, spec["size"], spec, w, h * (1 - spec["y"]), 0)

    spec = fields["name"]
    name_bottom = h * (1 - spec["y"])
    if spec["visible"]:
        face = font(fonts["name"], "name")
        size, lines = fit_text(str(data["recipient_name"]), face, spec["size"], MIN_SIZES["name"], spec["w"] * w, 1)
        page.setFont(face, size)
        page.setFillColor(_color(design, spec, "text"))
        name_bottom = _draw_lines(page, lines[:3], face, size, spec, w, h * (1 - spec["y"]), size * 1.08) + size * 1.08
        # A short gold rule under the name.
        page.setStrokeColor(HexColor(design["colors"]["accent"]))
        page.setLineWidth(.9)
        rule = min(spec["w"] * w * .5, w * .28)
        anchor = spec["x"] * w
        page.line(anchor - rule / 2, name_bottom - size * .38, anchor + rule / 2, name_bottom - size * .38)

    spec = fields["description"]
    if spec["visible"]:
        size = spec["size"]
        width = spec["w"] * w
        # The description starts at its own position, or below a long (wrapped) name.
        baseline = min(h * (1 - spec["y"]), name_bottom - size * 2.2)
        page.setFillColor(_color(design, spec, "muted"))
        lines = _lines(data["description"], body_face, size, width)[:4]
        page.setFont(body_face, size)
        baseline = _draw_lines(page, lines, body_face, size, spec, w, baseline, size * 1.45)
        bold = bold_body(fonts["body"])
        for extra in (data.get("achievement"), data.get("dates")):
            if extra:
                page.setFont(bold, size - .5)
                page.setFillColor(_color(design, {}, "primary"))
                extra_lines = _lines(extra, bold, size - .5, width)[:2]
                baseline = _draw_lines(page, extra_lines, bold, size - .5, spec, w, baseline - size * .35, size * 1.4)

    spec = fields["signatures"]
    rows = [row for row in data.get("signatories") or [] if row][:5]
    if spec["visible"] and rows:
        line_y = h * (1 - spec["y"])
        left = (spec["x"] - spec["w"] / 2) * w
        slot = spec["w"] * w / len(rows)
        half = min(105, slot / 2 - 12)
        name_face = FONTS["inter-semibold"][0]
        for index, row in enumerate(rows):
            center = left + slot * (index + .5)
            reader = _image_reader(row.get("image"))
            if reader is not None:
                image_w = min(170, slot - 24)
                page.drawImage(reader, center - image_w / 2, line_y + 4, width=image_w, height=36,
                               preserveAspectRatio=True, anchor="c", mask="auto")
            page.setStrokeColor(HexColor(design["colors"]["accent"]))
            page.setLineWidth(.9)
            page.line(center - half, line_y, center + half, line_y)
            name_size, name_lines = fit_text(str(row.get("name") or ""), name_face, spec["size"], 10, slot - 12, 1)
            page.setFont(name_face, name_size)
            page.setFillColor(_color(design, {}, "primary"))
            page.drawCentredString(center, line_y - name_size - 4, name_lines[0])
            designation_size = max(9, spec["size"] - 1.5)
            page.setFont(body_face, designation_size)
            page.setFillColor(_color(design, {}, "muted"))
            for line_index, line in enumerate(_lines(str(row.get("designation") or ""), body_face, designation_size, slot - 12)[:2]):
                page.drawCentredString(center, line_y - name_size - 6 - designation_size * (1.25 * (line_index + 1)), line)

    spec = fields["footer"]
    if spec["visible"]:
        parts = []
        if data.get("team_id"):
            parts.append("Team ID: {}".format(data["team_id"]))
        parts.append("Certificate ID: {}".format(data["certificate_id"]))
        if data.get("issue_date"):
            parts.append("Issued {}".format(_date_text(data["issue_date"])))
        page.setFont(FONTS["inter-medium"][0], spec["size"])
        page.setFillColor(_color(design, spec, "primary"))
        _draw_lines(page, ["   ·   ".join(parts)], FONTS["inter-medium"][0], spec["size"], spec, w, h * (1 - spec["y"]), 0)

    spec = fields["qr"]
    if design.get("qr") and spec["visible"] and data.get("verify_url"):
        from reportlab.graphics import renderPDF
        from reportlab.graphics.barcode.qr import QrCodeWidget
        from reportlab.graphics.shapes import Drawing

        size = spec["size"] * min(w, h)
        widget = QrCodeWidget(data["verify_url"], barLevel="M")
        x0, y0, x1, y1 = widget.getBounds()
        drawing = Drawing(size, size, transform=[size / (x1 - x0), 0, 0, size / (y1 - y0), 0, 0])
        drawing.add(widget)
        left, top = spec["x"] * w - size / 2, h * (1 - spec["y"])
        page.setFillColor(HexColor("#FFFFFF"))
        page.roundRect(left - 6, top - size - 19, size + 12, size + 25, 4, fill=1, stroke=0)
        renderPDF.draw(drawing, page, left, top - size)
        page.setFont(body_face, 8.5)
        page.setFillColor(_color(design, {}, "muted"))
        page.drawCentredString(spec["x"] * w, top - size - 13, "Scan to verify")


# ---------------------------------------------------------------- institutional designs

def _rgba(hex_value, alpha):
    from reportlab.lib.colors import Color, HexColor

    base = HexColor(hex_value)
    return Color(base.red, base.green, base.blue, alpha=alpha)


def _tracked_width(text, face, size, tracking):
    from reportlab.pdfbase.pdfmetrics import stringWidth

    return stringWidth(text, face, size) + tracking * max(0, len(text) - 1)


def _draw_tracked(page, text, face, size, x, baseline, align="center", tracking=0.0):
    """Draw one line with letter spacing; ``x`` is the left edge, centre or right edge."""
    width = _tracked_width(text, face, size, tracking)
    start = x - width / 2 if align == "center" else (x - width if align == "right" else x)
    page.saveState()  # keeps the letter spacing from leaking into later text
    line = page.beginText(start, baseline)
    line.setFont(face, size)
    line.setCharSpace(tracking)
    line.textOut(text)
    line.setCharSpace(0)
    page.drawText(line)
    page.restoreState()
    page._charSpace = 0
    return width


def _fit_tracked(text, face, size, minimum, width, tracking, max_lines):
    """Like fit_text, for letter-spaced text. ``tracking`` is a fraction of the font size."""
    size = float(size)
    while True:
        lines = _lines(text, face, size, width * .94)
        if len(lines) <= max_lines and all(_tracked_width(line, face, size, tracking * size) <= width for line in lines):
            return size, lines
        if size <= minimum:
            return minimum, lines[:max_lines]
        size = max(minimum, size - .5)


def _diamond(page, cx, cy, half_w, half_h):
    path = page.beginPath()
    path.moveTo(cx - half_w, cy)
    path.lineTo(cx, cy + half_h)
    path.lineTo(cx + half_w, cy)
    path.lineTo(cx, cy - half_h)
    path.close()
    page.drawPath(path, fill=1, stroke=0)


def _triangle(page, points):
    path = page.beginPath()
    path.moveTo(*points[0])
    for point in points[1:]:
        path.lineTo(*point)
    path.close()
    page.drawPath(path, fill=1, stroke=0)


def _corner_flourish(page, x, y, dx, dy, arm, color):
    """Classic corner: an L of two gold rules with end scrolls, an inner echo and a lozenge."""
    page.setStrokeColor(color)
    page.setFillColor(color)
    page.setLineWidth(1.2)
    page.line(x, y, x + dx * arm, y)
    page.line(x, y, x, y + dy * arm)
    page.setLineWidth(.8)
    page.circle(x + dx * (arm + 2.6), y, 2.6, fill=0, stroke=1)
    page.circle(x, y + dy * (arm + 2.6), 2.6, fill=0, stroke=1)
    page.setLineWidth(.5)
    page.line(x + dx * 6, y + dy * 6, x + dx * arm * .6, y + dy * 6)
    page.line(x + dx * 6, y + dy * 6, x + dx * 6, y + dy * arm * .6)
    _diamond(page, x + dx * 13, y + dy * 13, 3.2, 5)


def _laurel(page, x, y, length, direction, color, leaf=1.0, alpha=1.0):
    """A laurel sprig: a gently curving stem with pairs of leaves, growing from (x, y).

    ``direction`` is +1 (grows to the right) or -1 (to the left).
    """
    import math

    page.saveState()
    tone = _rgba(color, alpha)
    page.setStrokeColor(tone)
    page.setFillColor(tone)
    page.setLineWidth(.8 * leaf)
    steps = 6
    points = [(x + direction * length * (i / steps), y + length * .16 * math.sin((i / steps) * math.pi * .8)) for i in range(steps + 1)]
    path = page.beginPath()
    path.moveTo(*points[0])
    for point in points[1:]:
        path.lineTo(*point)
    page.drawPath(path, fill=0, stroke=1)
    for index in range(1, steps + 1):
        px, py = points[index]
        heading = math.degrees(math.atan2(py - points[index - 1][1], px - points[index - 1][0]))
        size = length * .11 * leaf * (1.05 - index / (steps * 2.2))
        for side in (1, -1):
            page.saveState()
            page.translate(px, py)
            page.rotate(heading + side * 42 + (180 if direction > 0 else 0))
            page.ellipse(0, -size * .2, size, size * .2, fill=1, stroke=0)
            page.restoreState()
    # a leaf at the tip
    tx, ty = points[-1]
    page.saveState()
    page.translate(tx, ty)
    page.rotate(math.degrees(math.atan2(ty - points[-2][1], tx - points[-2][0])))
    page.ellipse(0, -length * .02 * leaf, length * .1 * leaf, length * .02 * leaf, fill=1, stroke=0)
    page.restoreState()
    page.restoreState()


def _draw_institutional_frame(page, design, w, h):
    # Transparent fills set here must not carry over to the logos and text drawn afterwards.
    page.saveState()
    try:
        _draw_institutional_art(page, design, w, h)
    finally:
        page.restoreState()


def _draw_institutional_art(page, design, w, h):
    import math

    from reportlab.lib.colors import HexColor

    if design.get("background") == "reference":
        return  # an uploaded artwork brings its own frame
    colors = design["colors"]
    primary, accent = HexColor(colors["primary"]), HexColor(colors["accent"])
    navy, gold = colors["primary"], colors["accent"]
    style = design.get("base")
    unit = min(w, h)
    page.setFillColor(HexColor(colors["background"]))
    page.rect(0, 0, w, h, fill=1, stroke=0)
    m = unit * .035

    if style == "institutional-classic":
        # Navy outer rule, gold double inner rule, gold flourishes in each corner.
        page.setStrokeColor(primary)
        page.setLineWidth(2.4)
        page.rect(m, m, w - 2 * m, h - 2 * m, fill=0, stroke=1)
        page.setStrokeColor(accent)
        page.setLineWidth(1.3)
        page.rect(m + 6, m + 6, w - 2 * m - 12, h - 2 * m - 12, fill=0, stroke=1)
        page.setLineWidth(.5)
        page.rect(m + 10, m + 10, w - 2 * m - 20, h - 2 * m - 20, fill=0, stroke=1)
        inset, arm = m + 17, unit * .085
        for cx, cy, dx, dy in ((inset, inset, 1, 1), (w - inset, inset, -1, 1), (inset, h - inset, 1, -1), (w - inset, h - inset, -1, -1)):
            _corner_flourish(page, cx, cy, dx, dy, arm, accent)
        page.setFillColor(accent)
        for cy in (m, h - m):
            _diamond(page, w / 2, cy, 10, 4.5)

    elif style == "institutional-modern":
        # Clean white page, thin navy keyline, overlapping navy/gold triangles in two corners.
        extra = HexColor(colors.get("extra", "#E9EEF6"))
        a, b, c1, c2 = unit * .2, unit * .13, unit * .145, unit * .163
        page.setFillColor(extra)
        _triangle(page, [(0, h), (a, h), (0, h - a)])
        page.setFillColor(primary)
        _triangle(page, [(0, h), (b, h), (0, h - b)])
        page.setFillColor(accent)
        _triangle(page, [(c1, h), (c2, h), (0, h - c2), (0, h - c1)])
        a, b, c1, c2 = unit * .22, unit * .14, unit * .155, unit * .172
        page.setFillColor(extra)
        _triangle(page, [(w, 0), (w - a, 0), (w, a)])
        page.setFillColor(primary)
        _triangle(page, [(w, 0), (w - b, 0), (w, b)])
        page.setFillColor(accent)
        _triangle(page, [(w - c1, 0), (w - c2, 0), (w, c2), (w, c1)])
        page.setStrokeColor(primary)
        page.setLineWidth(.7)
        page.rect(m, m, w - 2 * m, h - 2 * m, fill=0, stroke=1)
        page.setFillColor(accent)
        page.rect(w - m - unit * .16, h - m - 1.5, unit * .16, 3, fill=1, stroke=0)
        page.rect(m, m - 1.5, unit * .16, 3, fill=1, stroke=0)

    elif style == "institutional-heritage":
        # Navy border band with a gold bead chain, gold keylines, corner rosettes, laurel watermark.
        band = unit * .03
        page.setFillColor(primary)
        page.rect(m, m, w - 2 * m, band, fill=1, stroke=0)
        page.rect(m, h - m - band, w - 2 * m, band, fill=1, stroke=0)
        page.rect(m, m, band, h - 2 * m, fill=1, stroke=0)
        page.rect(w - m - band, m, band, h - 2 * m, fill=1, stroke=0)
        page.setStrokeColor(accent)
        page.setLineWidth(.8)
        page.rect(m - 3, m - 3, w - 2 * m + 6, h - 2 * m + 6, fill=0, stroke=1)
        page.setLineWidth(1.2)
        inner = m + band + 4
        page.rect(inner, inner, w - 2 * inner, h - 2 * inner, fill=0, stroke=1)
        page.setLineWidth(.4)
        page.rect(inner + 4, inner + 4, w - 2 * inner - 8, h - 2 * inner - 8, fill=0, stroke=1)
        page.setFillColor(accent)
        mid = m + band / 2
        step = unit * .028
        x = m + band * 2
        while x < w - m - band * 1.5:
            page.circle(x, mid, 1.4, fill=1, stroke=0)
            page.circle(x, h - mid, 1.4, fill=1, stroke=0)
            x += step
        y = m + band * 2
        while y < h - m - band * 1.5:
            page.circle(mid, y, 1.4, fill=1, stroke=0)
            page.circle(w - mid, y, 1.4, fill=1, stroke=0)
            y += step
        for cx, cy in ((mid, mid), (w - mid, mid), (mid, h - mid), (w - mid, h - mid)):
            page.setFillColor(accent)
            for petal in range(8):
                angle = petal * math.pi / 4
                page.circle(cx + math.cos(angle) * band * .45, cy + math.sin(angle) * band * .45, band * .2, fill=1, stroke=0)
            page.setFillColor(primary)
            page.circle(cx, cy, band * .27, fill=1, stroke=0)
            page.setFillColor(accent)
            page.circle(cx, cy, band * .12, fill=1, stroke=0)
    elif style == "institutional-tech":
        # Warm page, chamfered navy frame, circuit traces and a node network in the margins.
        c = unit * .05
        page.setStrokeColor(primary)
        page.setLineWidth(1.4)
        path = page.beginPath()
        path.moveTo(m + c, m)
        for point in ((w - m - c, m), (w - m, m + c), (w - m, h - m - c), (w - m - c, h - m), (m + c, h - m), (m, h - m - c), (m, m + c)):
            path.lineTo(*point)
        path.close()
        page.drawPath(path, fill=0, stroke=1)
        page.setStrokeColor(accent)
        page.setLineWidth(2.6)
        for x0, y0, x1, y1 in ((m + c, m, m, m + c), (w - m - c, m, w - m, m + c), (m, h - m - c, m + c, h - m), (w - m, h - m - c, w - m - c, h - m)):
            page.line(x0, y0, x1, y1)

        def trace(points, tone, alpha):
            page.setStrokeColor(_rgba(tone, alpha))
            page.setLineWidth(1)
            path = page.beginPath()
            path.moveTo(*points[0])
            for point in points[1:]:
                path.lineTo(*point)
            page.drawPath(path, fill=0, stroke=1)
            page.setFillColor(_rgba(tone, min(1, alpha + .2)))
            page.circle(points[-1][0], points[-1][1], 2.4, fill=1, stroke=0)
            page.setFillColor(HexColor(colors["background"]))
            page.circle(points[-1][0], points[-1][1], 1, fill=1, stroke=0)

        g = unit * .03
        for index in range(5):
            y0 = h * .3 + index * g * 1.3
            reach = g * (2.6 + index * .45)
            trace([(m, y0), (m + reach * .45, y0), (m + reach * .7, y0 + g * .8), (m + reach, y0 + g * .8)], navy if index % 2 else gold, .35)
        for index in range(5):
            y0 = h * .44 + index * g * 1.3
            reach = g * (2.6 + index * .45)
            trace([(w - m, y0), (w - m - reach * .45, y0), (w - m - reach * .7, y0 - g * .8), (w - m - reach, y0 - g * .8)], gold if index % 2 else navy, .35)
        # AI-style node network in the bottom-left margin
        nodes = [(m + unit * x, m + unit * y) for x, y in ((.04, .05), (.085, .035), (.12, .065), (.075, .09), (.03, .11), (.11, .115))]
        page.setStrokeColor(_rgba(navy, .2))
        page.setLineWidth(.6)
        for i in range(len(nodes)):
            for j in range(i + 1, len(nodes)):
                if math.dist(nodes[i], nodes[j]) < unit * .06:
                    page.line(nodes[i][0], nodes[i][1], nodes[j][0], nodes[j][1])
        for index, (x, y) in enumerate(nodes):
            page.setFillColor(_rgba(gold if index % 2 else navy, .4))
            page.circle(x, y, 2.4, fill=1, stroke=0)
        # a faint dot grid in the top-right margin, beside (not over) the SLTC logo
        page.setFillColor(_rgba(navy, .14))
        for row in range(4):
            for col in range(4):
                page.circle(w - m - unit * .03 - col * g * .7, h * .55 + row * g * .7, .9, fill=1, stroke=0)


_LOGO_CACHE = {}


def _logo_reader(path):
    """The logo with fully transparent margins trimmed (cropping only: nothing is scaled,
    recoloured or redrawn), so both logos fill their boxes evenly."""
    from PIL import Image
    from reportlab.lib.utils import ImageReader

    stamp = (path, os.path.getmtime(path))
    if stamp not in _LOGO_CACHE:
        with Image.open(path) as source:
            image = source.convert("RGBA")
        box = image.getchannel("A").point(lambda value: 255 if value > 8 else 0).getbbox()
        if box:
            image = image.crop(box)
        _LOGO_CACHE[stamp] = ImageReader(image)
    return _LOGO_CACHE[stamp]


def _draw_logo_image(page, path, center_x, top, size):
    """Draw a logo at its source proportions, centred in a size x size box."""
    if not os.path.exists(path):
        return
    reader = _logo_reader(path)
    image_w, image_h = reader.getSize()
    scale = size / max(image_w, image_h)
    draw_w, draw_h = image_w * scale, image_h * scale
    page.drawImage(reader, center_x - draw_w / 2, top - size + (size - draw_h) / 2, width=draw_w, height=draw_h, mask="auto")


def _draw_institutional_overlay(page, design, data, w, h):
    from reportlab.lib.colors import HexColor
    from reportlab.pdfbase.pdfmetrics import stringWidth

    fields, fonts, colors = design["fields"], design["fonts"], design["colors"]
    style = design.get("base")
    body_face = font(fonts["body"], "body")
    bold_face = bold_body(fonts["body"])
    serif_style = style in ("institutional-classic", "institutional-heritage")
    inst = data.get("institution") or institution()
    gold = HexColor(colors["accent"])
    navy = _color(design, {}, "primary")

    # ---- header: college emblem | college, place and department | SLTC logo
    header_bottom = h
    spec = fields["logo"]
    if design.get("logo") and spec.get("visible", True):
        size = spec["size"] * h
        top = h * (1 - spec["y"])
        spread = spec.get("w", .64) * w
        left_x, right_x = spec["x"] * w - spread / 2, spec["x"] * w + spread / 2
        _draw_logo_image(page, COLLEGE_LOGO, left_x, top, size)
        _draw_logo_image(page, os.path.join(settings.BASE_DIR.parent, "public", "assets", "sltc-primary-logo.png"), right_x, top, size)
        header_bottom = top - size
        if style == "institutional-modern":
            page.setStrokeColor(gold)
            page.setLineWidth(1)
            for x in (left_x + size * .64, right_x - size * .64):
                page.line(x, top - size * .12, x, top - size * .88)

    spec = fields["organization"]
    if spec.get("visible", True):
        width = spec["w"] * w
        baseline = h * (1 - spec["y"])
        college_face = font(fonts["title"], "title") if serif_style else FONTS["inter-bold"][0]
        size, lines = fit_text(inst["college"], college_face, spec["size"], MIN_SIZES["organization"], width, 2)
        page.setFillColor(_color(design, spec, "primary"))
        page.setFont(college_face, size)
        last = _draw_lines(page, lines[:2], college_face, size, spec, w, baseline, size * 1.16) + size * 1.16
        place_size = max(9.5, size * .64)
        page.setFont(body_face, place_size)
        page.setFillColor(_color(design, {}, "muted"))
        last -= place_size * 1.45
        _draw_lines(page, [inst["place"]], body_face, place_size, spec, w, last, 0)
        dept_size = max(10, size * .72)
        page.setFont(bold_face, dept_size)
        page.setFillColor(gold if style in ("institutional-tech", "institutional-modern") else navy)
        dept_lines = _lines(inst["department"], bold_face, dept_size, width * 1.08)[:2]
        last = _draw_lines(page, dept_lines, bold_face, dept_size, spec, w, last - dept_size * 1.6, dept_size * 1.25) + dept_size * 1.25
        header_bottom = min(header_bottom, last - dept_size * .3)

    # ---- divider under the header
    divider_y = header_bottom - h * .024
    cx = fields["title"]["x"] * w
    span = w * (.5 if w > h else .62)
    page.saveState()
    if style == "institutional-classic":
        page.setStrokeColor(gold)
        page.setLineWidth(.8)
        page.line(cx - span / 2, divider_y, cx - 11, divider_y)
        page.line(cx + 11, divider_y, cx + span / 2, divider_y)
        page.setFillColor(gold)
        _diamond(page, cx, divider_y, 6.5, 3.8)
    elif style == "institutional-modern":
        page.setFillColor(navy)
        page.rect(cx - span / 2, divider_y - .6, span * .78, 1.2, fill=1, stroke=0)
        page.setFillColor(gold)
        page.rect(cx - span / 2 + span * .8, divider_y - 1.5, span * .2, 3, fill=1, stroke=0)
    elif style == "institutional-heritage":
        page.setStrokeColor(gold)
        page.setLineWidth(.6)
        page.line(cx - span / 2, divider_y + 1.7, cx + span / 2, divider_y + 1.7)
        page.line(cx - span / 2, divider_y - 1.7, cx + span / 2, divider_y - 1.7)
        page.setFillColor(gold)
        for offset in (-span / 2, 0, span / 2):
            page.circle(cx + offset, divider_y, 2.8, fill=1, stroke=0)
    else:
        page.setStrokeColor(navy)
        page.setLineWidth(.8)
        page.line(cx - span / 2, divider_y, cx + span / 2, divider_y)
        page.setFillColor(gold)
        for offset in (-span / 2, -span / 4, span / 4, span / 2):
            page.circle(cx + offset, divider_y, 2.4, fill=1, stroke=0)
        page.setFillColor(HexColor(colors["background"]))
        for offset in (-span / 2, span / 2):
            page.circle(cx + offset, divider_y, 1, fill=1, stroke=0)
    page.restoreState()

    cursor = divider_y - 6  # lowest point used so far: each block starts at its position or below

    def first_baseline(spec, ascent):
        return min(h * (1 - spec["y"]), cursor - ascent)

    # ---- 1. certificate title
    spec = fields["title"]
    if spec["visible"]:
        face = font(fonts["title"], "title")
        tracking = .14 if face == FONTS["inter-bold"][0] else (.07 if style == "institutional-heritage" else .02)
        title_text = str(data["title"]).upper()
        size, lines = _fit_tracked(title_text, face, spec["size"], max(MIN_SIZES["title"], spec["size"] * .78), spec["w"] * w, tracking, 1)
        if _tracked_width(lines[0], face, size, tracking * size) > spec["w"] * w or len(lines) > 1:
            size, lines = _fit_tracked(title_text, face, spec["size"], MIN_SIZES["title"], spec["w"] * w, tracking, 2)
        baseline = first_baseline(spec, size * .95)
        widest = max(_tracked_width(line, face, size, tracking * size) for line in lines[:2])
        anchor = spec["x"] * w
        title_color = _color(design, spec, "primary")
        if style == "institutional-modern":
            # white title on a navy band, with a gold underline
            pad_x, pad_y = size * .9, size * .55
            rows = len(lines[:2])
            band_top = baseline + size * .72 + pad_y
            band_h = size * (1.14 * (rows - 1) + .72) + pad_y * 2
            band_w = min(widest + pad_x * 2, w * .9)
            page.setFillColor(navy)
            page.roundRect(anchor - band_w / 2, band_top - band_h, band_w, band_h, 3, fill=1, stroke=0)
            page.setFillColor(gold)
            page.rect(anchor - band_w / 2, band_top - band_h - 3, band_w, 3, fill=1, stroke=0)
            title_color = HexColor(colors["background"])
        elif style == "institutional-tech":
            # code-bracket chevrons either side of the title
            page.setStrokeColor(gold)
            page.setLineWidth(2)
            mid = baseline + size * .34
            for direction in (-1, 1):
                x = anchor + direction * (widest / 2 + size * .55)
                page.line(x, mid + size * .32, x + direction * size * .3, mid)
                page.line(x + direction * size * .3, mid, x, mid - size * .32)
        page.setFillColor(title_color)
        for line in lines[:2]:
            _draw_tracked(page, line, face, size, anchor, baseline, spec.get("align", "center"), tracking * size)
            baseline -= size * 1.14
        if style == "institutional-modern":
            baseline -= size * .7
        cursor = baseline + size * 1.14 - size * .3

    # ---- 2. programme / event name
    spec = fields.get("event")
    event_name = str(data.get("event_name") or "").strip()
    if spec and spec["visible"] and event_name:
        face = FONTS["cormorant-bold"][0] if serif_style else FONTS["inter-semibold"][0]
        size, lines = fit_text(event_name, face, spec["size"], MIN_SIZES["event"], spec["w"] * w, 2)
        page.setFont(face, size)
        page.setFillColor(gold if style == "institutional-tech" else _color(design, spec, "primary"))
        baseline = first_baseline(spec, size * 1.15)
        baseline = _draw_lines(page, lines[:2], face, size, spec, w, baseline, size * 1.2)
        cursor = baseline + size * 1.2 - size * .3

    # ---- "presented to"
    spec = fields["presented"]
    if spec["visible"]:
        face = font(fonts["accent"], "accent")
        size = spec["size"] * (1.4 if fonts["accent"] == "greatvibes" else 1)
        page.setFont(face, size)
        page.setFillColor(_color(design, spec, "accent" if fonts["accent"] == "greatvibes" else "muted"))
        baseline = first_baseline(spec, size * 1.45)
        _draw_lines(page, [data["presented"]], face, size, spec, w, baseline, 0)
        cursor = baseline - size * .3

    # ---- 3. participant name: the most prominent line
    spec = fields["name"]
    if spec["visible"]:
        face = font(fonts["name"], "name")
        size, lines = fit_text(str(data["recipient_name"]), face, spec["size"], MIN_SIZES["name"], spec["w"] * w, 1)
        lines = lines[:2]
        page.setFont(face, size)
        page.setFillColor(_color(design, spec, "text"))
        baseline = first_baseline(spec, size * .95)
        first = baseline
        bottom = _draw_lines(page, lines, face, size, spec, w, baseline, size * 1.08) + size * 1.08
        anchor = spec["x"] * w
        name_w = max(stringWidth(line, face, size) for line in lines)
        rule_y = bottom - size * .42
        if style == "institutional-heritage":
            gap = name_w / 2 + size * .4
            if gap + size * 1.3 < w * .42:
                for direction in (1, -1):
                    _laurel(page, anchor + direction * gap, first + size * .1, size * 1.3, direction, colors["accent"], leaf=.75)
            page.setStrokeColor(gold)
            page.setLineWidth(.6)
            page.line(anchor - name_w * .38, rule_y, anchor + name_w * .38, rule_y)
        elif style == "institutional-modern":
            page.setFillColor(gold)
            page.rect(anchor - 30, rule_y - 1.6, 60, 3.2, fill=1, stroke=0)
        elif style == "institutional-tech":
            half = min(name_w * .55, w * .3)
            page.setStrokeColor(navy)
            page.setLineWidth(.8)
            page.line(anchor - half, rule_y, anchor + half, rule_y)
            page.setFillColor(gold)
            page.circle(anchor - half, rule_y, 2.6, fill=1, stroke=0)
            page.circle(anchor + half, rule_y, 2.6, fill=1, stroke=0)
        else:
            rule = min(spec["w"] * w * .5, w * .28)
            page.setStrokeColor(gold)
            page.setLineWidth(.9)
            page.line(anchor - rule / 2, rule_y, anchor + rule / 2, rule_y)
        cursor = rule_y - 2

    # ---- 4-5. description, then achievement and dates
    spec = fields["description"]
    if spec["visible"]:
        size = spec["size"]
        width = spec["w"] * w
        text = data.get("description_plain") if event_name else data.get("description")
        baseline = first_baseline(spec, size * 1.5)
        page.setFillColor(_color(design, spec, "muted"))
        page.setFont(body_face, size)
        baseline = _draw_lines(page, _lines(str(text or ""), body_face, size, width)[:3], body_face, size, spec, w, baseline, size * 1.45)
        for extra in (data.get("achievement"), data.get("dates")):
            if extra:
                page.setFont(bold_face, size - .5)
                page.setFillColor(navy)
                baseline = _draw_lines(page, _lines(extra, bold_face, size - .5, width)[:2], bold_face, size - .5, spec, w, baseline - size * .35, size * 1.4)

    # ---- signatures: only the configured signatories (a blank line when there is no image)
    spec = fields["signatures"]
    rows = [row for row in data.get("signatories") or [] if row][:5]
    if spec["visible"] and rows:
        line_y = h * (1 - spec["y"])
        left = (spec["x"] - spec["w"] / 2) * w
        slot = spec["w"] * w / len(rows)
        half = min(92, slot / 2 - 12)
        name_face = FONTS["inter-semibold"][0]
        for index, row in enumerate(rows):
            center = left + slot * (index + .5)
            reader = _image_reader(row.get("image"))
            if reader is not None:
                image_w = min(150, slot - 24)
                page.drawImage(reader, center - image_w / 2, line_y + 4, width=image_w, height=34,
                               preserveAspectRatio=True, anchor="c", mask="auto")
            page.setStrokeColor(navy if style == "institutional-tech" else gold)
            page.setLineWidth(.9)
            page.line(center - half, line_y, center + half, line_y)
            name_size, name_lines = fit_text(str(row.get("name") or ""), name_face, spec["size"], 9, slot - 12, 1)
            page.setFont(name_face, name_size)
            page.setFillColor(navy)
            page.drawCentredString(center, line_y - name_size - 4, name_lines[0])
            designation_size = max(8.5, spec["size"] - 1.5)
            page.setFont(body_face, designation_size)
            page.setFillColor(_color(design, {}, "muted"))
            for line_index, line in enumerate(_lines(str(row.get("designation") or ""), body_face, designation_size, slot - 10)[:2]):
                page.drawCentredString(center, line_y - name_size - 6 - designation_size * (1.25 * (line_index + 1)), line)

    # ---- certificate ID and issue date
    spec = fields["footer"]
    if spec["visible"]:
        parts = []
        if data.get("team_id"):
            parts.append("Team ID: {}".format(data["team_id"]))
        parts.append("Certificate ID: {}".format(data["certificate_id"]))
        if data.get("issue_date"):
            parts.append("Issue date: {}".format(_date_text(data["issue_date"])))
        face = FONTS["inter-medium"][0]
        size, lines = fit_text("   ·   ".join(parts), face, spec["size"], 8, spec["w"] * w, 1)
        page.setFont(face, size)
        page.setFillColor(_color(design, spec, "primary"))
        _draw_lines(page, lines[:2], face, size, spec, w, h * (1 - spec["y"]), size * 1.3)

    # ---- verification QR: only when a verification address is configured (SITE_URL)
    spec = fields["qr"]
    if design.get("qr") and spec["visible"] and data.get("verify_url"):
        from reportlab.graphics import renderPDF
        from reportlab.graphics.barcode.qr import QrCodeWidget
        from reportlab.graphics.shapes import Drawing

        size = spec["size"] * min(w, h)
        widget = QrCodeWidget(data["verify_url"], barLevel="M")
        x0, y0, x1, y1 = widget.getBounds()
        drawing = Drawing(size, size, transform=[size / (x1 - x0), 0, 0, size / (y1 - y0), 0, 0])
        drawing.add(widget)
        left, top = spec["x"] * w - size / 2, h * (1 - spec["y"])
        box_w = max(size + 12, stringWidth("Scan to verify", body_face, 8.5) + 12)
        page.setFillColor(HexColor("#FFFFFF"))
        page.setStrokeColor(gold)
        page.setLineWidth(.7)
        page.roundRect(spec["x"] * w - box_w / 2, top - size - 19, box_w, size + 25, 4, fill=1, stroke=1)
        renderPDF.draw(drawing, page, left, top - size)
        page.setFont(body_face, 8.5)
        page.setFillColor(_color(design, {}, "muted"))
        page.drawCentredString(spec["x"] * w, top - size - 13, "Scan to verify")


def _reference_bytes(reference):
    from django.core.files.storage import default_storage

    with default_storage.open(reference["file"], "rb") as handle:
        data = handle.read()
    if reference.get("sha256") and hashlib.sha256(data).hexdigest() != reference["sha256"]:
        raise ValueError("The reference design file has changed since it was uploaded.")
    return data


def render_pdf(design, data):
    """Draw one certificate page and return the PDF bytes."""
    from reportlab.pdfgen import canvas

    if isinstance(design, dict) and design.get("format") == "canvas":
        from .certificate_canvas import render_canvas

        return render_canvas(design, data)
    register_fonts()
    w, h = page_dimensions(design)
    reference = design.get("reference") if design.get("background") == "reference" else None
    reference_data = _reference_bytes(reference) if reference else None

    buffer = BytesIO()
    page = canvas.Canvas(buffer, pagesize=(w, h))
    title = "{} — {}".format(data.get("title") or "Certificate", data.get("recipient_name") or "")
    page.setTitle(title)
    page.setAuthor("Student-Led Tech Community (SLTC)")
    if reference and reference["kind"] == "image":
        from reportlab.lib.utils import ImageReader

        page.drawImage(ImageReader(BytesIO(reference_data)), 0, 0, width=w, height=h, mask="auto")
    if design.get("layout") == "institutional" and design.get("base") in INSTITUTIONAL_STYLES:
        _draw_institutional_frame(page, design, w, h)
        _draw_institutional_overlay(page, design, data, w, h)
    else:
        _draw_frame(page, design, w, h)
        _draw_overlay(page, design, data, w, h)
    page.showPage()
    page.save()
    pdf = buffer.getvalue()
    if reference and reference["kind"] == "pdf":
        # The uploaded PDF goes underneath, kept as vector artwork at its own size.
        import pymupdf

        source = pymupdf.open(stream=reference_data, filetype="pdf")
        overlay = pymupdf.open(stream=pdf, filetype="pdf")
        out = pymupdf.open()
        target = out.new_page(width=w, height=h)
        target.show_pdf_page(target.rect, source, 0)
        target.show_pdf_page(target.rect, overlay, 0)
        out.set_metadata({"title": title, "author": "Student-Led Tech Community (SLTC)"})
        pdf = out.tobytes(garbage=3, deflate=True)
        for document in (source, overlay, out):
            document.close()
    return pdf


def pdf_to_png(pdf, width_px=1200):
    import pymupdf

    document = pymupdf.open(stream=pdf, filetype="pdf")
    try:
        page = document.load_page(0)
        scale = width_px / page.rect.width
        return page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), alpha=False).tobytes("png")
    finally:
        document.close()


# ---------------------------------------------------------------- stored certificates

def resolved_design(certificate):
    """The design a certificate prints with: frozen snapshot, else its template, else a built-in."""
    if certificate.template_snapshot:
        return certificate.template_snapshot
    template = certificate.template_ref
    if template is not None:
        return template_design(template)
    return default_design(certificate.template)


def template_design(template):
    return normalize_design(template.design, template.reference if template.reference_id else None)


def freeze_design(certificate):
    """Store the exact design on publication, so later template edits never change it."""
    if certificate.renderer != "v2" or certificate.template_snapshot:
        return []
    certificate.template_snapshot = resolved_design(certificate)
    certificate.template_version = certificate.template_ref.version if certificate.template_ref_id else None
    return ["template_snapshot", "template_version"]


def certificate_pdf(certificate):
    return render_pdf(resolved_design(certificate), certificate_data(certificate))
