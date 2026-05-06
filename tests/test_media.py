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
