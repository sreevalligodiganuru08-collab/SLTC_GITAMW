"""The six starting designs for the canvas certificate editor.

Each design is a page of independent elements (see certificate_canvas.py), so every logo, text
block, line and ornament can be selected, moved, resized, restyled, replaced or removed in the
editor. Participant, event, date, ID and QR content always comes from dynamic fields.
"""
import math

from . import certificate_canvas as canvas
from .certificate_render import INSTITUTION

W, H = 841.89, 595.28
NAVY, DEEP, GOLD, GOLD_DARK, MUTED, IVORY = "#102A52", "#0B1F3F", "#C99A35", "#9A7424", "#5C6A80", "#FFFEFA"
COLLEGE, PLACE, DEPARTMENT = INSTITUTION["college"], INSTITUTION["place"], INSTITUTION["department"]
ID_LINE = "Certificate ID: {{certificate_id}}  ·  Issued {{issue_date}}"
DETAILS = "{{achievement}}\n{{dates}}"


class Builder:
    def __init__(self):
        self.elements = []
        self.count = 0

    def _add(self, kind, name, x, y, w, h, **props):
        self.count += 1
        element = {"id": "e{:03d}".format(self.count), "type": kind, "name": name, "x": x, "y": y, "w": w, "h": h}
        element.update(props)
        self.elements.append(element)
        return element

    def text(self, name, text, x, y, w, h, font="inter", size=14, color=NAVY, align="center", valign="middle",
             tracking=0.0, line_height=1.2, transform="none", min_size=None, role="", **extra):
        return self._add("text", name, x, y, w, h, text=text, font=font, size=size,
                         minSize=min_size if min_size is not None else max(6.0, round(size * 0.6, 1)),
                         color=color, align=align, valign=valign, tracking=tracking, lineHeight=line_height,
                         transform=transform, role=role, **extra)

    def image(self, name, src, x, y, w, h, fit="contain", **extra):
        return self._add("image", name, x, y, w, h, src=src, fit=fit, **extra)

    def shape(self, name, shape, x, y, w, h, fill="", stroke="", stroke_width=1.0, **extra):
        return self._add("shape", name, x, y, w, h, shape=shape, fill=fill, stroke=stroke, strokeWidth=stroke_width, **extra)

    def line(self, name, x0, y0, x1, y1, color=GOLD, width=1.0, **extra):
        """A straight line between two points (stored as a rotated line element)."""
        length = math.hypot(x1 - x0, y1 - y0)
        angle = math.degrees(math.atan2(y1 - y0, x1 - x0))
        box_h = max(width, 2.0)
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        return self.shape(name, "line", round(cx - length / 2, 3), round(cy - box_h / 2, 3), round(length, 3), box_h,
                          stroke=color, stroke_width=width, rotation=round(angle, 3), **extra)

    def qr(self, x, y, size, label="Scan to verify", label_size=8.0, **extra):
        return self._add("qr", "Verification QR code", x, y, size, round(size + (label_size * 1.9 if label else 0), 3),
                         label=label, labelSize=label_size, **extra)

    def signatures(self, x, y, w, h, **extra):
        return self._add("signatures", "Signatures", x, y, w, h, **extra)

    def doc(self, key, label, background):
        return canvas.normalize_canvas({
            "format": "canvas",
            "page": {"size": "A4", "orientation": "landscape", "background": background},
            "elements": self.elements,
            "meta": {"design": key, "source": "builtin", "label": label},
        })


def diamond(b, name, cx, cy, w, h, color=GOLD, **extra):
    return b.shape(name, "polygon", cx - w / 2, cy - h / 2, w, h, fill=color, points=[[0.5, 0], [1, 0.5], [0.5, 1], [0, 0.5]], **extra)


def chamfer_points(w, h, c):
    cx, cy = c / w, c / h
    return [[cx, 0], [1 - cx, 0], [1, cy], [1, 1 - cy], [1 - cx, 1], [cx, 1], [0, 1 - cy], [0, cy]]


# ---------------------------------------------------------------- 1. Premium Institutional

def premium_institutional():
    b = Builder()
    b.shape("Outer frame", "rect", 18, 18, W - 36, H - 36, stroke=NAVY, stroke_width=2.2)
    b.shape("Inner gold frame", "rect", 30, 30, W - 60, H - 60, stroke=GOLD, stroke_width=0.8, double=True)
    for index, (cx, cy) in enumerate(((30, 30), (W - 30, 30), (30, H - 30), (W - 30, H - 30))):
        diamond(b, "Corner ornament {}".format(index + 1), cx, cy, 12, 12, group="corners")
    b.image("College emblem", "asset:college-logo", 66, 50, 82, 82)
    b.image("SLTC logo", "asset:sltc-logo", W - 148, 50, 82, 82)
    b.text("College name", COLLEGE, 166, 54, W - 332, 28, font="playfair-bold", size=19)
    b.text("College place", PLACE, 166, 82, W - 332, 16, size=10.5, color=MUTED)
    b.text("Department", DEPARTMENT, 166, 100, W - 332, 18, font="inter-semibold", size=11.5, color=GOLD_DARK)
    b.line("Header rule left", 250, 140, W / 2 - 12, 140, group="divider")
    diamond(b, "Header ornament", W / 2, 140, 10, 8, group="divider")
    b.line("Header rule right", W / 2 + 12, 140, W - 250, 140, group="divider")
    b.text("Certificate title", "{{title}}", 110, 158, W - 220, 46, font="playfair-bold", size=32, transform="upper",
           tracking=0.05, line_height=1.1, min_size=18)
    b.text("Program / event", "{{event_name}}", 130, 206, W - 260, 42, font="cormorant-semibold", size=19, line_height=1.1, min_size=12)
    b.text("Presented line", "This certificate is proudly presented to", 160, 250, W - 320, 22,
           font="cormorant-medium-italic", size=15, color=MUTED)
    b.text("Participant name", "{{recipient_name}}", 100, 274, W - 200, 72, font="cormorant-semibold-italic", size=46,
           min_size=24, line_height=1.0, role="recipient_name")
    b.line("Name rule", W / 2 - 160, 350, W / 2 + 160, 350, width=1.2)
    b.text("Description", "{{description}}", 150, 358, W - 300, 40, size=11.5, color=MUTED, line_height=1.35, min_size=8)
    b.text("Dates and achievement", DETAILS, 150, 398, W - 300, 32, font="inter-medium", size=10.5, line_height=1.3, min_size=8)
    b.signatures(104, 440, 560, 80)
    b.qr(W - 150, 418, 72)
    b.text("Certificate ID", ID_LINE, 150, 530, W - 300, 16, font="inter-medium", size=9.5, min_size=7.5, role="certificate_id")
    return b.doc("premium-institutional", "Premium Institutional", "#FBF7EE")


# ---------------------------------------------------------------- 2. Modern Editorial

def modern_editorial():
    b = Builder()
    band = 252
    b.shape("Side band", "rect", 0, 0, band, H, fill=NAVY)
    b.shape("Gold edge", "rect", band, 0, 6, H, fill=GOLD)
    b.shape("Corner block", "polygon", W - 130, 0, 130, 130, fill="#E9EEF6", points=[[0, 0], [1, 0], [1, 1]])
    b.shape("Corner accent", "polygon", W - 64, 0, 64, 64, fill=GOLD, points=[[0, 0], [1, 0], [1, 1]])
    b.shape("Logo card", "rect", 28, 34, 196, 100, fill="#FFFFFF", radius=10)
    b.image("College emblem", "asset:college-logo", 40, 44, 80, 80)
    b.image("SLTC logo", "asset:sltc-logo", 132, 44, 80, 80)
    b.text("Certificate title", "{{title}}", 30, 160, 200, 150, font="playfair-bold", size=34, color="#FFFFFF",
           align="left", valign="top", line_height=1.05, min_size=18)
    b.shape("Title bar", "rect", 30, 318, 52, 4, fill=GOLD)
    b.text("Department", DEPARTMENT, 30, 336, 196, 44, font="inter-medium", size=10.5, color="#C9D3E6", align="left",
           valign="top", line_height=1.35, min_size=8)
    b.text("College name", COLLEGE, 30, 382, 196, 46, font="inter-semibold", size=11, color="#FFFFFF", align="left",
           valign="top", line_height=1.3, min_size=8)
    b.text("College place", PLACE, 30, 428, 196, 16, size=9.5, color="#C9D3E6", align="left")
    b.qr(32, H - 142, 72, card=True, cardStroke="")
    b.text("Community", "STUDENT-LED TECH COMMUNITY  ·  SLTC", 300, 66, 490, 16, font="inter-semibold", size=10,
           color=GOLD_DARK, align="left", tracking=0.18)
    b.text("Program / event", "{{event_name}}", 300, 92, 490, 62, font="playfair-semibold", size=22, align="left",
           valign="top", line_height=1.15, min_size=13)
    b.line("Content rule", 300, 168, W - 52, 168, color="#D8DEE8", width=0.8)
    b.text("Presented line", "Presented to", 300, 192, 490, 18, font="inter-medium", size=11, color=MUTED, align="left",
           tracking=0.12, transform="upper")
    b.text("Participant name", "{{recipient_name}}", 300, 214, 505, 84, font="inter-bold", size=40, align="left",
           min_size=22, line_height=1.05, role="recipient_name")
    b.shape("Name bar", "rect", 300, 304, 72, 4, fill=GOLD)
    b.text("Description", "{{description}}", 300, 322, 470, 54, size=12, color=MUTED, align="left", valign="top",
           line_height=1.4, min_size=8)
    b.text("Dates and achievement", DETAILS, 300, 378, 470, 32, font="inter-semibold", size=10.5, align="left", valign="top",
           line_height=1.3, min_size=8)
    b.signatures(286, 438, 520, 80, font="inter-semibold", nameSize=11.5, lineColor=NAVY)
    b.text("Certificate ID", ID_LINE, 300, H - 46, 490, 16, font="inter-medium", size=9.5, color=MUTED, align="left",
           min_size=7.5, role="certificate_id")
    return b.doc("modern-editorial", "Modern Editorial", "#FFFFFF")


# ---------------------------------------------------------------- 3. Heritage Academic

def heritage_academic():
    b = Builder()
    b.shape("Border band", "rect", 18, 18, W - 36, H - 36, stroke=NAVY, stroke_width=12)
    b.shape("Border beads", "rect", 18, 18, W - 36, H - 36, stroke=GOLD, stroke_width=1.2, dash=True)
    b.shape("Inner frame", "rect", 34, 34, W - 68, H - 68, stroke=GOLD, stroke_width=0.8, double=True)
    for index, (cx, cy) in enumerate(((18, 18), (W - 18, 18), (18, H - 18), (W - 18, H - 18))):
        b.shape("Corner rosette {}".format(index + 1), "star", cx - 13, cy - 13, 26, 26, fill=GOLD, starPoints=8,
                innerRatio=0.5, group="rosettes")
    b.shape("Laurel left", "laurel", W / 2 - 104, 40, 62, 94, fill=GOLD, stroke=GOLD, stroke_width=1, direction="left", leaves=8)
    b.shape("Laurel right", "laurel", W / 2 + 42, 40, 62, 94, fill=GOLD, stroke=GOLD, stroke_width=1, direction="right", leaves=8)
    b.image("College emblem", "asset:college-logo", W / 2 - 42, 46, 84, 84)
    b.text("College name", COLLEGE, 110, 136, W - 220, 24, font="cormorant-bold", size=20)
    b.text("College place and department", "{}  ·  {}".format(PLACE, DEPARTMENT), 110, 160, W - 220, 18,
           font="cormorant-medium", size=12.5, color=MUTED)
    b.text("Certificate title", "{{title}}", 90, 188, W - 180, 44, font="cormorant-bold", size=36, transform="upper",
           tracking=0.12, line_height=1.05, min_size=18)
    b.line("Ornament rule left", W / 2 - 130, 238, W / 2 - 14, 238, group="ornament")
    diamond(b, "Ornament", W / 2, 238, 12, 8, group="ornament")
    b.line("Ornament rule right", W / 2 + 14, 238, W / 2 + 130, 238, group="ornament")
    b.text("Program / event", "{{event_name}}", 120, 246, W - 240, 36, font="cormorant-semibold-italic", size=18,
           line_height=1.05, min_size=12)
    b.text("Presented line", "This is to certify that", 200, 284, W - 400, 28, font="greatvibes", size=21, color=GOLD_DARK)
    b.text("Participant name", "{{recipient_name}}", 110, 312, W - 220, 62, font="cormorant-bold", size=42, min_size=22,
           line_height=1.0, role="recipient_name")
    b.line("Name rule", W / 2 - 170, 376, W / 2 + 170, 376, width=0.8)
    b.text("Description", "{{description}}", 150, 382, W - 300, 38, font="cormorant-medium", size=14, color="#4A5568",
           line_height=1.25, min_size=9)
    b.text("Dates and achievement", DETAILS, 150, 420, W - 300, 24, font="cormorant-semibold", size=12, line_height=1.2, min_size=8)
    b.shape("Seal ring", "ellipse", 66, 444, 92, 92, fill="#FFFFFF", stroke=GOLD, stroke_width=1.4, double=True)
    b.image("SLTC logo", "asset:sltc-logo", 80, 458, 64, 64)
    b.signatures(186, 448, 470, 78, font="cormorant-semibold-italic", nameSize=13.5, designationFont="cormorant-medium",
                 designationSize=10)
    b.qr(W - 146, 436, 68, cardStroke=GOLD)
    b.text("Certificate ID", ID_LINE, 186, 532, 470, 14, font="cormorant-semibold", size=10.5, color=NAVY, min_size=7.5,
           role="certificate_id")
    return b.doc("heritage-academic", "Heritage Academic", "#FBF5E6")


# ---------------------------------------------------------------- 4. Technology Innovation

def technology_innovation():
    b = Builder()
    b.shape("Chamfered frame", "polygon", 20, 20, W - 40, H - 40, stroke=NAVY, stroke_width=1.4,
            points=chamfer_points(W - 40, H - 40, 26))
    for index, (x0, y0, x1, y1) in enumerate(((20, 52, 52, 20), (W - 52, 20, W - 20, 52), (20, H - 52, 52, H - 20), (W - 52, H - 20, W - 20, H - 52))):
        b.line("Gold chamfer {}".format(index + 1), x0, y0, x1, y1, width=2.2, group="chamfers")
    # circuit traces on the left edge
    traces = ((236, 70), (262, 52), (288, 80), (314, 44), (340, 66))
    for index, (y, length) in enumerate(traces):
        b.line("Trace {}".format(index + 1), 20, y, 20 + length, y, color="#C9D3E6", width=1, group="circuit")
        b.line("Trace bend {}".format(index + 1), 20 + length, y, 20 + length + 14, y - 14, color="#C9D3E6", width=1, group="circuit")
        b.shape("Trace node {}".format(index + 1), "ellipse", 20 + length + 11, y - 17, 6, 6, fill="#FFFFFF", stroke=GOLD,
                stroke_width=1, group="circuit")
    # node network on the right edge
    nodes = [(W - 96, 262), (W - 62, 240), (W - 44, 286), (W - 80, 312), (W - 52, 336)]
    for index, ((x0, y0), (x1, y1)) in enumerate(((nodes[0], nodes[1]), (nodes[1], nodes[2]), (nodes[0], nodes[3]), (nodes[3], nodes[2]), (nodes[3], nodes[4]))):
        b.line("Network link {}".format(index + 1), x0, y0, x1, y1, color="#C9D3E6", width=0.8, group="network")
    for index, (x, y) in enumerate(nodes):
        b.shape("Network node {}".format(index + 1), "ellipse", x - 3.5, y - 3.5, 7, 7, fill=GOLD if index % 2 else NAVY,
                group="network")
    b.image("College emblem", "asset:college-logo", 56, 42, 64, 64)
    b.image("SLTC logo", "asset:sltc-logo", 128, 42, 64, 64)
    b.shape("Header rule", "rect", 204, 46, 2, 58, fill=GOLD)
    b.text("College name", COLLEGE, 218, 44, 420, 22, font="inter-bold", size=15, align="left", min_size=10)
    b.text("College place", PLACE, 218, 66, 420, 14, size=9.5, color=MUTED, align="left")
    b.text("Department", DEPARTMENT, 218, 82, 420, 18, font="inter-semibold", size=10.5, color=GOLD_DARK, align="left", min_size=8)
    b.qr(W - 138, 38, 78, cardStroke=NAVY)
    chevron = [[1, 0], [0.3, 0.5], [1, 1], [0.72, 1], [0.02, 0.5], [0.72, 0]]
    b.shape("Bracket left", "polygon", 84, 176, 16, 28, fill=GOLD, points=chevron, group="brackets")
    b.shape("Bracket right", "polygon", W - 100, 176, 16, 28, fill=GOLD, points=[[1 - x, y] for x, y in chevron], group="brackets")
    b.text("Certificate title", "{{title}}", 106, 170, W - 212, 40, font="inter-bold", size=29, transform="upper",
           tracking=0.14, min_size=16)
    b.text("Program / event", "{{event_name}}", 120, 214, W - 240, 42, font="inter-semibold", size=18, color=GOLD_DARK,
           line_height=1.12, min_size=11)
    b.text("Presented line", "This certificate is proudly presented to", 160, 262, W - 320, 18, size=12, color=MUTED)
    b.text("Participant name", "{{recipient_name}}", 110, 284, W - 220, 62, font="inter-bold", size=38, min_size=22,
           line_height=1.05, role="recipient_name")
    b.line("Name line", W / 2 - 190, 352, W / 2 + 190, 352, color=NAVY, width=1, group="name-line")
    b.shape("Name node left", "ellipse", W / 2 - 194, 348, 8, 8, fill=GOLD, group="name-line")
    b.shape("Name node right", "ellipse", W / 2 + 186, 348, 8, 8, fill=GOLD, group="name-line")
    b.text("Description", "{{description}}", 150, 362, W - 300, 40, size=12, color=MUTED, line_height=1.35, min_size=8)
    b.text("Dates and achievement", DETAILS, 150, 402, W - 300, 30, font="inter-semibold", size=10.5, line_height=1.3, min_size=8)
    b.signatures(120, 440, W - 240, 78, font="inter-semibold", nameSize=11.5, lineColor=NAVY)
    b.text("Certificate ID", ID_LINE, 150, H - 54, W - 300, 14, font="inter-medium", size=9.5, color=MUTED, min_size=7.5,
           role="certificate_id")
    for row in range(3):
        for col in range(5):
            b.shape("Grid dot", "ellipse", 46 + col * 11, H - 96 + row * 11, 2.4, 2.4, fill="#C9D3E6", group="dot-grid")
    return b.doc("technology-innovation", "Technology Innovation", "#F8FAFD")


# ---------------------------------------------------------------- 5. Minimal Luxury

def minimal_luxury():
    b = Builder()
    tick, inset = 46, 38
    for index, (x, y, sx, sy) in enumerate(((inset, inset, 1, 1), (W - inset, inset, -1, 1), (inset, H - inset, 1, -1), (W - inset, H - inset, -1, -1))):
        b.line("Corner tick {}a".format(index + 1), x, y, x + sx * tick, y, width=0.8, group="corner-ticks")
        b.line("Corner tick {}b".format(index + 1), x, y, x, y + sy * tick, width=0.8, group="corner-ticks")
    b.image("College emblem", "asset:college-logo", W / 2 - 62, 56, 46, 46)
    b.shape("Logo divider", "rect", W / 2 - 0.5, 60, 1, 38, fill=GOLD)
    b.image("SLTC logo", "asset:sltc-logo", W / 2 + 16, 56, 46, 46)
    b.text("College name", COLLEGE, 120, 112, W - 240, 14, font="inter-medium", size=8.5, tracking=0.2, transform="upper", min_size=6.5)
    b.text("College place and department", "{}  ·  {}".format(PLACE, DEPARTMENT), 120, 128, W - 240, 14, size=8,
           color=MUTED, tracking=0.12, transform="upper", min_size=6)
    b.text("Certificate title", "{{title}}", 140, 178, W - 280, 22, font="inter-medium", size=11, color=GOLD_DARK,
           tracking=0.4, transform="upper", min_size=8)
    b.text("Program / event", "{{event_name}}", 140, 202, W - 280, 26, font="cormorant-medium-italic", size=17, color=MUTED, min_size=11)
    b.text("Participant name", "{{recipient_name}}", 90, 236, W - 180, 92, font="cormorant-medium", size=60, min_size=26,
           line_height=1.0, role="recipient_name")
    b.line("Hairline", W / 2 - 40, 340, W / 2 + 40, 340, width=0.8)
    b.text("Description", "{{description}}", 170, 354, W - 340, 44, font="cormorant-medium", size=15, color="#4A5568",
           line_height=1.3, min_size=10)
    b.text("Dates and achievement", DETAILS, 170, 400, W - 340, 28, size=9.5, color=MUTED, tracking=0.05, line_height=1.35, min_size=7)
    b.signatures(196, 446, W - 392, 72, font="cormorant-medium-italic", nameSize=13.5, designationSize=8.5, lineColor="#D9C89E")
    b.qr(W - 124, H - 136, 62, label="Verify", label_size=7.5, card=False)
    b.text("Certificate ID", "Certificate ID  {{certificate_id}}", 62, H - 70, 320, 14, size=8.5, color=MUTED, align="left",
           tracking=0.04, min_size=7.5, role="certificate_id")
    b.text("Issue date", "Issued {{issue_date}}", 62, H - 55, 320, 13, size=8, color=MUTED, align="left", min_size=7)
    return b.doc("minimal-luxury", "Minimal Luxury", "#FFFFFF")


# ---------------------------------------------------------------- 6. Creative Achievement

def creative_achievement():
    b = Builder()
    b.shape("Large circle", "ellipse", W - 310, -130, 500, 500, fill="#15305E")
    b.shape("Gold ring", "ellipse", W - 270, -90, 420, 420, stroke=GOLD, stroke_width=1)
    b.shape("Glow circle", "ellipse", W - 240, H - 190, 380, 380, fill=GOLD, opacity=0.12)
    b.shape("Lower band", "polygon", 0, H - 120, W, 120, fill="#091833", points=[[0, 0.55], [1, 0], [1, 1], [0, 1]])
    b.shape("Emblem disc", "ellipse", 54, 42, 66, 66, fill="#FFFFFF")
    b.image("College emblem", "asset:college-logo", 60, 48, 54, 54)
    b.shape("SLTC disc", "ellipse", 128, 42, 66, 66, fill="#FFFFFF")
    b.image("SLTC logo (header)", "asset:sltc-logo", 134, 48, 54, 54)
    b.text("College name", COLLEGE, 208, 44, 360, 20, font="inter-bold", size=13, color="#FFFFFF", align="left", min_size=9)
    b.text("College place", PLACE, 208, 64, 360, 14, size=9.5, color="#AFC0DD", align="left")
    b.text("Department", DEPARTMENT, 208, 80, 360, 28, font="inter-semibold", size=10, color=GOLD, align="left",
           valign="top", line_height=1.2, min_size=8)
    b.text("Certificate title", "{{title}}", 56, 138, 500, 84, font="playfair-bold", size=36, color="#FFFFFF", align="left",
           valign="top", line_height=1.05, transform="upper", min_size=18)
    b.text("Program / event", "{{event_name}}", 56, 228, 500, 44, font="inter-semibold", size=16, color=GOLD, align="left",
           valign="top", line_height=1.2, min_size=10)
    b.text("Presented line", "Proudly awarded to", 56, 282, 500, 16, font="inter-medium", size=10, color="#AFC0DD",
           align="left", tracking=0.2, transform="upper")
    b.text("Participant name", "{{recipient_name}}", 56, 300, 520, 72, font="playfair-semibold", size=40, color="#F4D58D",
           align="left", min_size=22, line_height=1.0, role="recipient_name")
    b.shape("Name bar", "rect", 56, 376, 92, 4, fill=GOLD)
    b.text("Description", "{{description}}", 56, 390, 490, 44, size=11.5, color="#DCE4F2", align="left", valign="top",
           line_height=1.4, min_size=8)
    b.text("Dates and achievement", DETAILS, 56, 434, 490, 28, font="inter-semibold", size=10, color="#FFFFFF", align="left",
           valign="top", line_height=1.3, min_size=8)
    b.shape("Medal back", "ellipse", 586, 168, 170, 170, fill=GOLD, group="medal")
    b.shape("Medal rays", "star", 594, 176, 154, 154, fill="#E2B85A", starPoints=18, innerRatio=0.86, group="medal")
    b.shape("Medal face", "ellipse", 611, 193, 120, 120, fill="#FFFFFF", stroke=GOLD, stroke_width=2, group="medal")
    b.image("SLTC logo (medal)", "asset:sltc-logo", 626, 208, 90, 90, group="medal")
    b.shape("Ribbon left", "polygon", 626, 318, 40, 74, fill=GOLD_DARK, points=[[0, 0], [1, 0], [1, 1], [0.5, 0.8], [0, 1]], group="medal")
    b.shape("Ribbon right", "polygon", 676, 318, 40, 74, fill=GOLD, points=[[0, 0], [1, 0], [1, 1], [0.5, 0.8], [0, 1]], group="medal")
    b.signatures(46, 474, 540, 72, font="inter-semibold", nameSize=11.5, color="#FFFFFF", mutedColor="#AFC0DD", lineColor=GOLD)
    b.qr(W - 146, H - 148, 74, cardStroke=GOLD)
    b.text("Certificate ID", ID_LINE, 56, H - 32, 520, 14, font="inter-medium", size=9.5, color="#AFC0DD", align="left",
           min_size=7.5, role="certificate_id")
    return b.doc("creative-achievement", "Creative Achievement", "#0E2247")


DESIGNS = {
    "premium-institutional": ("Premium Institutional", "Elegant academic layout: balanced three-part header, fine gold frames, spacious name.", premium_institutional),
    "modern-editorial": ("Modern Editorial", "Asymmetric: navy side band with the branding, bold left-aligned content.", modern_editorial),
    "heritage-academic": ("Heritage Academic", "Traditional university certificate: ornate band frame, laurels, centred emblem and seal.", heritage_academic),
    "technology-innovation": ("Technology Innovation", "Circuit traces, a node network and a chamfered frame for hackathons and tech events.", technology_innovation),
    "minimal-luxury": ("Minimal Luxury", "Generous whitespace, refined gold ticks and a large fine serif name.", minimal_luxury),
    "creative-achievement": ("Creative Achievement", "Expressive dark navy composition with a medal seal for awards and competitions.", creative_achievement),
}


def design(key):
    label, _description, builder = DESIGNS[key]
    return builder()
