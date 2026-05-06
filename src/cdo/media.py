"""Media preparation: images and PDFs → Ollama-ready base64 strings."""

from __future__ import annotations

import base64
import io
from typing import TYPE_CHECKING

import httpx
from PIL import Image

from cdo.errors import InvalidRequest

if TYPE_CHECKING:
    from cdo.config import MediaConfig
    from cdo.models_types import AnthImageBlock


def prepare_image(block: "AnthImageBlock", cfg: "MediaConfig") -> str:
    """Decode → optionally fetch → resize/convert → base64-encode for Ollama."""
    raw = _read_image_source(block, cfg)
    if len(raw) > cfg.max_image_bytes:
        raise InvalidRequest(
            f"image exceeds {cfg.max_image_bytes} bytes "
            f"(got {len(raw)} bytes); resize before sending"
        )

    img = Image.open(io.BytesIO(raw))
    img = _maybe_resize(img, cfg.max_image_dimension)
    img = _maybe_convert_to_png(img, block.source.media_type if block.source.type == "base64" else None)

    out = io.BytesIO()
    img.save(out, format="PNG" if img.format != "JPEG" else "JPEG")
    return base64.standard_b64encode(out.getvalue()).decode()


def _read_image_source(block: "AnthImageBlock", cfg: "MediaConfig") -> bytes:
    src = block.source
    if src.type == "base64":
        try:
            return base64.standard_b64decode(src.data)
        except (ValueError, TypeError) as e:
            raise InvalidRequest(f"image source base64 decode failed: {e}") from e
    if src.type == "url":
        try:
            with httpx.Client(timeout=cfg.fetch_url_timeout) as client:
                resp = client.get(src.url, follow_redirects=True)
        except httpx.TransportError as e:
            raise InvalidRequest(f"image fetch failed: {e}") from e
        if resp.status_code != 200:
            raise InvalidRequest(
                f"image fetch returned {resp.status_code} for {src.url}"
            )
        return resp.content
    raise InvalidRequest(f"unknown image source type: {src.type!r}")


def _maybe_resize(img: Image.Image, max_dim: int) -> Image.Image:
    longest = max(img.size)
    if longest <= max_dim:
        return img
    ratio = max_dim / longest
    new_size = (int(img.size[0] * ratio), int(img.size[1] * ratio))
    return img.resize(new_size, Image.Resampling.LANCZOS)


def _maybe_convert_to_png(img: Image.Image, media_type: str | None) -> Image.Image:
    """Convert WebP/GIF/etc. to PNG. Pass JPEG and PNG through unchanged."""
    src_format = (img.format or "").upper()
    target_format = "PNG"
    if src_format == "JPEG":
        target_format = "JPEG"
    if src_format != target_format:
        img = img.convert("RGB" if target_format == "JPEG" else "RGBA")
        img.format = target_format
    return img
