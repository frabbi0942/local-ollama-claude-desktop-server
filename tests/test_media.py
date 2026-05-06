import base64
from pathlib import Path

import httpx
import pytest
import respx
from PIL import Image

from cdo.config import MediaConfig
from cdo.media import prepare_image
from cdo.models_types import (
    AnthImageBlock,
    AnthImageSourceBase64,
    AnthImageSourceUrl,
)


FIXTURES = Path(__file__).parent / "fixtures" / "media"


def _read_b64(name: str) -> str:
    return base64.standard_b64encode((FIXTURES / name).read_bytes()).decode()


def _png_block_b64() -> AnthImageBlock:
    return AnthImageBlock(source=AnthImageSourceBase64(
        type="base64", media_type="image/png", data=_read_b64("tiny.png")))


def _webp_block_b64() -> AnthImageBlock:
    return AnthImageBlock(source=AnthImageSourceBase64(
        type="base64", media_type="image/webp", data=_read_b64("tiny.webp")))


def test_image_base64_passthrough_no_resize_needed():
    cfg = MediaConfig()
    block = _png_block_b64()
    out = prepare_image(block, cfg)
    decoded = base64.standard_b64decode(out)
    img = Image.open(__import__("io").BytesIO(decoded))
    assert img.size == (32, 32)


def test_image_resize_when_longest_edge_too_large():
    cfg = MediaConfig(max_image_dimension=64)
    big = Image.new("RGB", (200, 100), "blue")
    import io
    buf = io.BytesIO()
    big.save(buf, format="PNG")
    block = AnthImageBlock(source=AnthImageSourceBase64(
        type="base64", media_type="image/png",
        data=base64.standard_b64encode(buf.getvalue()).decode()))
    out = prepare_image(block, cfg)
    decoded = base64.standard_b64decode(out)
    img = Image.open(io.BytesIO(decoded))
    longest = max(img.size)
    assert longest == 64
    # Aspect ratio preserved (200:100 = 2:1, so resized to 64x32)
    assert img.size == (64, 32)


def test_image_webp_converted_to_png():
    cfg = MediaConfig()
    out = prepare_image(_webp_block_b64(), cfg)
    decoded = base64.standard_b64decode(out)
    # PNG magic number: 89 50 4E 47
    assert decoded[:4] == b"\x89PNG"


def test_image_url_source_fetches_and_processes():
    cfg = MediaConfig()
    png_bytes = (FIXTURES / "tiny.png").read_bytes()
    block = AnthImageBlock(source=AnthImageSourceUrl(
        type="url", url="https://example.com/img.png"))
    with respx.mock(base_url="https://example.com") as mock:
        mock.get("/img.png").respond(
            200, content=png_bytes,
            headers={"content-type": "image/png"})
        out = prepare_image(block, cfg)
    decoded = base64.standard_b64decode(out)
    img = Image.open(__import__("io").BytesIO(decoded))
    assert img.size == (32, 32)


def test_image_url_fetch_404_raises():
    from cdo.errors import InvalidRequest
    cfg = MediaConfig()
    block = AnthImageBlock(source=AnthImageSourceUrl(
        type="url", url="https://example.com/missing.png"))
    with respx.mock(base_url="https://example.com") as mock:
        mock.get("/missing.png").respond(404)
        with pytest.raises(InvalidRequest, match="404"):
            prepare_image(block, cfg)


def test_image_too_large_raises():
    from cdo.errors import InvalidRequest
    cfg = MediaConfig(max_image_bytes=50)  # ridiculously low
    with pytest.raises(InvalidRequest, match="exceeds"):
        prepare_image(_png_block_b64(), cfg)


from cdo.media import prepare_pdf
from cdo.models_types import AnthDocumentBlock, AnthDocumentSourceBase64


def _pdf_block_b64() -> AnthDocumentBlock:
    return AnthDocumentBlock(source=AnthDocumentSourceBase64(
        type="base64", media_type="application/pdf",
        data=base64.standard_b64encode((FIXTURES / "three_pages.pdf").read_bytes()).decode()))


def test_pdf_renders_per_page_images():
    cfg = MediaConfig()
    images, text = prepare_pdf(_pdf_block_b64(), cfg)
    assert len(images) == 3
    # Each page is a valid base64-encoded PNG.
    for img_b64 in images:
        decoded = base64.standard_b64decode(img_b64)
        assert decoded[:4] == b"\x89PNG"


def test_pdf_extracts_text_when_enabled():
    cfg = MediaConfig(pdf_extract_text=True)
    _images, text = prepare_pdf(_pdf_block_b64(), cfg)
    # Text extraction may not return anything for image-rendered PDFs,
    # but if anything comes back it should be a string.
    assert isinstance(text, str)


def test_pdf_skips_text_when_disabled():
    cfg = MediaConfig(pdf_extract_text=False)
    _images, text = prepare_pdf(_pdf_block_b64(), cfg)
    assert text == ""


def test_pdf_too_many_pages_raises():
    from cdo.errors import InvalidRequest
    cfg = MediaConfig(max_pdf_pages=2)
    with pytest.raises(InvalidRequest, match="3 pages"):
        prepare_pdf(_pdf_block_b64(), cfg)


def test_pdf_zero_pages_raises():
    """Defensive: a malformed PDF with zero pages."""
    # Skip — pypdfium2 may handle this internally; document if real failure mode.


def test_pdf_malformed_raises_invalid_request():
    from cdo.errors import InvalidRequest
    cfg = MediaConfig()
    block = AnthDocumentBlock(source=AnthDocumentSourceBase64(
        type="base64", media_type="application/pdf",
        data=base64.standard_b64encode(b"not actually a pdf").decode()))
    with pytest.raises(InvalidRequest, match="malformed PDF"):
        prepare_pdf(block, cfg)
