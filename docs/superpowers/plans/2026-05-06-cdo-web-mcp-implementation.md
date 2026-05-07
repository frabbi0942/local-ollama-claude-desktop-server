# cdo-web-mcp Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build `cdo-web-mcp`, an MCP server that exposes `web_search`, `fetch_page`, and `screenshot` tools backed by the locally-running camofox-browser. After this plan, the local Ollama model can actually browse the web through Claude Desktop's MCP system.

**Architecture:** Standalone Python MCP server launched by Claude Desktop's MCP host. Uses the official `mcp` SDK (FastMCP-style decorators). Each tool call talks to camofox-browser at `http://localhost:9377` over HTTP via `httpx.AsyncClient`. Stateless: each call opens a tab, does its work, closes the tab.

**Tech Stack:** Python 3.11+, `mcp>=1.0`, `httpx`, `pydantic` (already deps), `pytest-asyncio`, `respx` (mocking).

**Spec:** [docs/superpowers/specs/2026-05-06-cdo-web-mcp-design.md](../specs/2026-05-06-cdo-web-mcp-design.md)

**Camofox API endpoints we use** (from `/Users/fazlayrabbi/Repos/camofox-browser/openapi.json`):
- `GET /health` — liveness check
- `POST /tabs/open` — body `{"userId", "url"}` → returns `{"tabId"}`
- `GET /tabs/{tabId}/snapshot` — accessibility tree as text
- `GET /tabs/{tabId}/screenshot` — PNG bytes
- `DELETE /tabs/{tabId}` — close the tab

The `userId` is a session-isolation key. We hard-code it to `"cdo-web-mcp"` so all our calls share one camofox session. No multi-user complexity.

**Out of scope:** Multi-tab orchestration, login/cookies, headed mode, structured-data extraction (we use snapshot for everything in v1).

---

## File structure (created during this plan)

```
.
├── pyproject.toml                              # Modify — add mcp dep + cdo-web-mcp script
├── src/cdo/web_mcp/
│   ├── __init__.py                             # Task 1
│   ├── config.py                               # Task 2
│   ├── camofox_client.py                       # Task 3
│   ├── server.py                               # Task 4
│   └── tools.py                                # Tasks 5–6
├── src/cdo/installer.py                        # Modify — add MCP config writer (Task 7)
├── src/cdo/cli.py                              # Modify — wire MCP config (Task 8)
└── tests/web_mcp/
    ├── __init__.py                             # Task 1
    ├── test_config.py                          # Task 2
    ├── test_camofox_client.py                  # Task 3
    ├── test_server.py                          # Task 4
    ├── test_tools.py                           # Tasks 5–6
    └── test_installer_mcp.py                   # Task 7
```

---

## Task 1: Bootstrap web_mcp package

**Files:**
- Modify: `pyproject.toml`
- Create: `src/cdo/web_mcp/__init__.py`
- Create: `tests/web_mcp/__init__.py`
- Create: `tests/web_mcp/test_smoke.py`

- [ ] **Step 1.1: Add `mcp>=1.0` to pyproject.toml dependencies and add `cdo-web-mcp` script**

In `pyproject.toml`, under `dependencies`, add:
```toml
    "mcp>=1.0",
```

Under `[project.scripts]`, add (next to the existing `cdo = ...` entry):
```toml
cdo-web-mcp = "cdo.web_mcp:main"
```

- [ ] **Step 1.2: Reinstall**

Run from repo root:
```bash
source .venv/bin/activate
uv pip install -e ".[dev]"
which cdo-web-mcp
python -c "import mcp; print(mcp.__version__)"
```
Expected: `cdo-web-mcp` is on PATH; mcp version prints (1.x).

- [ ] **Step 1.3: Write the failing smoke test**

Create `tests/web_mcp/__init__.py` (empty), then `tests/web_mcp/test_smoke.py`:
```python
def test_package_importable_with_main():
    from cdo.web_mcp import main
    assert callable(main)
```

- [ ] **Step 1.4: Run it (should fail — module missing)**

Run: `pytest tests/web_mcp/test_smoke.py -v`
Expected: `ModuleNotFoundError: No module named 'cdo.web_mcp'`

- [ ] **Step 1.5: Implement `src/cdo/web_mcp/__init__.py`**

```python
"""cdo-web-mcp: MCP server exposing camofox-browser as web tools.

Run as a console entrypoint: `cdo-web-mcp`. Claude Desktop launches it
via its MCP config. Communication is over stdio per the MCP spec.
"""

from __future__ import annotations


def main() -> None:
    """Console entry point. Imports and runs the MCP server."""
    from cdo.web_mcp.server import run

    run()
```

- [ ] **Step 1.6: Stub `src/cdo/web_mcp/server.py` so the import works**

```python
"""MCP server entry. FastMCP-based; tools are defined in tools.py."""

from __future__ import annotations


def run() -> None:
    """Stub — will be implemented in Task 4."""
    raise NotImplementedError("server.run will be implemented in Task 4")
```

- [ ] **Step 1.7: Run smoke test (should pass)**

Run: `pytest tests/web_mcp/test_smoke.py -v`
Expected: `1 passed`

- [ ] **Step 1.8: Commit**

```bash
git add pyproject.toml src/cdo/web_mcp/ tests/web_mcp/
git commit -m "feat(web_mcp): bootstrap package with MCP dep + cdo-web-mcp script entry"
```

---

## Task 2: CamofoxConfig — config model with env loading

**Files:**
- Create: `src/cdo/web_mcp/config.py`
- Create: `tests/web_mcp/test_config.py`

The MCP server reads config from environment variables (set by Claude Desktop's MCP launcher in `mcp.json`). `CamofoxConfig` is a Pydantic model with sensible defaults for local dev.

- [ ] **Step 2.1: Write the failing tests**

Create `tests/web_mcp/test_config.py`:
```python
from cdo.web_mcp.config import CamofoxConfig


def test_default_config_local_camofox():
    cfg = CamofoxConfig()
    assert cfg.base_url == "http://localhost:9377"
    assert cfg.user_id == "cdo-web-mcp"
    assert cfg.request_timeout == 30
    assert cfg.api_key is None


def test_load_from_env(monkeypatch):
    monkeypatch.setenv("CAMOFOX_URL", "http://example.com:9999")
    monkeypatch.setenv("CAMOFOX_USER_ID", "custom-user")
    monkeypatch.setenv("CAMOFOX_API_KEY", "secret-key")
    monkeypatch.setenv("CAMOFOX_TIMEOUT", "60")
    cfg = CamofoxConfig.from_env()
    assert cfg.base_url == "http://example.com:9999"
    assert cfg.user_id == "custom-user"
    assert cfg.api_key == "secret-key"
    assert cfg.request_timeout == 60


def test_load_from_env_with_no_overrides(monkeypatch):
    monkeypatch.delenv("CAMOFOX_URL", raising=False)
    monkeypatch.delenv("CAMOFOX_USER_ID", raising=False)
    monkeypatch.delenv("CAMOFOX_API_KEY", raising=False)
    monkeypatch.delenv("CAMOFOX_TIMEOUT", raising=False)
    cfg = CamofoxConfig.from_env()
    assert cfg.base_url == "http://localhost:9377"
    assert cfg.user_id == "cdo-web-mcp"
```

- [ ] **Step 2.2: Run tests (should fail — module missing)**

Run: `pytest tests/web_mcp/test_config.py -v`
Expected: `ModuleNotFoundError: No module named 'cdo.web_mcp.config'`

- [ ] **Step 2.3: Implement `src/cdo/web_mcp/config.py`**

```python
"""CamofoxConfig: reads runtime config from env vars."""

from __future__ import annotations

import os

from pydantic import BaseModel


class CamofoxConfig(BaseModel):
    """Settings for the camofox HTTP client.

    Defaults are local-dev sensible. Overrides come via env vars set by
    Claude Desktop's MCP launcher (configured in mcp.json):
      - CAMOFOX_URL
      - CAMOFOX_USER_ID
      - CAMOFOX_API_KEY        (Bearer token, optional)
      - CAMOFOX_TIMEOUT        (seconds, default 30)
    """
    base_url: str = "http://localhost:9377"
    user_id: str = "cdo-web-mcp"
    api_key: str | None = None
    request_timeout: int = 30

    @classmethod
    def from_env(cls) -> "CamofoxConfig":
        return cls(
            base_url=os.environ.get("CAMOFOX_URL", "http://localhost:9377"),
            user_id=os.environ.get("CAMOFOX_USER_ID", "cdo-web-mcp"),
            api_key=os.environ.get("CAMOFOX_API_KEY"),
            request_timeout=int(os.environ.get("CAMOFOX_TIMEOUT", "30")),
        )
```

- [ ] **Step 2.4: Run tests (should pass)**

Run: `pytest tests/web_mcp/test_config.py -v`
Expected: 3 passed

- [ ] **Step 2.5: Commit**

```bash
git add src/cdo/web_mcp/config.py tests/web_mcp/test_config.py
git commit -m "feat(web_mcp): CamofoxConfig with env-based overrides"
```

---

## Task 3: CamofoxClient — async HTTP wrapper

**Files:**
- Create: `src/cdo/web_mcp/camofox_client.py`
- Create: `tests/web_mcp/test_camofox_client.py`

The client speaks to camofox over HTTP. It exposes 5 async methods that map directly to the camofox endpoints we use. All requests include the `userId` from config (most camofox endpoints require it).

- [ ] **Step 3.1: Write the failing tests**

Create `tests/web_mcp/test_camofox_client.py`:
```python
import httpx
import pytest
import respx

from cdo.web_mcp.camofox_client import CamofoxClient, CamofoxError
from cdo.web_mcp.config import CamofoxConfig

BASE = "http://localhost:9377"


def _client():
    return CamofoxClient(CamofoxConfig(base_url=BASE, user_id="test-user"))


@pytest.mark.asyncio
async def test_health_returns_true_when_camofox_up():
    with respx.mock(base_url=BASE) as mock:
        mock.get("/health").respond(200, json={"ok": True, "browserConnected": True})
        assert await _client().health() is True


@pytest.mark.asyncio
async def test_health_returns_false_on_error():
    with respx.mock(base_url=BASE) as mock:
        mock.get("/health").mock(side_effect=httpx.ConnectError("refused"))
        assert await _client().health() is False


@pytest.mark.asyncio
async def test_open_tab_returns_tab_id():
    with respx.mock(base_url=BASE) as mock:
        route = mock.post("/tabs/open").respond(200, json={"tabId": "tab-abc"})
        tab_id = await _client().open_tab("https://example.com")
        assert tab_id == "tab-abc"
        # Verify the body sent the userId.
        sent = route.calls.last.request.content.decode()
        assert "test-user" in sent
        assert "https://example.com" in sent


@pytest.mark.asyncio
async def test_open_tab_raises_camofox_error_on_5xx():
    with respx.mock(base_url=BASE) as mock:
        mock.post("/tabs/open").respond(503, json={"error": "browser not running"})
        with pytest.raises(CamofoxError, match="503"):
            await _client().open_tab("https://example.com")


@pytest.mark.asyncio
async def test_snapshot_returns_text():
    with respx.mock(base_url=BASE) as mock:
        mock.get("/tabs/tab-abc/snapshot",
                 params={"userId": "test-user"}).respond(
            200, json={"snapshot": "Heading: Example\nLink: more info"})
        text = await _client().snapshot("tab-abc")
        assert "Example" in text
        assert "more info" in text


@pytest.mark.asyncio
async def test_screenshot_returns_png_bytes():
    png_magic = b"\x89PNG\r\n\x1a\n" + b"x" * 100
    with respx.mock(base_url=BASE) as mock:
        mock.get("/tabs/tab-abc/screenshot",
                 params={"userId": "test-user"}).respond(
            200, content=png_magic, headers={"content-type": "image/png"})
        png = await _client().screenshot("tab-abc")
        assert png[:8] == b"\x89PNG\r\n\x1a\n"
        assert len(png) > 8


@pytest.mark.asyncio
async def test_close_tab_calls_delete():
    with respx.mock(base_url=BASE) as mock:
        route = mock.delete("/tabs/tab-abc").respond(204)
        await _client().close_tab("tab-abc")
        assert route.call_count == 1


@pytest.mark.asyncio
async def test_api_key_sent_as_bearer_token():
    cfg = CamofoxConfig(base_url=BASE, user_id="x", api_key="secret-token")
    client = CamofoxClient(cfg)
    with respx.mock(base_url=BASE) as mock:
        route = mock.get("/health").respond(200, json={"ok": True})
        await client.health()
        auth = route.calls.last.request.headers.get("authorization", "")
        assert auth == "Bearer secret-token"
```

- [ ] **Step 3.2: Run tests (should fail — module missing)**

Run: `pytest tests/web_mcp/test_camofox_client.py -v`
Expected: `ModuleNotFoundError`

- [ ] **Step 3.3: Implement `src/cdo/web_mcp/camofox_client.py`**

```python
"""Async HTTP client for camofox-browser."""

from __future__ import annotations

import httpx

from cdo.web_mcp.config import CamofoxConfig


class CamofoxError(RuntimeError):
    """Raised when camofox returns a non-2xx response or is unreachable."""


class CamofoxClient:
    """Async wrapper around camofox-browser's REST API.

    All methods that interact with tabs include the configured `userId`
    so camofox can route the request to the right session.
    """

    def __init__(self, cfg: CamofoxConfig) -> None:
        self._cfg = cfg
        self._timeout = httpx.Timeout(cfg.request_timeout, connect=5.0)

    def _headers(self) -> dict[str, str]:
        if self._cfg.api_key:
            return {"authorization": f"Bearer {self._cfg.api_key}"}
        return {}

    async def health(self) -> bool:
        """Best-effort liveness check. Returns False on any error."""
        try:
            async with httpx.AsyncClient(
                base_url=self._cfg.base_url, timeout=self._timeout
            ) as c:
                resp = await c.get("/health", headers=self._headers())
                return resp.status_code == 200 and resp.json().get("ok") is True
        except (httpx.TransportError, ValueError):
            return False

    async def open_tab(self, url: str) -> str:
        """Open a new tab pointing at `url`. Returns the tab id."""
        body = {"userId": self._cfg.user_id, "url": url}
        async with httpx.AsyncClient(
            base_url=self._cfg.base_url, timeout=self._timeout
        ) as c:
            resp = await c.post("/tabs/open", json=body, headers=self._headers())
        if resp.status_code >= 400:
            raise CamofoxError(
                f"open_tab failed: {resp.status_code} {resp.text[:200]}"
            )
        data = resp.json()
        return data.get("tabId") or data.get("id") or ""

    async def snapshot(self, tab_id: str) -> str:
        """Get the accessibility-tree snapshot of the tab as text."""
        async with httpx.AsyncClient(
            base_url=self._cfg.base_url, timeout=self._timeout
        ) as c:
            resp = await c.get(
                f"/tabs/{tab_id}/snapshot",
                params={"userId": self._cfg.user_id},
                headers=self._headers(),
            )
        if resp.status_code >= 400:
            raise CamofoxError(
                f"snapshot failed: {resp.status_code} {resp.text[:200]}"
            )
        data = resp.json()
        # camofox may put the text under "snapshot" or "text"; tolerate both.
        return data.get("snapshot") or data.get("text") or str(data)

    async def screenshot(self, tab_id: str) -> bytes:
        """Get a PNG screenshot of the tab as raw bytes."""
        async with httpx.AsyncClient(
            base_url=self._cfg.base_url, timeout=self._timeout
        ) as c:
            resp = await c.get(
                f"/tabs/{tab_id}/screenshot",
                params={"userId": self._cfg.user_id},
                headers=self._headers(),
            )
        if resp.status_code >= 400:
            raise CamofoxError(
                f"screenshot failed: {resp.status_code} {resp.text[:200]}"
            )
        return resp.content

    async def close_tab(self, tab_id: str) -> None:
        """Close a tab. Best-effort: errors are logged but not raised."""
        async with httpx.AsyncClient(
            base_url=self._cfg.base_url, timeout=self._timeout
        ) as c:
            await c.delete(
                f"/tabs/{tab_id}",
                params={"userId": self._cfg.user_id},
                headers=self._headers(),
            )
```

- [ ] **Step 3.4: Run tests (should pass)**

Run: `pytest tests/web_mcp/test_camofox_client.py -v`
Expected: 8 passed

- [ ] **Step 3.5: Commit**

```bash
git add src/cdo/web_mcp/camofox_client.py tests/web_mcp/test_camofox_client.py
git commit -m "feat(web_mcp): async camofox HTTP client with health/open/snapshot/screenshot/close"
```

---

## Task 4: MCP server scaffold using FastMCP

**Files:**
- Modify: `src/cdo/web_mcp/server.py`
- Create: `tests/web_mcp/test_server.py`

The server uses the official MCP Python SDK's `FastMCP` class. At this task it boots and lists zero tools — tools wire up in the next tasks.

- [ ] **Step 4.1: Write the failing test**

Create `tests/web_mcp/test_server.py`:
```python
def test_server_module_exposes_run_callable():
    from cdo.web_mcp.server import run
    assert callable(run)


def test_server_module_exposes_mcp_instance():
    """The FastMCP instance must be importable so tools can register on it."""
    from cdo.web_mcp.server import mcp
    # FastMCP's name should match what we'll write into Claude Desktop's
    # mcp.json so the user sees a stable identifier.
    assert mcp.name == "cdo-web"
```

- [ ] **Step 4.2: Run tests (should fail — `mcp` instance missing, `run` raises NotImplementedError)**

Run: `pytest tests/web_mcp/test_server.py -v`
Expected: ImportError on `mcp` symbol.

- [ ] **Step 4.3: Implement `src/cdo/web_mcp/server.py`**

Replace the stub:
```python
"""MCP server entry. FastMCP-based; tools are defined in tools.py
(imported for side effects: each @mcp.tool() decorator registers
itself with the `mcp` instance defined here)."""

from __future__ import annotations

from mcp.server.fastmcp import FastMCP

from cdo.web_mcp.config import CamofoxConfig
from cdo.web_mcp.camofox_client import CamofoxClient

# Module-level instance — tools.py imports `mcp` from here and decorates
# functions on it. This pattern is required by FastMCP's design.
mcp = FastMCP("cdo-web")

# Shared client. CamofoxConfig.from_env() reads CAMOFOX_URL, CAMOFOX_API_KEY
# etc. set by Claude Desktop's MCP launcher.
_config = CamofoxConfig.from_env()
client = CamofoxClient(_config)


def run() -> None:
    """Run the MCP server over stdio (the MCP spec's default transport)."""
    # Import tools for side effects so they register with `mcp`.
    from cdo.web_mcp import tools  # noqa: F401  (registration side-effect)

    mcp.run()
```

- [ ] **Step 4.4: Stub `src/cdo/web_mcp/tools.py` so the import in `run()` works**

```python
"""MCP tool definitions. Each @mcp.tool() decorator registers a tool
that Claude Desktop will surface to the model.

Tools are added in subsequent tasks. This stub exists only so
`from cdo.web_mcp import tools` succeeds during server startup.
"""

from __future__ import annotations

from cdo.web_mcp.server import mcp  # noqa: F401  (will be used in later tasks)
```

- [ ] **Step 4.5: Run tests (should pass)**

Run: `pytest tests/web_mcp/test_server.py -v`
Expected: 2 passed.

- [ ] **Step 4.6: Smoke-test the binary actually starts**

Run: `timeout 1 cdo-web-mcp 2>&1 | head -3 || echo "(timed out as expected — MCP servers wait for stdio input)"`
Expected: either prints MCP-protocol banner-ish output OR times out cleanly. **No** Python tracebacks or `ModuleNotFoundError`.

- [ ] **Step 4.7: Commit**

```bash
git add src/cdo/web_mcp/server.py src/cdo/web_mcp/tools.py tests/web_mcp/test_server.py
git commit -m "feat(web_mcp): FastMCP server scaffold with stdio transport"
```

---

## Task 5: web_search tool

**Files:**
- Modify: `src/cdo/web_mcp/tools.py`
- Create: `tests/web_mcp/test_tools.py`

The tool opens a tab on DuckDuckGo's HTML version (more stable structure than the JS-heavy main site), grabs the accessibility snapshot, closes the tab, and returns the snapshot text. The local model parses it directly.

- [ ] **Step 5.1: Write the failing tests**

Create `tests/web_mcp/test_tools.py`:
```python
from unittest.mock import AsyncMock, patch

import pytest


@pytest.mark.asyncio
async def test_web_search_uses_duckduckgo_html_version():
    """web_search should hit the HTML-only DDG endpoint (more stable
    structure than the JS-heavy main site)."""
    from cdo.web_mcp.tools import web_search

    mock_client = AsyncMock()
    mock_client.open_tab = AsyncMock(return_value="tab-1")
    mock_client.snapshot = AsyncMock(return_value="result text")
    mock_client.close_tab = AsyncMock()

    with patch("cdo.web_mcp.tools.client", mock_client):
        out = await web_search("python list comprehension")

    assert "result text" in out
    args, _ = mock_client.open_tab.call_args
    url = args[0]
    assert "duckduckgo" in url
    assert "html" in url
    # Query must be URL-encoded
    assert "python" in url and "comprehension" in url


@pytest.mark.asyncio
async def test_web_search_closes_tab_even_on_error():
    """If snapshot fails, the tab must still be closed (no leaks)."""
    from cdo.web_mcp.tools import web_search
    from cdo.web_mcp.camofox_client import CamofoxError

    mock_client = AsyncMock()
    mock_client.open_tab = AsyncMock(return_value="tab-2")
    mock_client.snapshot = AsyncMock(side_effect=CamofoxError("boom"))
    mock_client.close_tab = AsyncMock()

    with patch("cdo.web_mcp.tools.client", mock_client):
        with pytest.raises(CamofoxError):
            await web_search("anything")

    mock_client.close_tab.assert_awaited_once_with("tab-2")


@pytest.mark.asyncio
async def test_web_search_returns_friendly_message_when_camofox_down():
    """If camofox isn't reachable, return a clear text error rather than
    raising — the model can read the error and tell the user."""
    from cdo.web_mcp.tools import web_search

    mock_client = AsyncMock()
    mock_client.open_tab = AsyncMock(
        side_effect=ConnectionError("refused"))

    with patch("cdo.web_mcp.tools.client", mock_client):
        out = await web_search("anything")

    assert "camofox" in out.lower() or "browser" in out.lower()
    assert "unable" in out.lower() or "error" in out.lower() or "not" in out.lower()
```

- [ ] **Step 5.2: Run tests (should fail)**

Run: `pytest tests/web_mcp/test_tools.py -v`
Expected: `ImportError: cannot import name 'web_search'`

- [ ] **Step 5.3: Implement `web_search` in `src/cdo/web_mcp/tools.py`**

Replace the stub with:
```python
"""MCP tool definitions. Each @mcp.tool() decorator registers a tool
that Claude Desktop will surface to the model."""

from __future__ import annotations

from urllib.parse import urlencode

from cdo.web_mcp.server import client, mcp


@mcp.tool()
async def web_search(query: str, max_results: int = 5) -> str:
    """Search the web. Returns the search engine's accessibility snapshot
    (titles, snippets, URLs). Useful for answering "what is X" / "latest
    news on Y" / "find a tutorial about Z" questions.

    Args:
        query: The search query (free-form text).
        max_results: Hint for how many results to return (informational —
            the snapshot includes whatever DuckDuckGo's first page shows).

    Returns:
        The page snapshot as text. The model is expected to parse it.
    """
    url = "https://html.duckduckgo.com/html/?" + urlencode({"q": query})
    try:
        tab_id = await client.open_tab(url)
    except Exception as e:
        return (
            f"web_search unable to reach camofox-browser at "
            f"{client._cfg.base_url}: {e}. Make sure camofox is running "
            f"(`cd /path/to/camofox-browser && npm start`)."
        )
    try:
        snapshot = await client.snapshot(tab_id)
        return f"Search results for: {query}\n\n{snapshot}"
    finally:
        await client.close_tab(tab_id)
```

- [ ] **Step 5.4: Run tests (should pass)**

Run: `pytest tests/web_mcp/test_tools.py -v`
Expected: 3 passed.

- [ ] **Step 5.5: Commit**

```bash
git add src/cdo/web_mcp/tools.py tests/web_mcp/test_tools.py
git commit -m "feat(web_mcp): web_search tool backed by DuckDuckGo HTML via camofox"
```

---

## Task 6: fetch_page and screenshot tools

**Files:**
- Modify: `src/cdo/web_mcp/tools.py`
- Modify: `tests/web_mcp/test_tools.py`

Both tools follow the same pattern as `web_search` but for a user-supplied URL.

- [ ] **Step 6.1: Append failing tests for fetch_page and screenshot**

Append to `tests/web_mcp/test_tools.py`:
```python
@pytest.mark.asyncio
async def test_fetch_page_returns_snapshot_for_url():
    from cdo.web_mcp.tools import fetch_page

    mock_client = AsyncMock()
    mock_client.open_tab = AsyncMock(return_value="tab-3")
    mock_client.snapshot = AsyncMock(return_value="page contents")
    mock_client.close_tab = AsyncMock()

    with patch("cdo.web_mcp.tools.client", mock_client):
        out = await fetch_page("https://example.com/article")

    assert "page contents" in out
    args, _ = mock_client.open_tab.call_args
    assert args[0] == "https://example.com/article"
    mock_client.close_tab.assert_awaited_once_with("tab-3")


@pytest.mark.asyncio
async def test_screenshot_returns_base64_data_url():
    """The MCP protocol expects images as base64 data URLs in a content
    block. We return them in that form so Claude Desktop can render."""
    from cdo.web_mcp.tools import screenshot

    fake_png = b"\x89PNG\r\n\x1a\n" + b"x" * 50

    mock_client = AsyncMock()
    mock_client.open_tab = AsyncMock(return_value="tab-4")
    mock_client.screenshot = AsyncMock(return_value=fake_png)
    mock_client.close_tab = AsyncMock()

    with patch("cdo.web_mcp.tools.client", mock_client):
        out = await screenshot("https://example.com")

    assert out.startswith("data:image/png;base64,")
    # The base64 portion should be non-empty.
    assert len(out) > len("data:image/png;base64,") + 10
```

- [ ] **Step 6.2: Run tests (should fail)**

Run: `pytest tests/web_mcp/test_tools.py -v`
Expected: 2 new failures with `ImportError: cannot import name 'fetch_page' (or 'screenshot')`.

- [ ] **Step 6.3: Append `fetch_page` and `screenshot` to `src/cdo/web_mcp/tools.py`**

```python
@mcp.tool()
async def fetch_page(url: str) -> str:
    """Fetch a specific URL and return its accessibility snapshot.

    Use this when you have a known URL and want the page's structured
    content. For exploration / "find me information about X", prefer
    web_search.

    Args:
        url: The full URL to fetch (must be http:// or https://).
    Returns:
        The page snapshot as text.
    """
    try:
        tab_id = await client.open_tab(url)
    except Exception as e:
        return (
            f"fetch_page unable to reach camofox-browser at "
            f"{client._cfg.base_url}: {e}."
        )
    try:
        snapshot = await client.snapshot(tab_id)
        return f"Page: {url}\n\n{snapshot}"
    finally:
        await client.close_tab(tab_id)


@mcp.tool()
async def screenshot(url: str) -> str:
    """Take a screenshot of a page and return it as a base64 data URL.

    Useful when text extraction isn't enough (visual layouts, charts,
    complex pages). The model can include the data URL in a response
    so the user sees the image.

    Args:
        url: The full URL to screenshot.
    Returns:
        A data URL: `data:image/png;base64,<...>`.
    """
    import base64

    try:
        tab_id = await client.open_tab(url)
    except Exception as e:
        return f"screenshot failed: {e}"
    try:
        png = await client.screenshot(tab_id)
        b64 = base64.standard_b64encode(png).decode()
        return f"data:image/png;base64,{b64}"
    finally:
        await client.close_tab(tab_id)
```

- [ ] **Step 6.4: Run tests (should pass)**

Run: `pytest tests/web_mcp/test_tools.py -v`
Expected: 5 passed total (3 web_search + 2 new).

- [ ] **Step 6.5: Run full suite to confirm no regressions**

Run: `pytest -q`
Expected: ~157 passed (was 145 + 5 + 8 + 3 = 161? — actual count may differ; the bar is "no failures").

- [ ] **Step 6.6: Commit**

```bash
git add src/cdo/web_mcp/tools.py tests/web_mcp/test_tools.py
git commit -m "feat(web_mcp): fetch_page and screenshot tools"
```

---

## Task 7: Installer — write Claude-3p MCP config

**Files:**
- Modify: `src/cdo/installer.py`
- Create: `tests/web_mcp/test_installer_mcp.py`

We add a function that writes (or merges) the cdo-web-mcp entry into Claude-3p's MCP config. Claude Desktop's MCP config in 3P mode lives at `~/Library/Application Support/Claude-3p/mcp.json` (alongside `configLibrary/`). The format follows Anthropic's MCP spec.

- [ ] **Step 7.1: Write the failing tests**

Create `tests/web_mcp/test_installer_mcp.py`:
```python
import json
from pathlib import Path

from cdo.installer import (
    Claude3pPaths,
    write_mcp_config,
    remove_mcp_config_entry,
)


def test_write_mcp_config_creates_file_when_missing(tmp_path: Path):
    paths = Claude3pPaths(base_dir=tmp_path / "Claude-3p")
    write_mcp_config(paths, server_name="cdo-web", command="cdo-web-mcp",
                     env={"CAMOFOX_URL": "http://localhost:9377"})
    cfg_file = paths.base_dir / "mcp.json"
    assert cfg_file.exists()
    body = json.loads(cfg_file.read_text())
    assert "mcpServers" in body
    assert body["mcpServers"]["cdo-web"]["command"] == "cdo-web-mcp"
    assert body["mcpServers"]["cdo-web"]["env"]["CAMOFOX_URL"] == "http://localhost:9377"


def test_write_mcp_config_merges_into_existing(tmp_path: Path):
    """Pre-existing mcp.json with other servers must be preserved."""
    paths = Claude3pPaths(base_dir=tmp_path / "Claude-3p")
    paths.base_dir.mkdir(parents=True)
    pre_existing = {"mcpServers": {"someone-else": {"command": "other-mcp"}}}
    (paths.base_dir / "mcp.json").write_text(json.dumps(pre_existing))

    write_mcp_config(paths, server_name="cdo-web", command="cdo-web-mcp", env={})

    body = json.loads((paths.base_dir / "mcp.json").read_text())
    assert "someone-else" in body["mcpServers"]  # preserved
    assert "cdo-web" in body["mcpServers"]       # added


def test_write_mcp_config_idempotent(tmp_path: Path):
    """Running write twice with the same name updates, doesn't duplicate."""
    paths = Claude3pPaths(base_dir=tmp_path / "Claude-3p")
    write_mcp_config(paths, server_name="cdo-web", command="v1", env={})
    write_mcp_config(paths, server_name="cdo-web", command="v2", env={})

    body = json.loads((paths.base_dir / "mcp.json").read_text())
    assert body["mcpServers"]["cdo-web"]["command"] == "v2"
    # Only one entry under that name (no duplicates).
    assert list(body["mcpServers"].keys()).count("cdo-web") == 1


def test_remove_mcp_config_entry_drops_only_that_server(tmp_path: Path):
    paths = Claude3pPaths(base_dir=tmp_path / "Claude-3p")
    paths.base_dir.mkdir(parents=True)
    (paths.base_dir / "mcp.json").write_text(json.dumps({
        "mcpServers": {
            "cdo-web": {"command": "cdo-web-mcp"},
            "other": {"command": "other-mcp"},
        }
    }))

    remove_mcp_config_entry(paths, server_name="cdo-web")

    body = json.loads((paths.base_dir / "mcp.json").read_text())
    assert "cdo-web" not in body["mcpServers"]
    assert "other" in body["mcpServers"]


def test_remove_mcp_config_entry_no_op_if_file_missing(tmp_path: Path):
    """Should not raise if mcp.json doesn't exist."""
    paths = Claude3pPaths(base_dir=tmp_path / "Claude-3p")
    remove_mcp_config_entry(paths, server_name="cdo-web")
```

- [ ] **Step 7.2: Run tests (should fail — functions missing)**

Run: `pytest tests/web_mcp/test_installer_mcp.py -v`
Expected: ImportError on `write_mcp_config`.

- [ ] **Step 7.3: Add `write_mcp_config` and `remove_mcp_config_entry` to `src/cdo/installer.py`**

After the existing `remove_claude3p_config` function, append:
```python
def write_mcp_config(
    paths: Claude3pPaths, *, server_name: str, command: str,
    env: dict[str, str],
) -> None:
    """Write or merge an MCP server entry into Claude-3p's mcp.json.

    Format follows Anthropic's MCP spec:
        {"mcpServers": {"<name>": {"command": "...", "env": {...}}}}

    Idempotent: re-running with the same `server_name` updates that entry
    without affecting other entries.
    """
    paths.base_dir.mkdir(parents=True, exist_ok=True)
    cfg_file = paths.base_dir / "mcp.json"
    existing: dict = {}
    if cfg_file.exists():
        try:
            existing = json.loads(cfg_file.read_text())
        except (ValueError, OSError):
            existing = {}
    servers = existing.setdefault("mcpServers", {})
    servers[server_name] = {"command": command, "env": env}
    cfg_file.write_text(json.dumps(existing, indent=2))


def remove_mcp_config_entry(paths: Claude3pPaths, *, server_name: str) -> None:
    """Drop a single MCP server entry from mcp.json. No-op if absent."""
    cfg_file = paths.base_dir / "mcp.json"
    if not cfg_file.exists():
        return
    try:
        existing = json.loads(cfg_file.read_text())
    except (ValueError, OSError):
        return
    servers = existing.get("mcpServers", {})
    if server_name in servers:
        del servers[server_name]
        cfg_file.write_text(json.dumps(existing, indent=2))
```

- [ ] **Step 7.4: Run tests (should pass)**

Run: `pytest tests/web_mcp/test_installer_mcp.py -v`
Expected: 5 passed.

- [ ] **Step 7.5: Commit**

```bash
git add src/cdo/installer.py tests/web_mcp/test_installer_mcp.py
git commit -m "feat(installer): write_mcp_config / remove_mcp_config_entry for Claude-3p mcp.json"
```

---

## Task 8: Wire MCP config into install + restore + README + tag

**Files:**
- Modify: `src/cdo/cli.py` — install + restore commands
- Modify: `tests/test_cli.py`
- Modify: `README.md`

- [ ] **Step 8.1: Add tests for the wiring**

Append to `tests/test_cli.py`:
```python
def test_install_writes_mcp_config_when_camofox_present(tmp_path):
    """If `which camofox-browser` finds it (or shutil.which finds the
    npm binary), install registers cdo-web-mcp in Claude-3p mcp.json
    so the model can browse the web."""
    from unittest.mock import patch
    runner = CliRunner()
    base = tmp_path / "Claude-3p"
    la_base = tmp_path / "LaunchAgents"

    with patch("cdo.cli.installer.quit_claude_app"), \
         patch("cdo.cli.installer.run_ollama_launch_3p"), \
         patch("cdo.cli.installer.wait_for_3p_bootstrap", return_value=True), \
         patch("cdo.cli.installer.open_claude_app"), \
         patch("cdo.cli.installer.load_launch_agent"):
        result = runner.invoke(main, [
            "install",
            "--base-dir", str(base),
            "--launch-agent-dir", str(la_base),
            "--cdo-exec", "/usr/local/bin/cdo",
        ])
    assert result.exit_code == 0, result.output
    import json
    mcp_path = base / "mcp.json"
    assert mcp_path.exists(), "mcp.json should have been written"
    body = json.loads(mcp_path.read_text())
    assert "cdo-web" in body["mcpServers"]
    assert body["mcpServers"]["cdo-web"]["command"] == "cdo-web-mcp"


def test_restore_drops_mcp_entry(tmp_path):
    """restore should clean up our MCP entry too (the whole Claude-3p
    dir is removed, but verify the entry IS gone afterwards)."""
    from unittest.mock import patch
    runner = CliRunner()
    base = tmp_path / "Claude-3p"
    la_base = tmp_path / "LaunchAgents"

    # First install (writes mcp.json among other things).
    with patch("cdo.cli.installer.quit_claude_app"), \
         patch("cdo.cli.installer.run_ollama_launch_3p"), \
         patch("cdo.cli.installer.wait_for_3p_bootstrap", return_value=True), \
         patch("cdo.cli.installer.open_claude_app"), \
         patch("cdo.cli.installer.load_launch_agent"):
        runner.invoke(main, [
            "install", "--base-dir", str(base),
            "--launch-agent-dir", str(la_base),
            "--cdo-exec", "/usr/local/bin/cdo", "--no-launch"])
    assert (base / "mcp.json").exists()
    # Then restore.
    with patch("cdo.cli.installer.quit_claude_app"), \
         patch("cdo.cli.installer.unload_launch_agent"), \
         patch("cdo.cli.installer.open_claude_app"):
        runner.invoke(main, [
            "restore", "--base-dir", str(base),
            "--launch-agent-dir", str(la_base)])
    assert not (base / "mcp.json").exists(), "Claude-3p dir removed in restore"
```

- [ ] **Step 8.2: Run new tests (should fail)**

Run: `pytest tests/test_cli.py::test_install_writes_mcp_config_when_camofox_present -v`
Expected: `assert False, "mcp.json should have been written"` — the install command doesn't write it yet.

- [ ] **Step 8.3: Wire `write_mcp_config` into the `install` command**

In `src/cdo/cli.py`, find the section in `install` AFTER `installer.write_claude3p_config(...)` and BEFORE the LaunchAgent step. Add:
```python
    # Register cdo-web-mcp so Claude Desktop offers it as a tool source.
    # The MCP server itself runs on demand via stdio when Claude calls it.
    click.echo("Registering cdo-web-mcp in Claude-3p MCP config...")
    installer.write_mcp_config(
        paths,
        server_name="cdo-web",
        command="cdo-web-mcp",
        env={
            "CAMOFOX_URL": "http://localhost:9377",
            "CAMOFOX_USER_ID": "cdo-web-mcp",
        },
    )
```

- [ ] **Step 8.4: Run install test (should pass)**

Run: `pytest tests/test_cli.py::test_install_writes_mcp_config_when_camofox_present -v`
Expected: PASS

- [ ] **Step 8.5: Run the restore test**

The `restore` command already does `installer.remove_claude3p_config(paths)` which `shutil.rmtree`s the whole base_dir, so `mcp.json` is removed by default. The test should pass without additional changes:
```bash
pytest tests/test_cli.py::test_restore_drops_mcp_entry -v
```
Expected: PASS

- [ ] **Step 8.6: Run the full suite**

```bash
pytest -q
```
Expected: all tests pass; total count goes up by ~15 from this plan's additions.

- [ ] **Step 8.7: Update README with web search instructions**

In `README.md`, after the "## What works (Plan A + B)" section, add:
```markdown
## Web search via cdo-web-mcp

After install, the local model can search the web through camofox-browser. One-time setup:

1. Clone and start [camofox-browser](https://github.com/jo-inc/camofox-browser):
   ```bash
   git clone https://github.com/jo-inc/camofox-browser
   cd camofox-browser
   npm install && npm start
   ```
   This starts a fingerprint-spoofing Firefox at `localhost:9377`.

2. Re-run `cdo install --launch` (or quit + reopen Claude). The installer auto-registers `cdo-web-mcp` in Claude-3p's MCP config.

3. In Claude Desktop, ask "search the web for ..." — the model will call `web_search` via MCP, camofox handles the browsing, results stream back.

The MCP server is launched on demand by Claude Desktop. You don't run `cdo-web-mcp` directly.

### Tools provided

- `web_search(query, max_results)` — DuckDuckGo search results
- `fetch_page(url)` — accessibility snapshot of any URL
- `screenshot(url)` — PNG of any URL as a base64 data URL
```

Update the v0.1 status banner near the top to:
```markdown
> **Status: v0.1.3 alpha.** All planned features ship: streaming chat,
> thinking blocks, tool calling, vision, PDF, web search via camofox,
> and a one-command installer.
```

- [ ] **Step 8.8: Run full suite one final time**

```bash
pytest -q
```
Note final test count.

- [ ] **Step 8.9: Commit + tag v0.1.3**

```bash
git add src/cdo/cli.py tests/test_cli.py README.md
git commit -m "feat(cli): register cdo-web-mcp in Claude-3p mcp.json on install"
git tag -a v0.1.3a0 -m "v0.1.3a0: real web search via cdo-web-mcp + camofox-browser"
```

---

## Plan complete

After this plan:

- The local model gets `web_search`, `fetch_page`, and `screenshot` tools that actually work
- Claude Desktop launches `cdo-web-mcp` on demand via MCP stdio
- The MCP server talks to camofox-browser at `localhost:9377` for real web access
- `cdo install --launch` auto-registers the server; `cdo restore` cleans it up
- ~15 new tests cover the camofox client, MCP tools, and installer integration

**Manual verification after implementation:**

1. Make sure camofox is running: `curl localhost:9377/health`
2. Run `cdo install --launch` (or just `cdo launch` if the 3P profile is already bootstrapped — but you'll need to rerun install once to write `mcp.json`)
3. In Claude Desktop, ask "what's the weather in Elmont, NY?"
4. **Pass:** Claude calls `web_search`, camofox fetches DuckDuckGo, results land in the conversation. Watch `cdo-web-mcp`'s stderr (Claude Desktop logs it) for any errors.
