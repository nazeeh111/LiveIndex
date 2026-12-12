"""Generate the fictional field manual. Each PDF page is intentionally a single scan."""

import itertools
from io import BytesIO
from math import sin
from pathlib import Path

import pypdfium2
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen.canvas import Canvas

ROOT = Path(__file__).resolve().parents[1] / "liveindex" / "sample"
W, H = 540, 686
INK = "#132F37"
GREEN = "#0B6C6C"
GRAY = "#425C60"
RULE = "#B1C4BE"


def plate(n):
    data = BytesIO()
    c = Canvas(data, pagesize=(W, H), invariant=True)

    def rect(x, y, w, h, color):
        c.setFillColor(color)
        c.rect(x, H - y - h, w, h, fill=1, stroke=0)

    def label(x, y, s, size=11, face="Helvetica", color=INK):
        c.setFillColor(color)
        c.setFont(face, size)
        c.drawString(x, H - y, s)

    def line(x, y, x2, y2, color=RULE, width=1):
        c.setStrokeColor(color)
        c.setLineWidth(width)
        c.line(x, H - y, x2, H - y2)

    rect(0, 0, W, H, "#FAF9F2")
    for i, h in enumerate([7, 12, 16, 9, 4, 11]):
        rect(32 + i * 4, 45 - h, 2.5, h, GREEN)
    label(70, 43, "TIDEWATCH   /   FIELD NOTES", 10, "Helvetica-Bold", GREEN)
    label(396, 43, "NORTH PIER   /   08", 10, "Helvetica-Bold", GREEN)
    line(32, 58, 508, 58, INK)
    label(32, 115, "Gauge calibration" if n == 1 else "Clock drift", 39, "Times-Bold")
    label(
        33,
        143,
        "Reference gauge and sensor offset"
        if n == 1
        else "Logger time against the harbor reference",
        14,
        "Helvetica",
        GRAY,
    )
    rect(32, 174, 476, 218, "#DFEBE5")
    label(
        53,
        202,
        "Water level  /  meters" if n == 1 else "Clock offset  /  seconds",
        11,
        "Helvetica-Bold",
        INK,
    )
    for i in range(5):
        line(82, 228 + i * 28, 484, 228 + i * 28, "#A8BDB7", 0.55)
        label(
            52,
            232 + i * 28,
            str(round(2.4 - i * 0.5, 1)) if n == 1 else str(12 - i * 3),
            9,
            "Helvetica",
            GRAY,
        )
    for i, lbl in enumerate(["00", "04", "08", "12", "16", "20", "24"]):
        x = 82 + 67 * i
        label(x - 5, 362, lbl, 9, "Helvetica", GRAY)
        line(x, 228, x, 340, "#B1C4BE", 0.45)
    points = []
    for i in range(97):
        if n == 1:
            value = 1.3 + 0.77 * sin(i / 7.63) + 0.11 * sin(i / 4.4)
            y = 340 - (value - 0.4) * 56
        else:
            value = 1.2 + i * 0.125 + 0.25 * sin(i / 5.3) if i < 73 else (i - 73) * 0.085 + 0.2
            y = 340 - value * 112 / 12
        points.append((82 + i * 402 / 96, y))
    for left, right in itertools.pairwise(points):
        line(*left, *right, GREEN, 2.6)
    if n == 2:
        line(82, 265.33, 484, 265.33, "#9F5029", 1.2)
        label(87, 257, "Alert threshold", 10, "Helvetica-Bold", "#874021")
        x, y = points[72]
        c.setFillColor(INK)
        c.circle(x, H - y, 4, fill=1, stroke=0)
        label(x + 10, y + 2, "Reset", 10, "Helvetica-Bold")
    label(32, 427, "Open water trial" if n == 1 else "Reference check", 17, "Helvetica-Bold")
    rows = (
        [
            "Compare the pier gauge with the fixed mark at slack water.",
            "The instrument logged 1.36 m at noon. The staff read 1.40 m.",
            "Keep the 0.04 m correction with this sensor only.",
        ]
        if n == 1
        else [
            "Flag the record when the offset exceeds eight seconds.",
            "At 18:00 the station clock was ten seconds ahead.",
            "Resynchronize the logger before exporting the next sample.",
        ]
    )
    for i, row in enumerate(rows):
        label(33, 453 + i * 22, row, 13)
    line(32, 530, 508, 530)
    for i, (first, second) in enumerate(
        [
            ("Station", "NP-04"),
            ("Instrument", "Pier gauge" if n == 1 else "Tidal logger"),
            ("Review", "Complete"),
        ]
    ):
        x = 33 + 161 * i
        label(x, 555, first, 10, "Helvetica", GRAY)
        label(x, 579, second, 14, "Helvetica-Bold")
    line(32, 622, 508, 622, INK)
    label(33, 647, "Coastal observations   /   Demonstration data", 10, "Helvetica", GRAY)
    label(468, 647, f"{n} of 2", 10, "Helvetica-Bold", GRAY)
    c.showPage()
    c.save()
    pdf = pypdfium2.PdfDocument(data.getvalue())
    image = pdf[0].render(scale=2.5).to_pil().convert("RGB")
    pdf.close()
    return image


def main():
    pdf = Canvas(
        str(ROOT / "North pier fieldbook.pdf"), pagesize=(W, H), invariant=True, pageCompression=1
    )
    pdf.setTitle("North pier fieldbook")
    pdf.setAuthor("LiveIndex")
    for i in (1, 2):
        image = plate(i)
        pdf.drawImage(ImageReader(image), 0, 0, width=W, height=H)
        pdf.showPage()
    pdf.save()


if __name__ == "__main__":
    main()
