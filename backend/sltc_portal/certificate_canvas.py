"""Canvas certificate designs: a page of independent, editable elements.

A canvas design is stored in ``CertificateTemplate.design`` (and frozen into
``Certificate.template_snapshot`` on publication) as::

    {"format": "canvas", "version": 1,
     "page": {"size": "A4", "orientation": "landscape", "width": 841.89, "height": 595.28, "background": "#FFFFFF"},
     "elements": [ {...}, ... ],           # back to front
     "meta": {"design": "premium-institutional", "source": "builtin", "label": "..."}}

Every element has ``id, type, name, x, y, w, h, rotation, opacity, hidden, locked, group``.
Coordinates are PDF points from the top-left corner of the page (y grows downwards), so a design
is resolution-independent and the browser editor and this renderer place things identically.

Types
  text        text (may contain {{placeholders}}), font, size, minSize, color, align, valign,
              tracking (letter spacing as a fraction of the font size), lineHeight, transform
  image       src ("asset:college-logo", "asset:sltc-logo" or "file:certificate-assets/<hex>.png"),
              fit (contain | cover | fill), crop {x, y, w, h} as fractions of the source image
  shape       shape (rect | ellipse | line | polygon | star | laurel), fill, stroke, strokeWidth,
              radius, double, dash, points, starPoints, innerRatio, direction, leaves
  qr          the certificate's verification QR code (always dark on white), label, labelSize,
              labelColor, labelFont, card, cardFill, cardStroke
  signatures  the certificate's signatories laid out in equal columns

The browser editor (src/components/certificates/canvas/) implements the same text layout, using
the advance widths this module publishes (``font_metrics``), so wrapping and auto-shrinking match.
"""
import hashlib
import math
import os
import re
import uuid
from copy import deepcopy
from io import BytesIO

from django.conf import settings

from . import certificate_render as engine

FORMAT = "canvas"
VERSION = 1
PAGE_SIZES = {"A4": (595.2756, 841.8898), "Letter": (612.0, 792.0)}
ELEMENT_TYPES = ("text", "image", "shape", "qr", "signatures")
SHAPES = ("rect", "ellipse", "line", "polygon", "star", "laurel")
ALIGNS = ("left", "center", "right")
VALIGNS = ("top", "middle", "bottom")
FITS = ("contain", "cover", "fill")
TRANSFORMS = ("none", "upper")
MAX_ELEMENTS = 400
MAX_TEXT = 1200
ASCENT = 0.8  # baseline sits this far (in ems) below the top of the glyph box; shared with the editor
QR_MIN = engine.QR_MIN_PT
ID_MIN_SIZE = 7.0
ASSET_PREFIX = "certificate-assets/"
ASSET_NAME = re.compile(r"^certificate-assets/[0-9a-f]{32}\.(png|jpg)$")
BUILTIN_ASSETS = {
    "college-logo": ("College emblem (GITAMW)", engine.COLLEGE_LOGO),
    "sltc-logo": ("SLTC logo", os.path.join(settings.BASE_DIR.parent, "public", "assets", "sltc-primary-logo.png")),
}

# Dynamic fields a Lead can drop into any text element.
PLACEHOLDERS = {
    "recipient_name": "Participant name",
    "title": "Certificate title",
    "event_name": "Program / event name",
    "description": "Description",
    "achievement": "Achievement statement",
    "dates": "Event or course dates",
    "issue_date": "Issue date",
    "certificate_id": "Certificate ID",
    "team_id": "Team ID",
    "college": "College name",
    "place": "College place",
    "department": "Department",
    "organization": "SLTC (community name)",
    "verify_url": "Verification address",
}
PLACEHOLDER = re.compile(r"\{\{\s*([a-z_]+)\s*\}\}")


# ---------------------------------------------------------------- helpers

def page_size(page):
    short, long_ = PAGE_SIZES.get(page.get("size"), PAGE_SIZES["A4"])
    return (long_, short) if page.get("orientation", "landscape") == "landscape" else (short, long_)


def _num(value, fallback, low, high):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return fallback
    if math.isnan(number) or math.isinf(number):
        return fallback
    return round(min(max(number, low), high), 3)


def _hex(value, fallback):
    value = str(value or "").strip()
    if value == "" and fallback == "":
        return ""
    return value.upper() if re.match(r"^#[0-9A-Fa-f]{6}$", value) else fallback


def _text(value, limit=MAX_TEXT):
    return str(value if value is not None else "")[:limit]


def _font_key(value, fallback="inter"):
    return value if value in engine.FONTS else fallback


def element_id():
    return uuid.uuid4().hex[:10]


# ---------------------------------------------------------------- normalising Lead input

BASE_DEFAULTS = {"name": "", "x": 0.0, "y": 0.0, "w": 100.0, "h": 40.0, "rotation": 0.0, "opacity": 1.0,
                 "hidden": False, "locked": False, "group": ""}
TYPE_DEFAULTS = {
    "text": {"text": "Text", "font": "inter", "size": 16.0, "minSize": 8.0, "color": engine.NAVY, "align": "center",
             "valign": "middle", "tracking": 0.0, "lineHeight": 1.2, "transform": "none", "role": ""},
    "image": {"src": "asset:sltc-logo", "fit": "contain", "crop": None},
    "shape": {"shape": "rect", "fill": "", "stroke": engine.GOLD, "strokeWidth": 1.0, "radius": 0.0, "double": False,
              "dash": False, "points": None, "starPoints": 5, "innerRatio": 0.45, "direction": "left", "leaves": 9},
    "qr": {"label": "Scan to verify", "labelSize": 8.0, "labelColor": "#5C6A80", "labelFont": "inter", "dark": "#000000",
           "card": True, "cardFill": "#FFFFFF", "cardStroke": engine.GOLD},
    "signatures": {"font": "cormorant-semibold-italic", "nameSize": 13.0, "designationFont": "inter", "designationSize": 9.0,
                   "color": engine.NAVY, "mutedColor": "#5C6A80", "lineColor": engine.GOLD, "showLine": True, "showImages": True},
}


def normalize_element(raw, page_w, page_h):
    if not isinstance(raw, dict) or raw.get("type") not in ELEMENT_TYPES:
        return None
    kind = raw["type"]
    element = {"id": re.sub(r"[^A-Za-z0-9_-]", "", str(raw.get("id") or ""))[:40] or element_id(), "type": kind}
    element["name"] = _text(raw.get("name"), 80)
    element["x"] = _num(raw.get("x"), 0.0, -page_w, page_w * 2)
    element["y"] = _num(raw.get("y"), 0.0, -page_h, page_h * 2)
    element["w"] = _num(raw.get("w"), 100.0, 1.0, page_w * 3)
    element["h"] = _num(raw.get("h"), 40.0, 0.5, page_h * 3)
    element["rotation"] = _num(raw.get("rotation"), 0.0, -360.0, 360.0)
    element["opacity"] = _num(raw.get("opacity"), 1.0, 0.0, 1.0)
    element["hidden"] = bool(raw.get("hidden", False))
    element["locked"] = bool(raw.get("locked", False))
    element["group"] = re.sub(r"[^A-Za-z0-9_-]", "", str(raw.get("group") or ""))[:40]
    defaults = TYPE_DEFAULTS[kind]
    if kind == "text":
        element["text"] = _text(raw.get("text", defaults["text"]))
        element["font"] = _font_key(raw.get("font"), defaults["font"])
        element["size"] = _num(raw.get("size"), defaults["size"], 4.0, 160.0)
        element["minSize"] = _num(raw.get("minSize"), min(defaults["minSize"], element["size"]), 4.0, element["size"])
        element["color"] = _hex(raw.get("color"), defaults["color"])
        element["align"] = raw.get("align") if raw.get("align") in ALIGNS else defaults["align"]
        element["valign"] = raw.get("valign") if raw.get("valign") in VALIGNS else defaults["valign"]
        element["tracking"] = _num(raw.get("tracking"), 0.0, -0.1, 1.0)
        element["lineHeight"] = _num(raw.get("lineHeight"), defaults["lineHeight"], 0.8, 3.0)
        element["transform"] = raw.get("transform") if raw.get("transform") in TRANSFORMS else "none"
        element["role"] = re.sub(r"[^a-z_]", "", str(raw.get("role") or ""))[:30]
    elif kind == "image":
        src = str(raw.get("src") or defaults["src"])
        if src.startswith("asset:") and src[6:] in BUILTIN_ASSETS:
            element["src"] = src
        elif src.startswith("file:") and ASSET_NAME.match(src[5:]):
            element["src"] = src
        else:
            element["src"] = defaults["src"]
        element["fit"] = raw.get("fit") if raw.get("fit") in FITS else "contain"
        crop = raw.get("crop") if isinstance(raw.get("crop"), dict) else None
        if crop:
            x = _num(crop.get("x"), 0, 0, 0.95)
            y = _num(crop.get("y"), 0, 0, 0.95)
            element["crop"] = {"x": x, "y": y, "w": _num(crop.get("w"), 1 - x, 0.05, 1 - x), "h": _num(crop.get("h"), 1 - y, 0.05, 1 - y)}
        else:
            element["crop"] = None
        natural = raw.get("natural")
        if isinstance(natural, (list, tuple)) and len(natural) == 2:
            element["natural"] = [_num(natural[0], 1, 1, 20000), _num(natural[1], 1, 1, 20000)]
    elif kind == "shape":
        element["shape"] = raw.get("shape") if raw.get("shape") in SHAPES else "rect"
        element["fill"] = _hex(raw.get("fill"), "")
        element["stroke"] = _hex(raw.get("stroke"), "") if "stroke" in raw else defaults["stroke"]
        element["strokeWidth"] = _num(raw.get("strokeWidth"), defaults["strokeWidth"], 0.0, 60.0)
        element["radius"] = _num(raw.get("radius"), 0.0, 0.0, 400.0)
        element["double"] = bool(raw.get("double", False))
        element["dash"] = bool(raw.get("dash", False))
        points = raw.get("points")
        if element["shape"] == "polygon":
            clean = []
            for point in points if isinstance(points, list) else []:
                if isinstance(point, (list, tuple)) and len(point) == 2:
                    clean.append([_num(point[0], 0, 0, 1), _num(point[1], 0, 0, 1)])
            element["points"] = clean[:64] if len(clean) >= 3 else [[0.5, 0], [1, 1], [0, 1]]
        else:
            element["points"] = None
        element["starPoints"] = int(_num(raw.get("starPoints"), 5, 3, 24))
        element["innerRatio"] = _num(raw.get("innerRatio"), 0.45, 0.1, 0.95)
        element["direction"] = "right" if raw.get("direction") == "right" else "left"
        element["leaves"] = int(_num(raw.get("leaves"), 9, 3, 20))
    elif kind == "qr":
        element["label"] = _text(raw.get("label", defaults["label"]), 60)
        element["labelSize"] = _num(raw.get("labelSize"), defaults["labelSize"], 5.0, 16.0)
        element["labelColor"] = _hex(raw.get("labelColor"), defaults["labelColor"])
        element["labelFont"] = _font_key(raw.get("labelFont"), "inter")
        dark = _hex(raw.get("dark"), "#000000")
        element["dark"] = dark if engine._is_dark(dark) else "#000000"
        element["card"] = bool(raw.get("card", True))
        element["cardFill"] = _hex(raw.get("cardFill"), "#FFFFFF")
        element["cardStroke"] = _hex(raw.get("cardStroke"), "") if "cardStroke" in raw else defaults["cardStroke"]
        element["rotation"] = 0.0  # a QR code always prints upright
    elif kind == "signatures":
        element["font"] = _font_key(raw.get("font"), defaults["font"])
        element["nameSize"] = _num(raw.get("nameSize"), defaults["nameSize"], 6.0, 30.0)
        element["designationFont"] = _font_key(raw.get("designationFont"), "inter")
        element["designationSize"] = _num(raw.get("designationSize"), defaults["designationSize"], 5.0, 20.0)
        element["color"] = _hex(raw.get("color"), defaults["color"])
        element["mutedColor"] = _hex(raw.get("mutedColor"), defaults["mutedColor"])
        element["lineColor"] = _hex(raw.get("lineColor"), defaults["lineColor"])
        element["showLine"] = bool(raw.get("showLine", True))
        element["showImages"] = bool(raw.get("showImages", True))
    return element


def normalize_canvas(raw):
    """A complete, safe canvas design from Lead input (unknown keys and element types are dropped)."""
    raw = raw if isinstance(raw, dict) else {}
    page_raw = raw.get("page") if isinstance(raw.get("page"), dict) else {}
    page = {
        "size": page_raw.get("size") if page_raw.get("size") in PAGE_SIZES else "A4",
        "orientation": "portrait" if page_raw.get("orientation") == "portrait" else "landscape",
        "background": _hex(page_raw.get("background"), "#FFFFFF"),
    }
    page["width"], page["height"] = (round(value, 2) for value in page_size(page))
    elements, seen = [], set()
    for item in (raw.get("elements") if isinstance(raw.get("elements"), list) else [])[:MAX_ELEMENTS]:
        element = normalize_element(item, page["width"], page["height"])
        if element is None:
            continue
        while element["id"] in seen:
            element["id"] = element_id()
        seen.add(element["id"])
        elements.append(element)
    meta_raw = raw.get("meta") if isinstance(raw.get("meta"), dict) else {}
    meta = {key: _text(meta_raw.get(key), 200) for key in ("design", "source", "label", "variation") if meta_raw.get(key)}
    if isinstance(meta_raw.get("extraction"), dict):
        meta["extraction"] = {
            key: (int(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else _text(value, 300))
            for key, value in list(meta_raw["extraction"].items())[:12]
            if isinstance(value, (int, float, str)) and not isinstance(value, bool)
        }
        notes = meta_raw["extraction"].get("notes")
        if isinstance(notes, list):
            meta["extraction"]["notes"] = [_text(note, 300) for note in notes[:8]]
    return {"format": FORMAT, "version": VERSION, "page": page, "elements": elements, "meta": meta}


def is_canvas(design):
    return isinstance(design, dict) and design.get("format") == FORMAT


def fingerprint(design):
    """A stable hash of what a design prints (element ids and names ignored), to spot duplicates."""
    import json

    doc = normalize_canvas(design)
    printed = [{key: value for key, value in element.items() if key not in ("id", "name", "locked", "group")} for element in doc["elements"]]
    payload = json.dumps({"page": doc["page"], "elements": printed}, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


# ---------------------------------------------------------------- publication rules

def _inside(element, page, margin=0.0):
    x, y, w, h = element["x"], element["y"], element["w"], element["h"]
    if element.get("rotation"):
        # the rotated box's bounding box
        angle = math.radians(element["rotation"])
        cos, sin = abs(math.cos(angle)), abs(math.sin(angle))
        bw, bh = w * cos + h * sin, w * sin + h * cos
        x, y, w, h = x + (w - bw) / 2, y + (h - bh) / 2, bw, bh
    return x >= -margin and y >= -margin and x + w <= page["width"] + margin and y + h <= page["height"] + margin


def qr_square(element):
    """Side of the QR square inside a QR element (its label sits underneath)."""
    label_space = element["labelSize"] * 1.9 if element.get("label") else 0.0
    return max(0.0, min(element["w"], element["h"] - label_space))


def publish_problems(design):
    """Reasons a canvas design cannot be published yet (empty list = ready)."""
    doc = normalize_canvas(design)
    page, problems = doc["page"], []
    visible = [element for element in doc["elements"] if not element["hidden"]]
    qrs = [element for element in visible if element["type"] == "qr"]
    if not qrs:
        problems.append("Add the verification QR code (it is required on every certificate).")
    for element in qrs:
        if qr_square(element) < QR_MIN:
            problems.append("Make the QR code at least {:.0f} pt (about 2 cm) wide so it scans reliably.".format(QR_MIN))
        if element["opacity"] < 1:
            problems.append("The QR code must be fully opaque.")
        if not _inside(element, page):
            problems.append("Move the QR code fully onto the page.")
    if [element for element in doc["elements"] if element["type"] == "qr" and element["hidden"]] and not qrs:
        problems.append("The QR code layer is hidden. Show it again.")
    ids = [element for element in visible if element["type"] == "text" and "certificate_id" in placeholders_in(element["text"])]
    if not ids:
        problems.append("Add the certificate ID (a text element containing {{certificate_id}}).")
    for element in ids:
        if element["minSize"] < ID_MIN_SIZE or element["size"] < ID_MIN_SIZE:
            problems.append("Use at least {:.0f} pt for the certificate ID.".format(ID_MIN_SIZE))
        if element["opacity"] < 0.6:
            problems.append("The certificate ID is too faint.")
        if not _inside(element, page):
            problems.append("Move the certificate ID fully onto the page.")
    names = [element for element in visible if element["type"] == "text" and "recipient_name" in placeholders_in(element["text"])]
    if not names:
        problems.append("Add the participant name (a text element containing {{recipient_name}}).")
    return list(dict.fromkeys(problems))


def placeholders_in(text):
    return {match.group(1) for match in PLACEHOLDER.finditer(str(text or ""))}


# ---------------------------------------------------------------- data

def field_values(data):
    inst = data.get("institution") or engine.institution()
    description = data.get("description_plain") if data.get("event_name") else data.get("description")
    values = {
        "recipient_name": data.get("recipient_name") or "",
        "title": data.get("title") or "",
        "event_name": data.get("event_name") or "",
        "description": description or "",
        "achievement": data.get("achievement") or "",
        "dates": data.get("dates") or "",
        "issue_date": engine._date_text(data.get("issue_date")),
        "certificate_id": data.get("certificate_id") or "",
        "team_id": str(data.get("team_id") or ""),
        "college": inst.get("college", ""),
        "place": inst.get("place", ""),
        "department": inst.get("department", ""),
        "organization": "Student-Led Tech Community (SLTC)",
        "verify_url": data.get("verify_url") or "",
    }
    return values


def resolve_text(text, values):
    """Fill in {{fields}}. A line left blank only because its fields are empty is dropped."""
    lines = []
    for line in str(text or "").split("\n"):
        resolved = PLACEHOLDER.sub(lambda match: str(values.get(match.group(1), match.group(0))), line)
        if resolved.strip() or not PLACEHOLDER.search(line):
            lines.append(resolved)
    return "\n".join(lines)


# ---------------------------------------------------------------- text layout (mirrored in the editor)

def text_width(text, face, size, tracking):
    from reportlab.pdfbase.pdfmetrics import stringWidth

    if not text:
        return 0.0
    return stringWidth(text, face, size) + tracking * size * (len(text) - 1)


def wrap(text, face, size, width, tracking):
    lines = []
    for paragraph in str(text).split("\n"):
        words = [word for word in paragraph.split(" ") if word != ""]
        if not words:
            lines.append("")
            continue
        current = ""
        for word in words:
            candidate = word if not current else current + " " + word
            if not current or text_width(candidate, face, size, tracking) <= width + 0.01:
                current = candidate
            else:
                lines.append(current)
                current = word
        lines.append(current)
    return lines


def layout_text(element, text):
    """(font size, lines): the largest size from size down to minSize (0.5 pt steps) that fits the box."""
    engine.register_fonts()
    face = engine.FONTS[element["font"]][0]
    if element.get("transform") == "upper":
        text = text.upper()
    size, minimum = element["size"], element["minSize"]
    tracking, line_height = element["tracking"], element["lineHeight"]
    while True:
        lines = wrap(text, face, size, element["w"], tracking)
        widest = max([text_width(line, face, size, tracking) for line in lines] or [0])
        if (len(lines) * size * line_height <= element["h"] + 0.01 and widest <= element["w"] + 0.01) or size <= minimum:
            return size, lines
        size = max(minimum, size - 0.5)


def font_metrics():
    """Advance widths (per 1000 em) for the characters certificates use, for the browser editor."""
    from reportlab.pdfbase.pdfmetrics import stringWidth

    engine.register_fonts()
    characters = [chr(code) for code in list(range(32, 127)) + list(range(160, 384))] + list("–—‘’‚“”„•·…€₹©®™×÷→←↑↓✓")
    metrics = {}
    for key, (face, _filename, label) in engine.FONTS.items():
        widths = {character: round(stringWidth(character, face, 1000), 3) for character in characters}
        metrics[key] = {"label": label, "family": "SLTC {}".format(key), "file": key, "widths": widths,
                        "missing": round(stringWidth("\ue000", face, 1000), 3)}
    return metrics


# ---------------------------------------------------------------- assets

_TRIMMED = {}


def asset_path(src):
    if src.startswith("asset:") and src[6:] in BUILTIN_ASSETS:
        return BUILTIN_ASSETS[src[6:]][1]
    return None


def asset_bytes(src):
    """PNG/JPEG bytes for an image element's source. Built-in logos come trimmed of empty margins."""
    from django.core.files.storage import default_storage

    if src.startswith("asset:"):
        path = asset_path(src)
        if not path or not os.path.exists(path):
            return None
        stamp = (path, os.path.getmtime(path))
        if stamp not in _TRIMMED:
            from PIL import Image

            with Image.open(path) as source:
                image = source.convert("RGBA")
            box = image.getchannel("A").point(lambda value: 255 if value > 8 else 0).getbbox()
            if box:
                image = image.crop(box)  # cropping only: nothing is resized, recoloured or redrawn
            out = BytesIO()
            image.save(out, format="PNG")
            _TRIMMED[stamp] = out.getvalue()
        return _TRIMMED[stamp]
    if src.startswith("file:") and ASSET_NAME.match(src[5:]):
        try:
            with default_storage.open(src[5:], "rb") as handle:
                return handle.read()
        except (FileNotFoundError, OSError):
            return None
    return None


def asset_size(src):
    from PIL import Image

    data = asset_bytes(src)
    if not data:
        return None
    with Image.open(BytesIO(data)) as image:
        return image.size


def save_asset(raw, extension):
    """Store an uploaded or generated image privately and return its element source string."""
    from django.core.files.base import ContentFile
    from django.core.files.storage import default_storage

    # Named by content: the same image is stored once, and regenerating a design from the same
    # reference gives the same sources (so identical drafts are recognised instead of duplicated).
    extension = "png" if extension.lower().lstrip(".") == "png" else "jpg"
    wanted = "{}{}.{}".format(ASSET_PREFIX, hashlib.sha256(raw).hexdigest()[:32], extension)
    name = wanted if default_storage.exists(wanted) else default_storage.save(wanted, ContentFile(raw))
    return "file:" + name.replace("\\", "/")


# ---------------------------------------------------------------- QR modules (for the editor preview)

def qr_modules(url):
    """The QR module matrix ReportLab draws for ``url`` (so the editor shows the real code)."""
    from reportlab.graphics.barcode.qr import QrCodeWidget

    widget = QrCodeWidget(url or "https://example.invalid", barLevel="M", barBorder=4)
    widget.qr.make()
    return {"border": widget.barBorder, "modules": [[1 if cell else 0 for cell in row] for row in widget.qr.modules]}


# ---------------------------------------------------------------- rendering

def render_canvas(design, data):
    """Draw a canvas design for one certificate and return the PDF bytes."""
    from reportlab.lib.colors import HexColor
    from reportlab.pdfgen import canvas

    engine.register_fonts()
    doc = normalize_canvas(design)
    page_w, page_h = doc["page"]["width"], doc["page"]["height"]
    values = field_values(data)
    buffer = BytesIO()
    page = canvas.Canvas(buffer, pagesize=(page_w, page_h))
    page.setTitle("{} — {}".format(values["title"] or "Certificate", values["recipient_name"]))
    page.setAuthor("Student-Led Tech Community (SLTC)")
    page.setFillColor(HexColor(doc["page"]["background"]))
    page.rect(0, 0, page_w, page_h, fill=1, stroke=0)
    for element in doc["elements"]:
        if element["hidden"]:
            continue
        page.saveState()
        cx, cy = element["x"] + element["w"] / 2, element["y"] + element["h"] / 2
        page.translate(cx, page_h - cy)
        if element["rotation"]:
            page.rotate(-element["rotation"])
        page.setFillAlpha(element["opacity"])
        page.setStrokeAlpha(element["opacity"])
        try:
            DRAW[element["type"]](page, element, values, data)
        finally:
            page.restoreState()
    page.showPage()
    page.save()
    return buffer.getvalue()


def _c(hex_value, element, alpha=None):
    """A ReportLab colour carrying the element's opacity (setting a colour resets the alpha)."""
    from reportlab.lib.colors import Color, HexColor

    base = HexColor(hex_value)
    return Color(base.red, base.green, base.blue, alpha=element["opacity"] if alpha is None else alpha)


# Each drawer works in element-local coordinates: origin at the element's centre, y up.
def _local(element, lx, ly):
    """Element-local top-left-based (lx, ly, y down) to drawing coordinates."""
    return -element["w"] / 2 + lx, element["h"] / 2 - ly


def _draw_text(page, element, values, data):

    text = resolve_text(element["text"], values)
    if not text.strip():
        return
    size, lines = layout_text(element, text)
    face = engine.FONTS[element["font"]][0]
    tracking = element["tracking"] * size
    line_box = size * element["lineHeight"]
    block = line_box * len(lines)
    offset = {"top": 0.0, "middle": (element["h"] - block) / 2, "bottom": element["h"] - block}[element["valign"]]
    page.setFillColor(_c(element["color"], element))
    for index, line in enumerate(lines):
        if not line:
            continue
        line_w = text_width(line, face, size, element["tracking"])
        lx = {"left": 0.0, "center": (element["w"] - line_w) / 2, "right": element["w"] - line_w}[element["align"]]
        baseline = offset + index * line_box + (line_box - size) / 2 + size * ASCENT
        x, y = _local(element, lx, baseline)
        text_object = page.beginText(x, y)
        text_object.setFont(face, size)
        text_object.setCharSpace(tracking)
        text_object.textOut(line)
        page.drawText(text_object)


def _image_fit(element, image_w, image_h):
    """(draw x, y, w, h) of the image in element-local top-left coordinates, plus whether to clip."""
    box_w, box_h = element["w"], element["h"]
    if element["fit"] == "fill":
        return 0.0, 0.0, box_w, box_h, False
    scale = (max if element["fit"] == "cover" else min)(box_w / image_w, box_h / image_h)
    draw_w, draw_h = image_w * scale, image_h * scale
    return (box_w - draw_w) / 2, (box_h - draw_h) / 2, draw_w, draw_h, element["fit"] == "cover"


def _draw_image(page, element, values, data):
    from PIL import Image
    from reportlab.lib.utils import ImageReader

    raw = asset_bytes(element["src"])
    if not raw:
        return
    image = Image.open(BytesIO(raw))
    crop = element.get("crop")
    if crop:
        width, height = image.size
        image = image.crop((round(crop["x"] * width), round(crop["y"] * height),
                            round((crop["x"] + crop["w"]) * width), round((crop["y"] + crop["h"]) * height)))
    if image.mode not in ("RGB", "RGBA"):
        image = image.convert("RGBA")
    lx, ly, draw_w, draw_h, clip = _image_fit(element, *image.size)
    if clip:
        path = page.beginPath()
        path.rect(-element["w"] / 2, -element["h"] / 2, element["w"], element["h"])
        page.clipPath(path, stroke=0, fill=0)
    x, y = _local(element, lx, ly + draw_h)
    page.drawImage(ImageReader(image), x, y, width=draw_w, height=draw_h, mask="auto")


def _star_points(element):
    count, inner = element["starPoints"], element["innerRatio"]
    rx, ry = element["w"] / 2, element["h"] / 2
    points = []
    for index in range(count * 2):
        angle = -math.pi / 2 + index * math.pi / count
        radius = 1 if index % 2 == 0 else inner
        points.append((rx + math.cos(angle) * rx * radius, ry + math.sin(angle) * ry * radius))
    return points


def laurel_geometry(element):
    """Stem points and leaves (cx, cy, length, width, angle in degrees) for a laurel sprig.

    Element-local top-left coordinates. The sprig is half of a wreath: a "C" curve for the left
    half, mirrored for the right. Shared with the editor (laurel.js).
    """
    w, h = element["w"], element["h"]
    cx, cy, rx, ry = w * 0.97, h * 0.5, w * 0.9, h * 0.47
    start, end = math.radians(80), math.radians(280)
    steps = 24
    stem = []
    for index in range(steps + 1):
        angle = start + (end - start) * index / steps
        stem.append((cx + rx * math.cos(angle), cy + ry * math.sin(angle)))
    leaves = []
    count = element["leaves"]
    length = min(w, h) * 0.2
    for index in range(count):
        t = (index + 0.6) / (count + 0.2)
        angle = start + (end - start) * t
        px, py = cx + rx * math.cos(angle), cy + ry * math.sin(angle)
        # the tangent points towards the top of the sprig
        tangent = math.degrees(math.atan2(ry * math.cos(angle), -rx * math.sin(angle))) + 180
        scale = 1.05 - 0.45 * abs(t - 0.45)
        for side in (-1, 1):
            leaf_angle = tangent + side * 38
            offset = length * 0.42 * scale
            lcx = px + math.cos(math.radians(leaf_angle)) * offset
            lcy = py + math.sin(math.radians(leaf_angle)) * offset
            leaves.append((lcx, lcy, length * scale, length * 0.34 * scale, leaf_angle))
    if element["direction"] == "right":
        stem = [(w - x, y) for x, y in stem]
        leaves = [(w - x, y, length_, width_, 180 - angle) for x, y, length_, width_, angle in leaves]
    return stem, leaves


def _draw_shape(page, element, values, data):

    fill, stroke, width = element["fill"], element["stroke"], element["strokeWidth"]
    if fill:
        page.setFillColor(_c(fill, element))
    if stroke and width > 0:
        page.setStrokeColor(_c(stroke, element))
        page.setLineWidth(width)
        if element["dash"]:
            page.setDash(max(width * 3, 2), max(width * 2, 2))
    do_fill, do_stroke = 1 if fill else 0, 1 if stroke and width > 0 else 0
    w, h = element["w"], element["h"]
    shape = element["shape"]

    def outline(inset):
        if shape == "rect":
            radius = max(0.0, element["radius"] - inset)
            if radius > 0:
                page.roundRect(-w / 2 + inset, -h / 2 + inset, w - 2 * inset, h - 2 * inset, radius, fill=do_fill if inset == 0 else 0, stroke=do_stroke)
            else:
                page.rect(-w / 2 + inset, -h / 2 + inset, w - 2 * inset, h - 2 * inset, fill=do_fill if inset == 0 else 0, stroke=do_stroke)
        elif shape == "ellipse":
            page.ellipse(-w / 2 + inset, -h / 2 + inset, w / 2 - inset, h / 2 - inset, fill=do_fill if inset == 0 else 0, stroke=do_stroke)

    if shape in ("rect", "ellipse"):
        outline(0)
        if element["double"] and do_stroke:
            outline(width * 3)
    elif shape == "line":
        if do_stroke:
            x0, y0 = _local(element, 0, h / 2)
            x1, y1 = _local(element, w, h / 2)
            page.line(x0, y0, x1, y1)
    elif shape in ("polygon", "star"):
        points = [(px * w, py * h) for px, py in element["points"]] if shape == "polygon" else _star_points(element)
        path = page.beginPath()
        for index, (px, py) in enumerate(points):
            x, y = _local(element, px, py)
            (path.moveTo if index == 0 else path.lineTo)(x, y)
        path.close()
        page.drawPath(path, fill=do_fill, stroke=do_stroke)
    elif shape == "laurel":
        stem, leaves = laurel_geometry(element)
        if do_stroke:
            path = page.beginPath()
            for index, (px, py) in enumerate(stem):
                x, y = _local(element, px, py)
                (path.moveTo if index == 0 else path.lineTo)(x, y)
            page.drawPath(path, fill=0, stroke=1)
        if fill:
            for lcx, lcy, length, leaf_w, angle in leaves:
                x, y = _local(element, lcx, lcy)
                page.saveState()
                page.translate(x, y)
                page.rotate(-angle)
                page.ellipse(-length / 2, -leaf_w / 2, length / 2, leaf_w / 2, fill=1, stroke=0)
                page.restoreState()


def _draw_qr(page, element, values, data):

    url = values.get("verify_url")
    side = qr_square(element)
    w, h = element["w"], element["h"]
    if element["card"]:
        pad = 5.0
        page.setFillColor(_c(element["cardFill"] or "#FFFFFF", element, 1))
        if element["cardStroke"]:
            page.setStrokeColor(_c(element["cardStroke"], element, 1))
            page.setLineWidth(0.7)
        page.roundRect(-w / 2 - pad, -h / 2 - pad, w + 2 * pad, h + 2 * pad, 4, fill=1, stroke=1 if element["cardStroke"] else 0)
    left, top = (w - side) / 2, 0.0
    x, y = _local(element, left, top + side)
    # The QR is always drawn, at full opacity, dark on white (draw_qr enforces both).
    page.setFillAlpha(1)
    engine.draw_qr(page, url, x, y, side, element["dark"])
    if element["label"]:
        page.setFillColor(_c(element["labelColor"], element, 1))
        face = engine.FONTS[element["labelFont"]][0]
        label_w = text_width(element["label"], face, element["labelSize"], 0)
        lx, ly = _local(element, (w - label_w) / 2, side + element["labelSize"] * 1.35)
        page.setFont(face, element["labelSize"])
        page.drawString(lx, ly, element["label"])


def signature_layout(element, count):
    """Column boxes (x, width) for ``count`` signatories, shared with the editor."""
    count = max(1, min(count, 6))
    slot = element["w"] / count
    return [(slot * index, slot) for index in range(count)]


def _draw_signatures(page, element, values, data):

    rows = [row for row in (data.get("signatories") or []) if row][:6]
    if not rows:
        return
    name_face = engine.FONTS[element["font"]][0]
    role_face = engine.FONTS[element["designationFont"]][0]
    h = element["h"]
    line_y = h * 0.52
    for (left, slot), row in zip(signature_layout(element, len(rows)), rows):
        centre = left + slot / 2
        half = min(slot / 2 - 10, 92)
        if element["showImages"] and row.get("image"):
            reader = engine._image_reader(row["image"])
            if reader is not None:
                image_w, image_h = reader.getSize()
                box_w, box_h = half * 2 * 0.9, line_y - 4
                scale = min(box_w / image_w, box_h / image_h)
                draw_w, draw_h = image_w * scale, image_h * scale
                x, y = _local(element, centre - draw_w / 2, line_y - 3)
                page.drawImage(reader, x, y, width=draw_w, height=draw_h, mask="auto")
        if element["showLine"]:
            page.setStrokeColor(_c(element["lineColor"], element))
            page.setLineWidth(0.9)
            x0, y0 = _local(element, centre - half, line_y)
            x1, _ = _local(element, centre + half, line_y)
            page.line(x0, y0, x1, y0)
        name = str(row.get("name") or "")
        size = element["nameSize"]
        while text_width(name, name_face, size, 0) > slot - 8 and size > 6:
            size -= 0.25
        page.setFillColor(_c(element["color"], element))
        x, y = _local(element, centre - text_width(name, name_face, size, 0) / 2, line_y + size * 1.15)
        page.setFont(name_face, size)
        page.drawString(x, y, name)
        role_size = element["designationSize"]
        page.setFillColor(_c(element["mutedColor"], element))
        page.setFont(role_face, role_size)
        role_y = line_y + size * 1.15 + role_size * 1.35
        for line in wrap(str(row.get("designation") or ""), role_face, role_size, slot - 8, 0)[:2]:
            x, y = _local(element, centre - text_width(line, role_face, role_size, 0) / 2, role_y)
            page.drawString(x, y, line)
            role_y += role_size * 1.2


DRAW = {"text": _draw_text, "image": _draw_image, "shape": _draw_shape, "qr": _draw_qr, "signatures": _draw_signatures}


def render_preview_png(design, data, width=1100):
    return engine.pdf_to_png(render_canvas(design, data), width)


def copy_design(design):
    return deepcopy(design)
