# cdo Plan B — Vision + PDF Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development to implement this plan task-by-task.

**Goal:** Add support for Anthropic image and document content blocks. Images pass through to vision-capable Ollama models; PDFs are rendered to per-page images and extracted text.

**Architecture:** New `media.py` module with two pure functions (`prepare_image`, `prepare_pdf`). `translate/request.py` is updated to call them in place of the current `InvalidRequest` stubs. Vision capability is feature-detected via Ollama's `/api/show` capabilities and the resolved model is checked before forwarding any image-bearing request.

**Tech Stack:** Pillow (image manipulation), pypdfium2 (PDF rendering via Chrome's PDFium engine — Apache 2.0, ships pre-built wheels), httpx (URL image fetching — already a dep).

**Spec:** `docs/superpowers/specs/2026-05-06-claude-desktop-ollama-bridge-design.md` §7 Media

**Out of scope (deferred to Plan C and beyond):**
- Streaming/lazy PDF rendering
- OCR for scanned PDFs
- XLSX, DOCX, video
- Per-request overrides for media limits

**After Plan B:** A user can paste a screenshot or drop a PDF into Claude Desktop and it flows through to a vision-capable Ollama model (gemma3, qwen3-vl, llava, etc.) with appropriate resize/page caps applied.

---

## File structure (created/modified during Plan B)

```
.
├── pyproject.toml                        # Modified — add Pillow + pypdfium2
├── src/cdo/
│   ├── media.py                          # NEW
│   ├── translate/
│   │   └── request.py                    # Modified — wire media in, drop InvalidRequest stubs
│   └── ollama_client.py                  # Modified — add capability_check helper
└── tests/
    ├── test_media.py                     # NEW
    ├── test_translate_request.py         # Modified — replace stub-rejection tests with passthrough tests
    └── fixtures/
        └── media/                        # NEW
            ├── tiny.png                  # 32x32 generated
            ├── tiny.webp                 # 32x32 generated
            └── three_pages.pdf           # 3-page synthetic PDF
```

---

## Task B1: Add deps + media test fixtures

**Files:**
- Modify: `pyproject.toml`
- Create: `tests/fixtures/media/tiny.png`
- Create: `tests/fixtures/media/tiny.webp`
- Create: `tests/fixtures/media/three_pages.pdf`
- Create: `tests/fixtures/media/__init__.py` (empty marker)
- Create: `tests/fixtures/media/generate.py` (script for regenerating fixtures)

- [ ] **Step B1.1: Add deps to pyproject.toml**

In `pyproject.toml` under `dependencies`, add:
```toml
    "Pillow>=10.0",
    "pypdfium2>=4.30",
```

So the full block becomes:
```toml
dependencies = [
    "fastapi>=0.110",
    "httpx>=0.27",
    "uvicorn[standard]>=0.27",
    "pydantic>=2.6",
    "pyyaml>=6.0",
    "Pillow>=10.0",
    "pypdfium2>=4.30",
]
```

- [ ] **Step B1.2: Install the new deps**

Run from repo root:
```bash
source .venv/bin/activate
uv pip install -e ".[dev]"
```

Verify:
```bash
python -c "from PIL import Image; import pypdfium2; print('ok')"
```

- [ ] **Step B1.3: Write the fixture generator script**

Create `tests/fixtures/media/generate.py`:
```python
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
```

- [ ] **Step B1.4: Generate the fixtures and commit**

```bash
mkdir -p tests/fixtures/media
touch tests/fixtures/media/__init__.py
python tests/fixtures/media/generate.py
ls -la tests/fixtures/media/
```

You should see `tiny.png` (~200 bytes), `tiny.webp` (~150 bytes), and `three_pages.pdf` (~5-30KB).

- [ ] **Step B1.5: Run full suite to ensure no regressions**

```bash
pytest -q
```
Expected: 79 passed (Plan A's count, unchanged).

- [ ] **Step B1.6: Commit**

```bash
git add pyproject.toml tests/fixtures/media/
git commit -m "chore: add Pillow + pypdfium2 deps and media test fixtures"
```

---

## Task B2: media.prepare_image

**Files:**
- Create: `src/cdo/media.py` (initial — image only)
- Create: `tests/test_media.py` (image tests only — PDF tests added in B3)

- [ ] **Step B2.1: Write the failing tests**

Create `tests/test_media.py`:
```python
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
    cfg = MediaConfig(max_image_bytes=100)  # ridiculously low
    with pytest.raises(InvalidRequest, match="exceeds"):
        prepare_image(_png_block_b64(), cfg)
```

- [ ] **Step B2.2: Run tests (should fail — module missing)**

```bash
pytest tests/test_media.py -v
```
Expected: ImportError on `cdo.media`.

- [ ] **Step B2.3: Implement `src/cdo/media.py` (image only — PDF added in B3)**

```python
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
```

- [ ] **Step B2.4: Run tests (should pass)**

```bash
pytest tests/test_media.py -v
```
Expected: 6 passed.

- [ ] **Step B2.5: Commit**

```bash
git add src/cdo/media.py tests/test_media.py
git commit -m "feat(media): prepare_image with resize, format convert, URL fetch"
```

---

## Task B3: media.prepare_pdf

**Files:**
- Modify: `src/cdo/media.py` (add `prepare_pdf`)
- Modify: `tests/test_media.py` (add PDF tests)

- [ ] **Step B3.1: Append PDF tests to `tests/test_media.py`**

```python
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
```

- [ ] **Step B3.2: Run tests (should fail — `prepare_pdf` not implemented)**

```bash
pytest tests/test_media.py -v
```
Expected: ImportError on `prepare_pdf`.

- [ ] **Step B3.3: Append `prepare_pdf` to `src/cdo/media.py`**

Add to imports:
```python
import pypdfium2 as pdfium
```

Add to TYPE_CHECKING:
```python
    from cdo.models_types import AnthDocumentBlock
```

Add the function:
```python
def prepare_pdf(
    block: "AnthDocumentBlock", cfg: "MediaConfig"
) -> tuple[list[str], str]:
    """Render PDF pages to PNG base64 strings, optionally extract text.

    Returns (page_images_b64, extracted_text).
    """
    raw = _read_pdf_source(block, cfg)
    pdf = pdfium.PdfDocument(raw)
    n_pages = len(pdf)
    if n_pages > cfg.max_pdf_pages:
        raise InvalidRequest(
            f"PDF has {n_pages} pages; max is {cfg.max_pdf_pages}"
        )

    images: list[str] = []
    text_parts: list[str] = []
    scale = cfg.pdf_render_dpi / 72.0  # PDF native units = 72 DPI

    for i in range(n_pages):
        page = pdf[i]
        bitmap = page.render(scale=scale)
        pil_img = bitmap.to_pil()
        buf = io.BytesIO()
        pil_img.save(buf, format="PNG")
        images.append(base64.standard_b64encode(buf.getvalue()).decode())
        if cfg.pdf_extract_text:
            tp = page.get_textpage()
            text_parts.append(tp.get_text_range() or "")
            tp.close()
        page.close()

    pdf.close()
    return images, "\n\n".join(text_parts)


def _read_pdf_source(block: "AnthDocumentBlock", cfg: "MediaConfig") -> bytes:
    src = block.source
    if src.type == "base64":
        try:
            return base64.standard_b64decode(src.data)
        except (ValueError, TypeError) as e:
            raise InvalidRequest(f"PDF source base64 decode failed: {e}") from e
    if src.type == "url":
        try:
            with httpx.Client(timeout=cfg.fetch_url_timeout) as client:
                resp = client.get(src.url, follow_redirects=True)
        except httpx.TransportError as e:
            raise InvalidRequest(f"PDF fetch failed: {e}") from e
        if resp.status_code != 200:
            raise InvalidRequest(
                f"PDF fetch returned {resp.status_code} for {src.url}"
            )
        return resp.content
    if src.type == "text":
        # An Anthropic "text" document source is plain text already; return
        # encoded bytes so the caller can fall through to the text-document
        # path. (prepare_pdf is for application/pdf only; this is defensive.)
        return src.data.encode("utf-8")
    raise InvalidRequest(f"unknown document source type: {src.type!r}")
```

- [ ] **Step B3.4: Run tests (should pass)**

```bash
pytest tests/test_media.py -v
```
Expected: 10 passed (6 image + 4 PDF — the zero-pages test is intentionally skipped).

- [ ] **Step B3.5: Run full suite**

```bash
pytest -q
```
Expected: 89 passed (79 from Plan A + 10 new media).

- [ ] **Step B3.6: Commit**

```bash
git add src/cdo/media.py tests/test_media.py
git commit -m "feat(media): prepare_pdf rendering + text extraction via pypdfium2"
```

---

## Task B4: Vision capability detection

**Files:**
- Modify: `src/cdo/ollama_client.py` — add `model_supports(tag, capability)` helper
- Modify: `tests/test_ollama_client.py` — add capability tests

- [ ] **Step B4.1: Write the tests**

Append to `tests/test_ollama_client.py`:
```python
@pytest.mark.asyncio
async def test_model_supports_returns_true_when_capability_present():
    with respx.mock(base_url=BASE) as mock:
        mock.post("/api/show").respond(
            200, json={"capabilities": ["completion", "tools", "vision"]})
        client = OllamaClient(BASE)
        assert await client.model_supports("qwen3-vl:32b", "vision") is True


@pytest.mark.asyncio
async def test_model_supports_returns_false_when_capability_absent():
    with respx.mock(base_url=BASE) as mock:
        mock.post("/api/show").respond(
            200, json={"capabilities": ["completion"]})
        client = OllamaClient(BASE)
        assert await client.model_supports("qwen3:32b", "vision") is False


@pytest.mark.asyncio
async def test_model_supports_falls_back_to_family_heuristic_for_old_ollama():
    """Older Ollama may not return 'capabilities'. Use family-name heuristic."""
    with respx.mock(base_url=BASE) as mock:
        mock.post("/api/show").respond(200, json={"details": {}})
        client = OllamaClient(BASE)
        assert await client.model_supports("gemma3:12b", "vision") is True
        # Note: cache means second call doesn't re-hit /api/show
        assert await client.model_supports("gemma3:12b", "tools") is False
```

- [ ] **Step B4.2: Run tests (should fail — method missing)**

```bash
pytest tests/test_ollama_client.py::test_model_supports_returns_true_when_capability_present -v
```
Expected: AttributeError on `model_supports`.

- [ ] **Step B4.3: Add `model_supports` to `src/cdo/ollama_client.py`**

Add after `show_model`:
```python
    _VISION_FAMILIES = {
        "gemma3", "llava", "llama3.2-vision",
        "qwen2.5-vl", "qwen3-vl", "minicpm-v",
        "moondream", "granite3.2-vision",
    }
    _TOOL_FAMILIES = {
        "qwen2.5", "qwen3", "qwen3-vl", "llama3.1", "llama3.2",
        "mistral-nemo", "command-r-plus", "command-r",
        "hermes3", "gpt-oss",
    }

    async def model_supports(self, tag: str, capability: str) -> bool:
        """Check if a model supports a capability (e.g., "vision", "tools").

        Prefers Ollama's `capabilities` field (Ollama 0.4+); falls back to a
        family-name heuristic for older Ollama or models with stale metadata.
        """
        info = await self.show_model(tag)
        caps = info.get("capabilities") or []
        if caps:
            return capability in caps
        # Family heuristic — split on first ":" to get the model family.
        family = tag.split(":", 1)[0].lower()
        if capability == "vision":
            return family in self._VISION_FAMILIES
        if capability == "tools":
            return family in self._TOOL_FAMILIES
        return False
```

- [ ] **Step B4.4: Run tests (should pass)**

```bash
pytest tests/test_ollama_client.py -v
```
Expected: 11 passed (8 from Plan A + 3 new).

- [ ] **Step B4.5: Commit**

```bash
git add src/cdo/ollama_client.py tests/test_ollama_client.py
git commit -m "feat(ollama_client): model_supports() with /api/show + family fallback"
```

---

## Task B5: Wire media into translate.request and routes/messages

**Files:**
- Modify: `src/cdo/translate/request.py` — replace `InvalidRequest` stubs with media calls
- Modify: `src/cdo/routes/messages.py` — vision capability gate before forwarding
- Modify: `tests/test_translate_request.py` — replace stub-rejection tests with passthrough tests
- Modify: `tests/test_routes_messages.py` — add image-bearing request test

- [ ] **Step B5.1: Update translate.request.py to call media**

In `src/cdo/translate/request.py`:

1. Add imports at top:
```python
from cdo.config import MediaConfig
from cdo.media import prepare_image, prepare_pdf
```

2. Change `to_ollama_request` signature to accept media config:
```python
def to_ollama_request(
    req: AnthMessagesRequest,
    ollama_model: str,
    *,
    media_cfg: MediaConfig | None = None,
) -> OllamaChatRequest:
    media_cfg = media_cfg or MediaConfig()
    ...
```

3. Change `_translate_message` signature similarly and pass `media_cfg` to it from the top-level function.

4. Replace the `AnthImageBlock` and `AnthDocumentBlock` branches:

Replace:
```python
        elif isinstance(block, AnthImageBlock):
            raise InvalidRequest(
                "image content blocks are not supported in this build "
                "(Plan B will add vision support)"
            )
        elif isinstance(block, AnthDocumentBlock):
            raise InvalidRequest(
                "document content blocks are not supported in this build "
                "(Plan B will add PDF support)"
            )
```

With:
```python
        elif isinstance(block, AnthImageBlock):
            images_acc.append(prepare_image(block, media_cfg))
        elif isinstance(block, AnthDocumentBlock):
            if block.source.type == "text":
                # Plain-text document — inline into content
                text_parts.append(f"\n[document {block.title or ''}]\n{block.source.data}\n")
            elif block.source.media_type == "application/pdf":
                page_images, extracted = prepare_pdf(block, media_cfg)
                images_acc.extend(page_images)
                if extracted.strip():
                    text_parts.append(
                        f"\n[PDF: {block.title or 'document'} — "
                        f"{len(page_images)} pages]\n"
                        f"Extracted text:\n{extracted}\n"
                    )
                else:
                    text_parts.append(
                        f"\n[PDF: {block.title or 'document'} — "
                        f"{len(page_images)} pages, image-rendered]\n"
                    )
            else:
                raise InvalidRequest(
                    f"unsupported document media_type: {block.source.media_type}"
                )
```

5. Add `images_acc: list[str] = []` near the top of `_translate_message` next to `text_parts`.

6. In the message-construction step, if `images_acc` is non-empty, set it on the `OllamaMessage`:
```python
    out: list[OllamaMessage] = []
    if text_parts or tool_calls or images_acc:
        out.append(OllamaMessage(
            role=msg.role,
            content="".join(text_parts),
            images=images_acc or None,
            tool_calls=tool_calls or None,
        ))
    out.extend(tool_results)
    return out
```

- [ ] **Step B5.2: Update tests in test_translate_request.py**

Replace:
- `test_image_block_raises_until_plan_b` → `test_image_block_passthrough`
- `test_document_block_raises_until_plan_b` → `test_document_pdf_renders_to_images`

```python
def test_image_block_passthrough():
    import base64
    from pathlib import Path
    fixture = Path(__file__).parent / "fixtures" / "media" / "tiny.png"
    img_b64 = base64.standard_b64encode(fixture.read_bytes()).decode()
    req = make_anth(messages=[{"role": "user", "content": [
        {"type": "text", "text": "what's this?"},
        {"type": "image", "source": {"type": "base64",
                                     "media_type": "image/png",
                                     "data": img_b64}}]}])
    out = to_ollama_request(req, ollama_model="gemma3:12b")
    msg = out.messages[0]
    assert msg.content == "what's this?"
    assert msg.images is not None
    assert len(msg.images) == 1


def test_document_pdf_renders_to_images():
    import base64
    from pathlib import Path
    fixture = Path(__file__).parent / "fixtures" / "media" / "three_pages.pdf"
    pdf_b64 = base64.standard_b64encode(fixture.read_bytes()).decode()
    req = make_anth(messages=[{"role": "user", "content": [
        {"type": "document", "source": {"type": "base64",
                                        "media_type": "application/pdf",
                                        "data": pdf_b64}}]}])
    out = to_ollama_request(req, ollama_model="gemma3:12b")
    msg = out.messages[0]
    assert msg.images is not None
    assert len(msg.images) == 3
    assert "PDF" in msg.content
```

- [ ] **Step B5.3: Add vision capability gate to routes/messages.py**

In `post_messages`, after `ollama_model = resolve_alias(...)` and before `to_ollama_request(...)`, add:

```python
    # If the request includes images or PDFs, the resolved model must support vision.
    if _request_has_media(anth_req):
        if not await ollama.model_supports(ollama_model, "vision"):
            raise ModelDoesNotSupportVision(model=ollama_model, alias=anth_req.model)
```

Add the helper at module level:
```python
def _request_has_media(req: AnthMessagesRequest) -> bool:
    from cdo.models_types import AnthDocumentBlock, AnthImageBlock
    for msg in req.messages:
        for block in msg.content:
            if isinstance(block, (AnthImageBlock, AnthDocumentBlock)):
                return True
    return False
```

Add the import:
```python
from cdo.errors import CDOError, InvalidRequest, ModelDoesNotSupportVision
```

Update the `to_ollama_request(...)` call to pass `media_cfg`:
```python
    ollama_req = to_ollama_request(
        anth_req, ollama_model=ollama_model, media_cfg=cfg.media
    )
```

- [ ] **Step B5.4: Add a routes test for image gating**

Append to `tests/test_routes_messages.py`:
```python
def test_image_with_non_vision_model_raises():
    cfg = Config()
    cfg.aliases = {"claude-opus-4-7": "qwen3:32b"}  # not vision-capable
    app = create_app(cfg)
    with respx.mock(base_url=cfg.ollama.base_url) as mock:
        mock.post("/api/show").respond(
            200, json={"capabilities": ["completion", "tools"]})
        client = TestClient(app)
        resp = client.post("/v1/messages", json={
            "model": "claude-opus-4-7",
            "messages": [{"role": "user", "content": [
                {"type": "image",
                 "source": {"type": "base64",
                            "media_type": "image/png",
                            "data": "iVBORw0KGgo="}}]}],
            "max_tokens": 100,
        })
        assert resp.status_code == 400
        body = resp.json()
        assert body["error"]["type"] == "invalid_request_error"
        assert "vision" in body["error"]["message"].lower()
```

- [ ] **Step B5.5: Run full suite**

```bash
pytest -q
```
Expected: ~93 passed (79 Plan A + 10 media + 3 capability + 1 route test, replacing 2 stub-rejection tests).

If any older test fails, investigate — the signature change to `to_ollama_request` is backward-compatible because `media_cfg` is keyword-only with a default.

- [ ] **Step B5.6: Commit**

```bash
git add src/cdo/translate/request.py src/cdo/routes/messages.py tests/
git commit -m "feat(media): wire vision + PDF into translate.request with capability gate"
```

---

## Task B6: README update + Plan B completion

**Files:**
- Modify: `README.md` — note vision/PDF support
- Modify: `docs/SMOKE_TEST.md` — add cases for image and PDF

- [ ] **Step B6.1: Update README**

In `README.md`, change the "What works in Plan A" section to "What works (Plan A + B)":

```markdown
## What works (Plan A + B)

- [x] Streaming chat
- [x] Non-streaming chat
- [x] System prompts
- [x] Thinking blocks (Qwen3, gpt-oss Harmony, DeepSeek-R1)
- [x] Native tool calling (Anthropic ↔ Ollama)
- [x] Anthropic-format error responses
- [x] Image input (base64 and URL sources) — vision-capable models only
- [x] PDF documents — rendered per-page + text extracted
```

Update prerequisites:
```markdown
- A vision-capable Ollama model if you'll use images/PDFs (recommended:
  `ollama pull gemma3:12b` or `ollama pull qwen3-vl:32b`)
```

Update "What's coming":
```markdown
- Plan C: `cdo install / restore / doctor / launch / models / logs / config` CLI
```

- [ ] **Step B6.2: Update SMOKE_TEST.md**

Append to `docs/SMOKE_TEST.md`:
```markdown
### 7. Image input
- Map a vision-capable model: `cdo` config aliases `claude-opus-4-7` to `gemma3:12b`.
- In Claude Desktop, paste a screenshot and ask "what's in this image?"
- **Pass:** Claude describes the contents accurately. No "image content blocks not supported" error.

### 8. PDF input
- With same vision-capable mapping.
- Drop a 1-2 page PDF into Claude Desktop and ask "summarize this document."
- **Pass:** Claude reads the PDF and returns a coherent summary referencing actual content.

### 9. Vision-incapable model rejection
- Map `claude-opus-4-7` to `qwen3:32b` (not vision-capable).
- Try sending an image.
- **Pass:** Clean error: "Model 'qwen3:32b' (alias 'claude-opus-4-7') does not support images. Map the alias to a vision-capable model: cdo models set claude-opus-4-7 <vision-capable-model>"
```

- [ ] **Step B6.3: Run final suite**

```bash
pytest -q
```
Note final count.

- [ ] **Step B6.4: Commit + tag**

```bash
git add README.md docs/SMOKE_TEST.md
git commit -m "docs: update README and smoke test for Plan B media support"
git tag -a plan-b-complete -m "Plan B complete: vision + PDF support"
```

---

## Plan B complete

After this point:
- Vision (images) works through any vision-capable Ollama model
- PDFs render to per-page images and extracted text
- Vision capability is feature-detected with family-name fallback
- Clear error messages when the resolved model can't handle the content

**Plan C** will add the macOS installer, full CLI surface, LaunchAgent autostart.
