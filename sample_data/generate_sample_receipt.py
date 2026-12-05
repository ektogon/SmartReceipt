"""Generate a synthetic receipt image from sample_receipt.txt.

Usage:
    python sample_data/generate_sample_receipt.py

The image is intentionally simple: white paper, black monospaced text.
It is useful for checking the OCR pipeline, not for benchmarking OCR quality.
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
TEXT_PATH = HERE / "sample_receipt.txt"
OUTPUT_PATH = HERE / "sample_receipt.png"

WIDTH = 720
PADDING = 48
LINE_HEIGHT = 34
FONT_SIZE = 24


def _load_font() -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = [
        "C:/Windows/Fonts/consola.ttf",
        "C:/Windows/Fonts/arial.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
        "/System/Library/Fonts/Menlo.ttc",
    ]
    for candidate in candidates:
        try:
            return ImageFont.truetype(candidate, FONT_SIZE)
        except OSError:
            continue
    return ImageFont.load_default()


def main() -> None:
    text = TEXT_PATH.read_text(encoding="utf-8")
    lines = text.splitlines()
    height = PADDING * 2 + LINE_HEIGHT * max(len(lines), 1)
    image = Image.new("RGB", (WIDTH, height), "white")
    draw = ImageDraw.Draw(image)
    font = _load_font()

    y = PADDING
    for line in lines:
        draw.text((PADDING, y), line, fill="black", font=font)
        y += LINE_HEIGHT

    image.save(OUTPUT_PATH, format="PNG", optimize=True)
    print(f"Saved {OUTPUT_PATH} ({WIDTH}x{height})")


if __name__ == "__main__":
    main()
