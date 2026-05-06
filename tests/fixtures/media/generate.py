"""One-off script to regenerate media test fixtures.

Run from repo root: python tests/fixtures/media/generate.py
The committed fixtures should be deterministic — re-running this script
should not produce a diff.
"""
from pathlib import Path

from PIL import Image, ImageDraw

HERE = Path(__file__).parent


def make_tiny_png() -> None:
    img = Image.new("RGB", (32, 32), (200, 50, 50))
    img.save(HERE / "tiny.png", optimize=True)


def make_tiny_webp() -> None:
    img = Image.new("RGB", (32, 32), (50, 200, 50))
    img.save(HERE / "tiny.webp", lossless=True)


def make_three_pages_pdf() -> None:
    # Ensure all Pillow image plugins (including JPEG) are registered.
    # Pillow 12's PdfImagePlugin embeds a JPEG by default and assumes the
    # JPEG save handler is in Image.SAVE; without an explicit init() this
    # raises KeyError("JPEG"). See Pillow PdfImagePlugin._write_image.
    Image.init()
    pages = []
    for i in range(3):
        page = Image.new("RGB", (612, 792), "white")
        d = ImageDraw.Draw(page)
        d.text((50, 50), f"This is page {i + 1} of the synthetic PDF fixture.",
               fill="black")
        d.text((50, 80), f"Used by tests/test_media.py for prepare_pdf coverage.",
               fill="black")
        pages.append(page)
    pages[0].save(HERE / "three_pages.pdf", save_all=True, append_images=pages[1:])


if __name__ == "__main__":
    make_tiny_png()
    make_tiny_webp()
    make_three_pages_pdf()
    print("fixtures regenerated:", list(HERE.glob("*.png")), list(HERE.glob("*.webp")), list(HERE.glob("*.pdf")))
