#!/usr/bin/env python3
"""Generate assets/og-cover.png (1200x630) for TripGrid.

Uses the Noto Sans KR / Noto Serif KR fonts shipped in /workspace/fonts when present,
otherwise falls back to DejaVu fonts. Pure Pillow, no network.
"""
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "assets" / "og-cover.png"
FONT_DIR = Path("/workspace/fonts")

NAVY = "#0b1f3a"
NAVY_2 = "#122b4f"
COBALT = "#3b82f6"
TEAL = "#2dd4bf"
PAPER = "#f7f5f0"


def font(size, weight=700, serif=False):
    if serif:
        cands = [FONT_DIR / f"NotoSerifKR-{weight}.ttf", FONT_DIR / "NotoSerifKR-700.ttf"]
    else:
        cands = [FONT_DIR / f"NotoSansKR-{weight}.ttf", FONT_DIR / "NotoSansKR-700.ttf"]
    cands += [
        Path("/usr/share/fonts/pickle-hwp/NotoSerifCJKkr-Regular.otf" if serif else "/usr/share/fonts/pickle-hwp/NotoSansCJKkr-Regular.otf"),
        Path("/workspace/.fonts/DejaVuSerif-Bold.ttf" if serif else "/workspace/.fonts/DejaVuSans-Bold.ttf"),
    ]
    for c in cands:
        if c.exists():
            try:
                return ImageFont.truetype(str(c), size)
            except Exception:
                continue
    return ImageFont.load_default()


def main():
    W, H = 1200, 630
    img = Image.new("RGB", (W, H), NAVY)
    d = ImageDraw.Draw(img)

    # subtle vertical gradient
    for y in range(H):
        t = y / H
        r = int(11 + (18 - 11) * t)
        g = int(31 + (43 - 31) * t)
        b = int(58 + (79 - 58) * t)
        d.line([(0, y), (W, y)], fill=(r, g, b))

    # faint grid
    for x in range(0, W, 60):
        d.line([(x, 0), (x, H)], fill=(255, 255, 255, 10), width=1)
    for y in range(0, H, 60):
        d.line([(0, y), (W, y)], fill=(255, 255, 255, 10), width=1)

    # grid mark (brand)
    d.rounded_rectangle([80, 78, 152, 150], radius=18, fill=NAVY_2, outline=(255, 255, 255, 40), width=2)
    d.rounded_rectangle([90, 88, 114, 112], radius=5, fill=COBALT)
    d.rounded_rectangle([118, 88, 142, 112], radius=5, fill=(255, 255, 255))
    d.rounded_rectangle([90, 116, 114, 140], radius=5, fill=(255, 255, 255))
    d.rounded_rectangle([118, 116, 142, 140], radius=5, fill=TEAL)

    d.text((176, 88), "TripGrid", font=font(54, 800), fill="#ffffff")
    d.text((176, 128), "Seoul (EN) · Tokyo (한국어)", font=font(26, 500), fill="#9fb4d4")

    # headline
    d.text((80, 216), "Two cities.", font=font(104, 900, serif=True), fill="#ffffff")
    d.text((80, 330), "Zero fake ratings.", font=font(104, 900, serif=True), fill="#ffffff")

    # accent bar
    d.rounded_rectangle([82, 466, 262, 474], radius=4, fill=COBALT)
    d.rounded_rectangle([270, 466, 330, 474], radius=4, fill=TEAL)

    d.text((82, 500), "Honest travel comparisons, price bands and day-by-day plans", font=font(30, 500), fill="#c9d6ea")
    d.text((82, 542), "for first-time visitors to Seoul and Tokyo.", font=font(30, 500), fill="#c9d6ea")

    # 8-area chip row
    labels = ["01 Overview", "02 Stay", "03 Hotels", "04 Transit", "05 Tours", "06 eSIM", "07 Itinerary", "08 Pre-trip"]
    x = 720
    y = 470
    for i, lab in enumerate(labels[:4]):
        w = d.textlength(lab, font=font(20, 600)) + 28
        d.rounded_rectangle([x, y + i * 36, x + 190, y + i * 36 + 28], radius=14, fill=(255, 255, 255, 18), outline=(255, 255, 255, 45))
        d.text((x + 14, y + i * 36 + 3), lab, font=font(19, 600), fill="#dfe8f5")

    OUT.parent.mkdir(parents=True, exist_ok=True)
    img.save(OUT, "PNG", optimize=True)
    print("wrote", OUT, OUT.stat().st_size, "bytes")


if __name__ == "__main__":
    main()
