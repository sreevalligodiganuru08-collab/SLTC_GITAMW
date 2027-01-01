"""Turn an uploaded reference certificate into editable canvas designs.

What is really extracted (and reported as such in each design's ``meta.extraction``):

* PDF references: every text line (position, size, colour, font style) through PyMuPDF, and every
  embedded raster image (logos, signatures, photos) as its own image element.
* PNG/JPEG references: text lines by OCR (Tesseract), each with its position, estimated size and
  colour; the recognised text is removed from the artwork (OpenCV inpainting).

Whatever cannot be separated reliably (vector borders and ornaments in a PDF, everything that is
not text in an image) stays in one "Reference artwork" image layer that is locked by default and
can be replaced or deleted. Nothing is claimed as extracted when it was not.

From one analysis three variations are built:
  original  the reference's own composition: its artwork, its text positions, dynamic fields
  modern    the editorial layout recoloured with the reference palette and its header text
  premium   the institutional layout recoloured with the reference palette and its header text
"""
import io
import os
import re

from django.conf import settings

from . import certificate_canvas as canvas
from . import certificate_canvas_designs as designs

SERIF_HINTS = ("times", "garamond", "playfair", "georgia", "cormorant", "serif", "book", "roman", "baskerville", "didot", "bodoni", "cambria", "minion")
SIGNATURE_WORDS = ("principal", "hod", "head of", "coordinator", "director", "dean", "convener", "convenor", "chairman",
                   "secretary", "signature", "president", "faculty", "mentor", "organizer", "organiser", "lead", "incharge", "in-charge")
EVENT_WORDS = ("hackathon", "bootcamp", "boot camp", "course", "workshop", "program", "programme", "event", "seminar",
               "conference", "competition", "contest", "webinar", "training", "symposium", "internship", "fest")
PRESENTED_WORDS = ("presented to", "awarded to", "certify that", "certifies that", "conferred", "in recognition",
                   "proudly presented", "is hereby", "this is to")
FOOTER_WORDS = ("date", "certificate id", "certificate no", "cert no", "cert. no", "serial", "id:", "verify")


def tesseract_cmd():
    configured = getattr(settings, "TESSERACT_CMD", "") or os.environ.get("TESSERACT_CMD", "")
    for candidate in (configured, r"C:\Program Files\Tesseract-OCR\tesseract.exe", r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe", "tesseract"):
        if candidate and (candidate == "tesseract" or os.path.exists(candidate)):
            return candidate
    return None


def _hex(rgb):
    return "#{:02X}{:02X}{:02X}".format(*[max(0, min(255, int(round(value)))) for value in rgb[:3]])


def _luma(rgb):
    return 0.2126 * rgb[0] + 0.7152 * rgb[1] + 0.0722 * rgb[2]


def _saturation(rgb):
    high, low = max(rgb[:3]), min(rgb[:3])
    return 0 if high == 0 else (high - low) / high


def palette_of(image):
    """Background, primary (dark), accent (saturated) and text colours of a rendered page."""
    small = image.convert("RGB").resize((240, max(1, int(240 * image.height / image.width))))
    quantized = small.quantize(colors=10, method=1)
    colours = quantized.getpalette()[:30]
    counts = sorted(quantized.getcolors(), reverse=True)
    total = sum(count for count, _index in counts) or 1
    entries = [((colours[index * 3], colours[index * 3 + 1], colours[index * 3 + 2]), count / total) for count, index in counts]
    background = entries[0][0]
    darks = [entry for entry in entries if _luma(entry[0]) < 110 and entry[1] > 0.004]
    # a coloured dark (navy, maroon, green) wins over neutral black/grey such as QR modules
    primary = max(darks, key=lambda entry: entry[1] ** 0.5 * (0.15 + _saturation(entry[0])))[0] if darks else (16, 42, 82)
    accents = [entry for entry in entries if _saturation(entry[0]) > 0.35 and 80 < _luma(entry[0]) < 235 and entry[1] > 0.002]
    accent = max(accents, key=lambda entry: _saturation(entry[0]) * entry[1] ** 0.3)[0] if accents else (201, 154, 53)
    return {"background": _hex(background), "primary": _hex(primary), "accent": _hex(accent), "text": _hex(primary)}


def _font_for(name, bold, italic, size, role):
    lowered = (name or "").lower()
    serif = any(hint in lowered for hint in SERIF_HINTS)
    if role == "name":
        return "cormorant-semibold-italic" if italic or serif else "inter-semibold"
    if serif:
        if italic:
            return "cormorant-semibold-italic" if bold else "cormorant-medium-italic"
        return "playfair-bold" if bold and size >= 18 else "cormorant-bold" if bold else "cormorant-medium"
    if bold:
        return "inter-bold" if size >= 16 else "inter-semibold"
    return "inter-medium" if role in ("title", "event") else "inter"


# ---------------------------------------------------------------- extraction

def _pdf_lines_and_images(raw):
    import pymupdf

    document = pymupdf.open(stream=raw, filetype="pdf")
    try:
        page = document.load_page(0)
        width, height = page.rect.width, page.rect.height
        lines = []
        for block in page.get_text("dict")["blocks"]:
            for line in block.get("lines", []):
                spans = [span for span in line["spans"] if span["text"].strip()]
                if not spans:
                    continue
                text = "".join(span["text"] for span in line["spans"]).strip()
                x0 = min(span["bbox"][0] for span in spans)
                y0 = min(span["bbox"][1] for span in spans)
                x1 = max(span["bbox"][2] for span in spans)
                y1 = max(span["bbox"][3] for span in spans)
                main = max(spans, key=lambda span: len(span["text"]))
                colour = main.get("color", 0)
                flags = main.get("flags", 0)
                lines.append({
                    "text": re.sub(r"\s+", " ", text), "x": x0, "y": y0, "w": x1 - x0, "h": y1 - y0,
                    "size": round(max(span["size"] for span in spans), 1),
                    "color": "#{:06X}".format(colour if isinstance(colour, int) else 0),
                    "fontname": main.get("font", ""), "bold": bool(flags & 16) or "bold" in main.get("font", "").lower(),
                    "italic": bool(flags & 2) or "italic" in main.get("font", "").lower(),
                })
        images = []
        for info in page.get_images(full=True):
            xref = info[0]
            try:
                rects = page.get_image_rects(xref)
                pixmap = pymupdf.Pixmap(document, xref)
                if pixmap.n - pixmap.alpha >= 4:
                    pixmap = pymupdf.Pixmap(pymupdf.csRGB, pixmap)
                smask = info[1]
                if smask:
                    # the image's transparency is stored separately: put it back
                    pixmap = pymupdf.Pixmap(pixmap, pymupdf.Pixmap(document, smask))
                data = pixmap.tobytes("png")
            except Exception:
                continue
            for rect in rects:
                if rect.width * rect.height >= width * height * 0.85:
                    continue  # a full-page raster is artwork, handled below
                if rect.width < 8 or rect.height < 8:
                    continue
                images.append({"data": data, "x": rect.x0, "y": rect.y0, "w": rect.width, "h": rect.height})
        vector_paths = len(page.get_drawings())

        # Artwork layer: the page without its text and without the images extracted above.
        art_doc = pymupdf.open(stream=raw, filetype="pdf")
        art_page = art_doc.load_page(0)
        for line in lines:
            art_page.add_redact_annot(pymupdf.Rect(line["x"], line["y"], line["x"] + line["w"], line["y"] + line["h"]))
        for image in images:
            art_page.add_redact_annot(pymupdf.Rect(image["x"], image["y"], image["x"] + image["w"], image["y"] + image["h"]))
        art_page.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_REMOVE, graphics=pymupdf.PDF_REDACT_LINE_ART_NONE)
        scale = 2200 / max(width, height)
        art_png = art_page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), alpha=False).tobytes("png")
        full_png = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), alpha=False).tobytes("png")
        art_doc.close()
        return {"width": width, "height": height, "lines": lines, "images": images, "art_png": art_png,
                "full_png": full_png, "vector_paths": vector_paths, "method": "pdf"}
    finally:
        document.close()


def _ocr_lines(raw, width_pt, height_pt):
    import numpy
    import cv2
    import pytesseract
    from PIL import Image

    command = tesseract_cmd()
    if not command:
        raise RuntimeError("Text recognition (Tesseract) is not installed on the server.")
    pytesseract.pytesseract.tesseract_cmd = command
    image = Image.open(io.BytesIO(raw)).convert("RGB")
    if max(image.size) > 3000:
        factor = 3000 / max(image.size)
        image = image.resize((int(image.width * factor), int(image.height * factor)))
    pixels = numpy.array(image)
    scale = width_pt / image.width
    data = pytesseract.image_to_data(image, output_type=pytesseract.Output.DICT, config="--psm 3")
    grouped = {}
    for index, word in enumerate(data["text"]):
        word = (word or "").strip()
        try:
            confidence = float(data["conf"][index])
        except (TypeError, ValueError):
            confidence = -1
        if not word or confidence < 55 or not re.search(r"[A-Za-z0-9]", word):
            continue
        key = (data["block_num"][index], data["par_num"][index], data["line_num"][index])
        grouped.setdefault(key, []).append((data["left"][index], data["top"][index], data["width"][index], data["height"][index], word))
    mask = numpy.zeros(pixels.shape[:2], dtype=numpy.uint8)
    lines = []
    for words in grouped.values():
        words.sort()
        x0 = min(word[0] for word in words)
        y0 = min(word[1] for word in words)
        x1 = max(word[0] + word[2] for word in words)
        y1 = max(word[1] + word[3] for word in words)
        text = " ".join(word[4] for word in words)
        box = pixels[y0:y1, x0:x1].reshape(-1, 3).astype(float)
        if box.size == 0:
            continue
        border = numpy.concatenate([pixels[max(0, y0 - 2), x0:x1], pixels[min(pixels.shape[0] - 1, y1 + 1), x0:x1]]).astype(float)
        background = numpy.median(border, axis=0) if border.size else numpy.median(box, axis=0)
        distance = numpy.linalg.norm(box - background, axis=1)
        ink = box[distance >= numpy.percentile(distance, 85)]
        colour = ink.mean(axis=0) if len(ink) else numpy.array([16, 42, 82])
        region = numpy.linalg.norm(pixels[y0:y1, x0:x1].astype(float) - background, axis=2) > 38
        height_px = y1 - y0
        descender = bool(re.search(r"[gjpqy,;()]", text))
        em = height_px / (0.95 if descender else (0.72 if text.isupper() else 0.78))
        letters = re.sub(r"[^A-Za-z0-9]", "", text)
        if em * scale < 6 or len(letters) < 2:
            continue  # tiny lettering or stray marks belong to a logo or ornament: leave them in the artwork
        if len(letters) <= 5 and (y0 + y1) / 2 < pixels.shape[0] * 0.25 and text.upper() == text:
            continue  # a short all-caps word in the header is most likely a logo wordmark
        lines.append({
            "text": text, "x": x0 * scale, "y": y0 * scale, "w": (x1 - x0) * scale, "h": height_px * scale,
            "size": round(em * scale, 1), "color": _hex(colour), "fontname": "", "bold": False, "italic": False,
        })
        mask[y0:y1, x0:x1][region] = 255  # this line's ink is removed from the artwork
    mask = cv2.dilate(mask, numpy.ones((5, 5), numpy.uint8), iterations=2)
    bgr = cv2.cvtColor(pixels, cv2.COLOR_RGB2BGR)
    cleaned = cv2.inpaint(bgr, mask, 5, cv2.INPAINT_TELEA)
    ok, encoded = cv2.imencode(".png", cleaned)
    full = io.BytesIO()
    image.save(full, format="PNG")
    return {"width": width_pt, "height": height_pt, "lines": lines, "images": [], "art_png": encoded.tobytes() if ok else None,
            "full_png": full.getvalue(), "vector_paths": 0, "method": "ocr"}


def _find_qr_codes(png, page_w):
    """Existing QR codes on the reference page (bounding boxes in points). They are removed from the
    artwork: a reference's old QR would point somewhere else. The real QR takes the same place."""
    import numpy
    import cv2

    image = cv2.imdecode(numpy.frombuffer(png, numpy.uint8), cv2.IMREAD_COLOR)
    if image is None:
        return []
    scale = page_w / image.shape[1]
    detector = cv2.QRCodeDetector()
    boxes = []
    try:
        found, points = detector.detectMulti(image)
    except cv2.error:
        found, points = False, None
    if not found or points is None:
        single, point = detector.detect(image)
        points = [point] if single and point is not None else []
    for quad in points:
        quad = numpy.array(quad).reshape(-1, 2)
        x0, y0 = quad.min(axis=0)
        x1, y1 = quad.max(axis=0)
        if x1 - x0 < 10 or y1 - y0 < 10:
            continue
        pad = (x1 - x0) * 0.12
        boxes.append(((x0 - pad) * scale, (y0 - pad) * scale, (x1 - x0 + 2 * pad) * scale, (y1 - y0 + 2 * pad) * scale))
    return boxes


def _erase_boxes(png, boxes, page_w):
    """Paint boxes (points) on a page raster with the colour around them."""
    import numpy
    import cv2

    image = cv2.imdecode(numpy.frombuffer(png, numpy.uint8), cv2.IMREAD_COLOR)
    scale = image.shape[1] / page_w
    for x, y, w, h in boxes:
        x0, y0 = max(0, int(x * scale)), max(0, int(y * scale))
        x1, y1 = min(image.shape[1], int((x + w) * scale)), min(image.shape[0], int((y + h) * scale))
        ring = numpy.concatenate([
            image[max(0, y0 - 6):y0, x0:x1].reshape(-1, 3), image[y1:y1 + 6, x0:x1].reshape(-1, 3),
            image[y0:y1, max(0, x0 - 6):x0].reshape(-1, 3), image[y0:y1, x1:x1 + 6].reshape(-1, 3),
        ])
        colour = numpy.median(ring, axis=0) if len(ring) else numpy.array([255, 255, 255])
        image[y0:y1, x0:x1] = colour
    ok, encoded = cv2.imencode(".png", image)
    return encoded.tobytes() if ok else png


def _reference_raw(reference):
    from django.core.files.storage import default_storage

    with default_storage.open(reference.file.name, "rb") as handle:
        return handle.read()


def analyse(reference):
    """Extract what can really be extracted from a reference, and classify its text lines."""
    from PIL import Image

    raw = _reference_raw(reference)
    if reference.kind == "pdf":
        result = _pdf_lines_and_images(raw)
    else:
        result = _ocr_lines(raw, reference.width_pt, reference.height_pt)
    result["palette"] = palette_of(Image.open(io.BytesIO(result["full_png"])))
    classify(result)
    for role in ("title", "name", "header"):
        line = next((line for line in result["lines"] if line["role"] == role), None)
        if line:
            rgb = tuple(int(line["color"][i:i + 2], 16) for i in (1, 3, 5))
            if _luma(rgb) < 120:
                # the headline's own ink colour is a truer primary than averaged page pixels
                result["palette"]["primary"] = result["palette"]["text"] = line["color"]
                break
    result["qr_boxes"] = _find_qr_codes(result["full_png"], result["width"])
    if result["qr_boxes"] and result.get("art_png"):
        result["art_png"] = _erase_boxes(result["art_png"], result["qr_boxes"], result["width"])
    classify(result)
    return result


MONTHS = ("january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december")


def _is_dates(text):
    lowered = text.lower()
    return "date" in lowered or any(month in lowered for month in MONTHS) or bool(re.search(r"\b\d{1,2}[/.-]\d{1,2}[/.-]\d{2,4}\b", lowered))


def classify(result):
    """Give each text line a role: header, title, presented, name, event, description, signature, footer, static."""
    width, height = result["width"], result["height"]
    lines = [line for line in result["lines"] if len(re.sub(r"[^A-Za-z0-9]", "", line["text"])) >= 2]
    lines.sort(key=lambda line: (line["y"], line["x"]))
    for line in lines:
        line["role"] = ""
    centre = lambda line: line["y"] + line["h"] / 2  # noqa: E731
    words = lambda line: len(line["text"].split())  # noqa: E731
    titles = [line for line in lines if "certificate" in line["text"].lower() and words(line) <= 7 and centre(line) < height * 0.6]
    title = max(titles, key=lambda line: line["size"]) if titles else None
    if title:
        title["role"] = "title"
    # footer and signature rows sit in the bottom band
    for line in lines:
        if line["role"] or centre(line) <= height * 0.7:
            continue
        lowered = line["text"].lower()
        if "scan" in lowered or lowered.strip(" .:") in ("verify", "verify here", "scan to verify"):
            line["role"] = "qr-label"  # the caption of the reference's QR code, replaced with the real QR
        elif any(word in lowered for word in FOOTER_WORDS) and len(line["text"]) < 90:
            line["role"] = "footer"
        elif any(word in lowered for word in SIGNATURE_WORDS) or words(line) <= 4:
            line["role"] = "signature"
    # the participant name: the largest short line in the middle band (not a sentence, not a date)
    top_limit = centre(title) if title else height * 0.25
    middle = [line for line in lines if not line["role"] and top_limit < centre(line) < height * 0.8]
    names = [line for line in middle if words(line) <= 6 and not line["text"].rstrip().endswith(".") and not _is_dates(line["text"])
             and not any(word in line["text"].lower() for word in PRESENTED_WORDS)]
    name = max(names, key=lambda line: line["size"]) if names else None
    if name:
        name["role"] = "name"
    for line in lines:
        if line["role"]:
            continue
        lowered = line["text"].lower()
        if centre(line) < top_limit:
            line["role"] = "header"
        elif name and centre(line) < centre(name) and any(word in lowered for word in PRESENTED_WORDS):
            line["role"] = "presented"
        elif (any(word in lowered for word in EVENT_WORDS) and words(line) <= 12 and not _is_dates(line["text"])
              and not any(other["role"] == "event" for other in lines)):
            line["role"] = "event"
        elif centre(line) < height * 0.8:
            line["role"] = "description"
        else:
            line["role"] = "static"
    result["lines"] = lines
    return result


# ---------------------------------------------------------------- building designs

def _union(lines):
    x0 = min(line["x"] for line in lines)
    y0 = min(line["y"] for line in lines)
    x1 = max(line["x"] + line["w"] for line in lines)
    y1 = max(line["y"] + line["h"] for line in lines)
    return x0, y0, x1 - x0, y1 - y0


def _align_of(line, width):
    centre = line["x"] + line["w"] / 2
    if abs(centre - width / 2) < width * 0.08:
        return "center"
    return "left" if centre < width / 2 else "right"


def _free_corner(occupied, width, height, size):
    """A corner spot for the QR code that overlaps the least with existing content."""
    box_h = size + 8 * 1.9
    margin = 40
    candidates = [(width - margin - size, height - margin - box_h), (margin, height - margin - box_h),
                  (width - margin - size, margin), (margin, margin)]

    def overlap(x, y):
        total = 0.0
        for ox, oy, ow, oh in occupied:
            dx = min(x + size, ox + ow) - max(x, ox)
            dy = min(y + box_h, oy + oh) - max(y, oy)
            if dx > 0 and dy > 0:
                total += dx * dy
        return total

    return min(candidates, key=lambda point: overlap(*point))


def build_original(reference, result, art_src, image_srcs):
    width, height = result["width"], result["height"]
    palette = result["palette"]
    b = designs.Builder()
    if art_src:
        b.image("Reference artwork (background, not editable)", art_src, 0, 0, width, height, fit="fill", locked=True)
    for (image, src) in image_srcs:
        b.image("Reference image", src, image["x"], image["y"], image["w"], image["h"])
    occupied = [(image["x"], image["y"], image["w"], image["h"]) for image, _src in image_srcs]
    lines = result["lines"]
    by_role = lambda role: [line for line in lines if line["role"] == role]  # noqa: E731
    pad = 6
    for line in lines:
        role = line["role"]
        if role in ("description", "signature", "footer", "qr-label"):
            continue
        text = {"title": "{{title}}", "name": "{{recipient_name}}", "event": "{{event_name}}"}.get(role, line["text"])
        size = max(6.0, min(120.0, line["size"]))
        font = _font_for(line["fontname"], line["bold"], line["italic"], size, role)
        align = _align_of(line, width)
        x, w = line["x"] - pad, line["w"] + 2 * pad
        if role in ("title", "name", "event"):
            # dynamic text needs room: widen the box symmetrically around its alignment
            target = width * (0.8 if role != "name" else 0.74)
            if align == "center":
                x, w = (width - target) / 2, target
            elif align == "left":
                w = min(target, width - x - 30)
            else:
                x, w = max(30, line["x"] + line["w"] - target), min(target, line["x"] + line["w"] - 30 + pad)
        h = max(line["h"] * 1.35, size * 1.3) * (2.1 if role in ("name", "event") else 1)
        y = line["y"] + line["h"] / 2 - h / 2 if role not in ("name", "event") else line["y"] - size * 0.2
        b.text({"title": "Certificate title", "name": "Participant name", "event": "Program / event",
                "presented": "Presented line", "header": "Header text"}.get(role, "Text"),
               text, round(x, 2), round(y, 2), round(w, 2), round(h, 2), font=font, size=size,
               min_size=max(6.0, round(size * 0.5, 1)), color=line["color"], align=align, valign="top" if role in ("name", "event") else "middle",
               line_height=1.05 if role == "name" else 1.15, transform="upper" if role == "title" and line["text"].isupper() else "none",
               role="recipient_name" if role == "name" else "")
        occupied.append((x, y, w, h))
    description = by_role("description")
    if description:
        x, y, w, h = _union(description)
        size = max(8.0, min(16.0, sum(line["size"] for line in description) / len(description)))
        b.text("Description", "{{description}}\n{{achievement}}\n{{dates}}", round(x - pad, 2), round(y - 2, 2), round(w + 2 * pad, 2),
               round(max(h + 8, size * 3.6), 2), font=_font_for(description[0]["fontname"], False, description[0]["italic"], size, "description"),
               size=size, min_size=7, color=description[0]["color"], align=_align_of(description[0], width), line_height=1.3)
        occupied.append((x, y, w, h))
    signatures = by_role("signature")
    if signatures:
        x, y, w, h = _union(signatures)
        sig_y = max(y - 44, height * 0.62)
        # The reference artwork keeps its own signature lines, so the block draws none of its own.
        b.signatures(round(max(30, x - 20), 2), round(sig_y, 2), round(min(width - 60, w + 40), 2), round(y + h - sig_y + 10, 2),
                     color=palette["primary"], lineColor=palette["accent"], showLine=not art_src)
        occupied.append((x - 20, sig_y, w + 40, y + h - sig_y + 10))
    footers = by_role("footer")
    sig_box = occupied[-1] if signatures else None
    if footers:
        x, y, w, h = _union(footers)
        id_w = min(width - 60, max(w + 80, 360))
        id_x, id_y = max(30, x + w / 2 - id_w / 2), y - 2
        if sig_box and id_y + 16 > sig_box[1] and id_y < sig_box[1] + sig_box[3]:
            id_y = sig_box[1] - 20  # the signature columns need that row: use the clear space above them
        b.text("Certificate ID", designs.ID_LINE, round(id_x, 2), round(id_y, 2), round(id_w, 2), 16,
               size=9.5, min_size=7.5, color=footers[0]["color"], align="center", role="certificate_id")
    else:
        b.text("Certificate ID", designs.ID_LINE, round(width * 0.2, 2), round(height - 44, 2), round(width * 0.6, 2), 16,
               size=9.5, min_size=7.5, color=palette["primary"], role="certificate_id")
        occupied.append((width * 0.2, height - 44, width * 0.6, 16))
    if not by_role("name"):
        b.text("Participant name", "{{recipient_name}}", width * 0.13, height * 0.42, width * 0.74, 64, font="cormorant-semibold-italic",
               size=40, min_size=22, color=palette["primary"], role="recipient_name")
    if result.get("qr_boxes"):
        # the real verification QR goes where the reference had its QR code
        x, y, w, h = max(result["qr_boxes"], key=lambda box: box[2] * box[3])
        side = max(canvas.QR_MIN, min(w, h))
        b.qr(round(x + (w - side) / 2, 2), round(y + (h - side) / 2, 2), round(side, 2), card=False)
    else:
        qx, qy = _free_corner(occupied, width, height, 70)
        b.qr(round(qx, 2), round(qy, 2), 70, cardStroke=palette["accent"])
    doc = b.doc("reference-original", "Original style", palette["background"])
    doc["page"]["orientation"] = "landscape" if width >= height else "portrait"
    return canvas.normalize_canvas(doc)


def _recolour(doc, palette, header_lines, serif_title):
    """A starting design recoloured with the reference palette and its header text."""
    swap = {
        designs.NAVY: palette["primary"], designs.DEEP: palette["primary"], designs.GOLD: palette["accent"],
        designs.GOLD_DARK: palette["accent"],
    }
    doc = canvas.copy_design(doc)
    if doc["page"]["background"] in ("#FFFFFF", "#FBF7EE"):
        doc["page"]["background"] = palette["background"] if canvas.engine._is_dark(palette["background"]) is False else "#FFFFFF"
    for element in doc["elements"]:
        for key in ("color", "fill", "stroke", "cardStroke", "lineColor"):
            if element.get(key) in swap:
                element[key] = swap[element[key]]
        if element["type"] == "text" and element["name"] == "College name" and header_lines:
            element["text"] = header_lines[0]
        if element["type"] == "text" and element["name"] == "Certificate title" and serif_title is not None:
            element["font"] = ("playfair-bold" if serif_title else "inter-bold")
    return doc


def build_variations(reference):
    """Analyse a reference and return [(variation key, label, design)], with the extraction report."""
    result = analyse(reference)
    art_src = canvas.save_asset(result["art_png"], "png") if result.get("art_png") else None
    image_srcs = [(image, canvas.save_asset(image["data"], "png")) for image in result["images"]]
    palette = result["palette"]
    header_lines = [line["text"] for line in result["lines"] if line["role"] == "header"]
    title = next((line for line in result["lines"] if line["role"] == "title"), None)
    serif_title = None if title is None else any(hint in title["fontname"].lower() for hint in SERIF_HINTS) or result["method"] == "ocr"
    roles = {}
    for line in result["lines"]:
        roles[line["role"]] = roles.get(line["role"], 0) + 1
    extraction = {
        "method": "PDF text and images" if result["method"] == "pdf" else "Text recognition (OCR)",
        "text_lines": len(result["lines"]),
        "images": len(result["images"]),
        "dynamic_fields": sum(roles.get(role, 0) for role in ("title", "name", "event", "description", "signature", "footer")),
        "notes": [],
    }
    if result.get("qr_boxes"):
        extraction["notes"].append("The reference's own QR code was removed; the certificate's real verification QR takes its place.")
    if result["method"] == "pdf":
        extraction["notes"].append("{} vector shapes (borders, ornaments) stay in the reference artwork layer.".format(result["vector_paths"]))
    else:
        extraction["notes"].append("Logos, borders and other artwork stay in the reference artwork layer; replace or delete it as needed.")
        extraction["notes"].append("Font sizes and colours of recognised text are estimates.")
    if not roles.get("name"):
        extraction["notes"].append("No participant-name line was recognised; a name field was added.")
    original = build_original(reference, result, art_src, image_srcs)
    modern = _recolour(designs.modern_editorial(), palette, header_lines, serif_title)
    premium = _recolour(designs.premium_institutional(), palette, header_lines, serif_title)
    variations = []
    for key, label, doc in (("original", "Original style", original), ("modern", "Modernised", modern), ("premium", "Premium", premium)):
        doc["meta"] = {"design": "reference-" + key, "source": "reference:{}".format(reference.id), "label": label,
                       "variation": key, "extraction": extraction}
        variations.append((key, label, canvas.normalize_canvas(doc)))
    return variations, extraction, result
