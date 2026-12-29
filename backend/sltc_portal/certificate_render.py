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
    "title": ("playfair-semibold", "playfair-bold", "cormorant-bold", "cormorant-semibold"),
    "name": ("cormorant-semibold-italic", "cormorant-medium-italic", "cormorant-bold", "cormorant-semibold", "playfair-semibold"),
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
}
BORDERS = ("double", "single", "thick", "band", "none")
PATTERNS = ("none", "dots", "grid", "rays", "waves")
FIELD_KEYS = ("logo", "organization", "title", "presented", "name", "description", "signatures", "footer", "qr")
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
# The navy band on "modern-navy" sits on the left edge, so its text block moves right.
BASE_FIELD_SHIFT = {"modern-navy": .055}
MIN_SIZES = {"organization": 10, "title": 20, "presented": 13, "name": 22, "description": 11, "signatures": 10, "footer": 9}
MAX_SIZES = {"organization": 18, "title": 44, "presented": 34, "name": 60, "description": 16, "signatures": 14, "footer": 13}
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


def normalize_design(raw, reference=None):
    """Return a complete, safe design from Lead input. Unknown keys are dropped."""
    raw = raw if isinstance(raw, dict) else {}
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

SAMPLE_DATA = {
    "title": "Certificate of Completion",
    "organization": "STUDENT-LED TECH COMMUNITY",
    "college": "",
    "presented": "This certificate is proudly presented to",
    "recipient_name": "Aanya Lakshmi Reddy",
    "description": "has successfully completed the course requirements in Full-Stack Web Development.",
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


def verify_url(certificate_id):
    base = str(getattr(settings, "SITE_URL", "") or "").rstrip("/")
    return "{}/verify-certificate/{}".format(base, certificate_id) if base else ""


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

    data = dict(SAMPLE_DATA, college=CERTIFICATE_COLLEGE_NAME, verify_url=verify_url(SAMPLE_DATA["certificate_id"]))
    for key in ("title", "recipient_name", "description", "achievement", "dates"):
        value = (overrides or {}).get(key)
        if isinstance(value, str) and value.strip():
            data[key] = value.strip()[:400]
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
