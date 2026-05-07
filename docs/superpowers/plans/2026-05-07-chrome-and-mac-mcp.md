# Chrome + Mac MCP Servers Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add two new local MCP servers to cdo: `cdo-chrome-mcp` (browser control via Chrome DevTools Protocol) and `cdo-mac-mcp` (macOS automation via osascript, safe-mode tool allowlist).

**Architecture:** Both servers mirror the existing `cdo-web-mcp` pattern: FastMCP-based, dual-transport (stdio + SSE), launchd-managed, registered with Claude Desktop via the `managedMcpServers` enterprise-config array. Chrome MCP talks to a user-launched Chrome at `localhost:9222` (`--remote-debugging-port=9222`); Mac MCP runs `osascript`/`pbcopy`/`pbpaste`/`open` subprocesses with a fixed tool allowlist (no arbitrary AppleScript execution in safe mode).

**Tech Stack:** Python 3.11+, FastMCP (`mcp` package), httpx (async), websockets (Chrome CDP), pytest + respx + AsyncMock for tests, Click CLI, launchd `.plist` LaunchAgents, macOS-only.

---

## File Structure

### New files (Chrome MCP)

```
src/cdo/chrome_mcp/__init__.py            # `main` script entry
src/cdo/chrome_mcp/__main__.py            # python -m cdo.chrome_mcp
src/cdo/chrome_mcp/server.py              # FastMCP instance + dual-transport run()
src/cdo/chrome_mcp/config.py              # ChromeConfig.from_env() (CDP_URL etc.)
src/cdo/chrome_mcp/cdp_client.py          # CDP REST + websocket client
src/cdo/chrome_mcp/tools.py               # @mcp.tool() definitions

tests/chrome_mcp/__init__.py
tests/chrome_mcp/test_config.py
tests/chrome_mcp/test_cdp_client.py
tests/chrome_mcp/test_tools.py
tests/chrome_mcp/test_server.py
```

### New files (Mac MCP)

```
src/cdo/mac_mcp/__init__.py
src/cdo/mac_mcp/__main__.py
src/cdo/mac_mcp/server.py
src/cdo/mac_mcp/config.py
src/cdo/mac_mcp/runner.py                 # subprocess wrapper for osascript/pbcopy/etc.
src/cdo/mac_mcp/tools.py

tests/mac_mcp/__init__.py
tests/mac_mcp/test_config.py
tests/mac_mcp/test_runner.py
tests/mac_mcp/test_tools.py
tests/mac_mcp/test_server.py
```

### Modified files

```
pyproject.toml                            # +scripts +deps (websockets)
src/cdo/installer.py                      # +ChromeMcpLaunchAgentPaths + helpers
                                          # +MacMcpLaunchAgentPaths + helpers
src/cdo/cli.py                            # install/restore wiring for 2 new agents
src/cdo/cli_doctor.py                     # health checks for chrome:9222 + mac-mcp
docs/ARCHITECTURE.md                      # updated diagram showing 5 services
docs/TROUBLESHOOTING.md                   # +Chrome/Mac MCP failure modes
docs/INTERNALS.md                         # +CDP usage notes
README.md                                 # +tool surface in feature matrix
```

---

## Tool Surface

### `cdo-chrome-mcp` (port 9379)

Stateless tabs (each tool opens its own tab and closes it), with one explicit-session pair (`chrome_open_tab` + `chrome_close_tab`) for stateful workflows where the model wants to click→snapshot the same page.

| Tool                    | Purpose                                                  |
|-------------------------|----------------------------------------------------------|
| `chrome_navigate(url)`  | Open URL in new tab, return DOM snapshot, close tab      |
| `chrome_get_dom(url)`   | Same as above (alias for clarity)                        |
| `chrome_screenshot(url)`| Open URL in new tab, return PNG data URL, close tab      |
| `chrome_evaluate(url, expression)` | Open URL, eval JS, return JSON-stringified result, close |
| `chrome_list_tabs()`    | List all open tabs (id, url, title)                      |
| `chrome_open_tab(url)`  | Create persistent tab, return tab_id (for sessions)      |
| `chrome_close_tab(tab_id)` | Close a previously-opened persistent tab              |

### `cdo-mac-mcp` (port 9380, safe-mode allowlist)

| Tool                              | Purpose                                                |
|-----------------------------------|--------------------------------------------------------|
| `mac_clipboard_read()`            | `pbpaste` — return clipboard text                      |
| `mac_clipboard_write(text)`       | `pbcopy` — write text to clipboard                     |
| `mac_notification(title, message, subtitle?)` | osascript display notification             |
| `mac_open_app(app_name)`          | osascript `tell app to activate`                       |
| `mac_open_url(url)`               | `open <url>` (validated http/https only)               |
| `mac_list_running_apps()`         | osascript inventory of running app names               |
| `mac_get_frontmost_app()`         | osascript get name of frontmost app                    |
| `mac_say(text, voice?)`           | macOS `say` command — text-to-speech                   |
| `mac_battery_status()`            | `pmset -g batt` parsed                                 |
| `mac_screen_info()`               | `system_profiler SPDisplaysDataType` parsed            |

**Explicitly NOT in safe mode:**
- `mac_run_applescript` (arbitrary code execution)
- `mac_send_keys` (keystroke injection)
- `mac_close_app` (data loss risk)
- `mac_run_shell` (obvious)

These can be added later behind `CDO_MAC_MCP_DANGER_MODE=1`. Safe-mode tools have **no path arguments**, so cannot be coerced to read or write arbitrary files.

---

## Phase A: Chrome MCP

### Task A1: ChromeConfig

**Files:**
- Create: `src/cdo/chrome_mcp/__init__.py`
- Create: `src/cdo/chrome_mcp/config.py`
- Create: `tests/chrome_mcp/__init__.py`
- Create: `tests/chrome_mcp/test_config.py`

- [ ] **Step 1: Write failing test for ChromeConfig.from_env**

```python
# tests/chrome_mcp/test_config.py
from cdo.chrome_mcp.config import ChromeConfig


def test_default_values(monkeypatch):
    for k in ("CDO_CHROME_MCP_CDP_URL",):
        monkeypatch.delenv(k, raising=False)
    cfg = ChromeConfig.from_env()
    assert cfg.cdp_url == "http://localhost:9222"
    assert cfg.connect_timeout == 5.0


def test_env_override(monkeypatch):
    monkeypatch.setenv("CDO_CHROME_MCP_CDP_URL", "http://localhost:9333")
    cfg = ChromeConfig.from_env()
    assert cfg.cdp_url == "http://localhost:9333"
```

- [ ] **Step 2: Run test, verify failure**

Run: `pytest tests/chrome_mcp/test_config.py -v`
Expected: ImportError — module doesn't exist.

- [ ] **Step 3: Implement ChromeConfig**

```python
# src/cdo/chrome_mcp/config.py
"""Configuration for cdo-chrome-mcp. Reads env vars set by Claude Desktop's
MCP launcher (or by the LaunchAgent .plist if running in SSE mode)."""

from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class ChromeConfig:
    """Connection settings for Chrome's DevTools Protocol endpoint.

    cdp_url: HTTP base for CDP REST endpoints (`/json/version`, `/json`,
        `/json/new`, `/json/close`). The websocket URLs for individual
        targets are returned by these REST endpoints.
    connect_timeout: max seconds to wait for HTTP requests + websocket
        upgrades to Chrome before failing the tool call.
    """

    cdp_url: str = "http://localhost:9222"
    connect_timeout: float = 5.0

    @classmethod
    def from_env(cls) -> "ChromeConfig":
        return cls(
            cdp_url=os.environ.get("CDO_CHROME_MCP_CDP_URL", cls.cdp_url),
            connect_timeout=float(os.environ.get(
                "CDO_CHROME_MCP_CONNECT_TIMEOUT", cls.connect_timeout)),
        )
```

```python
# src/cdo/chrome_mcp/__init__.py
"""cdo-chrome-mcp: MCP server bridging Chrome via DevTools Protocol."""

from cdo.chrome_mcp.server import run as main

__all__ = ["main"]
```

- [ ] **Step 4: Run test, verify pass**

Run: `pytest tests/chrome_mcp/test_config.py -v`
Expected: 2/2 passing.

- [ ] **Step 5: Commit**

```bash
git add src/cdo/chrome_mcp/__init__.py src/cdo/chrome_mcp/config.py \
        tests/chrome_mcp/__init__.py tests/chrome_mcp/test_config.py
git commit -m "feat(chrome_mcp): ChromeConfig.from_env() with CDO_CHROME_MCP_CDP_URL override"
```

---

### Task A2: CdpClient — REST endpoints (list/new/close)

**Files:**
- Create: `src/cdo/chrome_mcp/cdp_client.py`
- Create: `tests/chrome_mcp/test_cdp_client.py`

- [ ] **Step 1: Write failing tests for REST methods**

```python
# tests/chrome_mcp/test_cdp_client.py
import pytest
import respx
from httpx import Response

from cdo.chrome_mcp.cdp_client import CdpClient
from cdo.chrome_mcp.config import ChromeConfig


@pytest.fixture
def client():
    return CdpClient(ChromeConfig(cdp_url="http://localhost:9222"))


@respx.mock
async def test_list_tabs_returns_targets(client):
    respx.get("http://localhost:9222/json").mock(
        return_value=Response(200, json=[
            {"id": "abc", "url": "https://example.com",
             "title": "Example", "type": "page",
             "webSocketDebuggerUrl": "ws://localhost:9222/devtools/page/abc"},
            {"id": "xyz", "url": "chrome://newtab",
             "title": "", "type": "background_page",
             "webSocketDebuggerUrl": "ws://localhost:9222/devtools/page/xyz"},
        ])
    )
    tabs = await client.list_tabs()
    # Only `type: page` is returned to keep tool output small.
    assert [t["id"] for t in tabs] == ["abc"]


@respx.mock
async def test_new_tab_returns_target(client):
    respx.put("http://localhost:9222/json/new").mock(
        return_value=Response(200, json={
            "id": "new1", "url": "https://example.com",
            "webSocketDebuggerUrl": "ws://localhost:9222/devtools/page/new1",
        })
    )
    tab = await client.new_tab("https://example.com")
    assert tab["id"] == "new1"
    assert tab["webSocketDebuggerUrl"].startswith("ws://")


@respx.mock
async def test_close_tab(client):
    respx.get("http://localhost:9222/json/close/new1").mock(
        return_value=Response(200, text="Target is closing")
    )
    await client.close_tab("new1")  # no exception
```

- [ ] **Step 2: Run test, verify failure**

Run: `pytest tests/chrome_mcp/test_cdp_client.py -v`
Expected: ImportError.

- [ ] **Step 3: Implement REST methods**

```python
# src/cdo/chrome_mcp/cdp_client.py
"""Chrome DevTools Protocol client.

Talks to Chrome's `--remote-debugging-port` HTTP+WebSocket interface.
REST endpoints for target listing/creation/closure; per-target websockets
for sending CDP commands like Page.navigate, Runtime.evaluate, etc.

Stateless across calls — each tool invocation opens its own client.
"""

from __future__ import annotations

import json as _json
from urllib.parse import quote

import httpx

from cdo.chrome_mcp.config import ChromeConfig


class CdpClient:
    def __init__(self, cfg: ChromeConfig):
        self._cfg = cfg

    async def list_tabs(self) -> list[dict]:
        async with httpx.AsyncClient(timeout=self._cfg.connect_timeout) as http:
            r = await http.get(f"{self._cfg.cdp_url}/json")
            r.raise_for_status()
            data = r.json()
        return [t for t in data if t.get("type") == "page"]

    async def new_tab(self, url: str) -> dict:
        async with httpx.AsyncClient(timeout=self._cfg.connect_timeout) as http:
            r = await http.put(
                f"{self._cfg.cdp_url}/json/new?{quote(url, safe=':/?&=')}")
            r.raise_for_status()
            return r.json()

    async def close_tab(self, tab_id: str) -> None:
        async with httpx.AsyncClient(timeout=self._cfg.connect_timeout) as http:
            r = await http.get(f"{self._cfg.cdp_url}/json/close/{tab_id}")
            # Chrome returns "Target is closing" on success and 404 if
            # already closed — treat both as fine.
            if r.status_code not in (200, 404):
                r.raise_for_status()
```

- [ ] **Step 4: Run test, verify pass**

Run: `pytest tests/chrome_mcp/test_cdp_client.py -v -k "list_tabs or new_tab or close_tab"`
Expected: 3/3 passing.

- [ ] **Step 5: Commit**

```bash
git add src/cdo/chrome_mcp/cdp_client.py tests/chrome_mcp/test_cdp_client.py
git commit -m "feat(chrome_mcp): CdpClient REST methods (list/new/close tabs)"
```

---

### Task A3: CdpClient — Send CDP command over websocket

**Files:**
- Modify: `src/cdo/chrome_mcp/cdp_client.py`
- Modify: `tests/chrome_mcp/test_cdp_client.py`

- [ ] **Step 1: Write failing test for send()**

```python
# Append to tests/chrome_mcp/test_cdp_client.py
from unittest.mock import AsyncMock, patch


async def test_send_command_round_trip(client):
    """send(ws_url, method, params) should connect, send a JSON message
    with auto-incrementing id, and return the matching `result` field."""

    sent_messages: list[str] = []

    class FakeWs:
        async def send(self, msg):
            sent_messages.append(msg)
        async def __aiter__(self):
            # Echo back a result for whichever id was sent.
            yield _json.dumps({"id": 1, "result": {"frameId": "F1"}})
        async def close(self):
            pass

    async def fake_connect(url, **kwargs):
        return FakeWs()

    with patch("cdo.chrome_mcp.cdp_client.websockets.connect",
               new=AsyncMock(side_effect=fake_connect)):
        result = await client.send_command(
            "ws://localhost:9222/devtools/page/abc",
            "Page.navigate",
            {"url": "https://example.com"},
        )
    assert result == {"frameId": "F1"}
    payload = _json.loads(sent_messages[0])
    assert payload["method"] == "Page.navigate"
    assert payload["params"] == {"url": "https://example.com"}
    assert payload["id"] == 1
```

- [ ] **Step 2: Run test, verify failure**

Run: `pytest tests/chrome_mcp/test_cdp_client.py::test_send_command_round_trip -v`
Expected: AttributeError — `send_command` not defined.

- [ ] **Step 3: Add send_command and import websockets**

```python
# Add to src/cdo/chrome_mcp/cdp_client.py top-level imports:
import websockets

# Add to CdpClient class:
    async def send_command(
        self, ws_url: str, method: str, params: dict | None = None
    ) -> dict:
        """Open a websocket, send one CDP method call, return its result.

        CDP messages have shape {id, method, params}; responses have
        {id, result} or {id, error}. We use a fixed id=1 since each call
        opens a fresh socket.
        """
        params = params or {}
        async with websockets.connect(ws_url, max_size=10 * 1024 * 1024) as ws:
            await ws.send(_json.dumps(
                {"id": 1, "method": method, "params": params}))
            async for raw in ws:
                msg = _json.loads(raw)
                if msg.get("id") == 1:
                    if "error" in msg:
                        raise RuntimeError(
                            f"CDP {method} failed: {msg['error']}")
                    return msg.get("result", {})
        raise RuntimeError(f"CDP socket closed before response to {method}")
```

- [ ] **Step 4: Run test, verify pass**

Run: `pytest tests/chrome_mcp/test_cdp_client.py -v`
Expected: 4/4 passing.

- [ ] **Step 5: Commit**

```bash
git add src/cdo/chrome_mcp/cdp_client.py tests/chrome_mcp/test_cdp_client.py
git commit -m "feat(chrome_mcp): CdpClient.send_command() over websocket"
```

---

### Task A4: High-level helpers — navigate / get_dom / screenshot / evaluate

**Files:**
- Modify: `src/cdo/chrome_mcp/cdp_client.py`
- Modify: `tests/chrome_mcp/test_cdp_client.py`

- [ ] **Step 1: Write failing tests**

```python
# Append to tests/chrome_mcp/test_cdp_client.py
async def test_navigate_calls_page_navigate(client, monkeypatch):
    captured = []

    async def fake_send(_self, ws_url, method, params=None):
        captured.append((method, params))
        if method == "Page.navigate":
            return {"frameId": "F"}
        if method == "Page.enable":
            return {}
        if method == "DOM.getDocument":
            return {"root": {"nodeId": 1}}
        if method == "DOM.getOuterHTML":
            return {"outerHTML": "<html><body>hi</body></html>"}
        if method == "Page.captureScreenshot":
            return {"data": "iVBORw0KGgo="}
        if method == "Runtime.evaluate":
            return {"result": {"value": 42}}
        return {}

    monkeypatch.setattr(CdpClient, "send_command", fake_send)

    html = await client.get_dom("ws://x/abc")
    assert "<html>" in html
    methods = [m for m, _ in captured]
    assert "Page.enable" in methods
    assert "DOM.getOuterHTML" in methods


async def test_screenshot_returns_bytes(client, monkeypatch):
    async def fake_send(_self, ws_url, method, params=None):
        if method == "Page.captureScreenshot":
            return {"data": "aGVsbG8="}  # b64 "hello"
        return {}
    monkeypatch.setattr(CdpClient, "send_command", fake_send)
    png = await client.screenshot("ws://x/abc")
    assert png == b"hello"


async def test_evaluate_returns_value(client, monkeypatch):
    async def fake_send(_self, ws_url, method, params=None):
        if method == "Runtime.evaluate":
            assert params["expression"] == "1+1"
            return {"result": {"value": 2}}
        return {}
    monkeypatch.setattr(CdpClient, "send_command", fake_send)
    out = await client.evaluate("ws://x/abc", "1+1")
    assert out == 2
```

- [ ] **Step 2: Run tests, verify failure**

Run: `pytest tests/chrome_mcp/test_cdp_client.py -v`
Expected: AttributeError on `get_dom`, `screenshot`, `evaluate`.

- [ ] **Step 3: Implement helpers**

```python
# Add to CdpClient class:
    async def get_dom(self, ws_url: str) -> str:
        """Get the outerHTML of the current page's document.

        Sequence: Page.enable, DOM.getDocument (gets root nodeId),
        DOM.getOuterHTML (returns html string).
        """
        await self.send_command(ws_url, "Page.enable")
        doc = await self.send_command(ws_url, "DOM.getDocument")
        node_id = doc["root"]["nodeId"]
        result = await self.send_command(
            ws_url, "DOM.getOuterHTML", {"nodeId": node_id})
        return result["outerHTML"]

    async def screenshot(self, ws_url: str) -> bytes:
        """Capture a PNG screenshot, return raw bytes."""
        import base64
        result = await self.send_command(ws_url, "Page.captureScreenshot")
        return base64.standard_b64decode(result["data"])

    async def evaluate(self, ws_url: str, expression: str):
        """Evaluate a JS expression in the page context, return its value.

        Uses Runtime.evaluate with returnByValue=true so primitives and
        plain objects come back as JSON. Functions and complex objects
        (non-serializable) return None.
        """
        result = await self.send_command(
            ws_url, "Runtime.evaluate",
            {"expression": expression, "returnByValue": True},
        )
        return result.get("result", {}).get("value")
```

- [ ] **Step 4: Run tests, verify pass**

Run: `pytest tests/chrome_mcp/test_cdp_client.py -v`
Expected: 7/7 passing.

- [ ] **Step 5: Commit**

```bash
git add src/cdo/chrome_mcp/cdp_client.py tests/chrome_mcp/test_cdp_client.py
git commit -m "feat(chrome_mcp): CdpClient.get_dom / screenshot / evaluate"
```

---

### Task A5: MCP server + tool surface

**Files:**
- Create: `src/cdo/chrome_mcp/server.py`
- Create: `src/cdo/chrome_mcp/tools.py`
- Create: `src/cdo/chrome_mcp/__main__.py`
- Create: `tests/chrome_mcp/test_server.py`
- Create: `tests/chrome_mcp/test_tools.py`

- [ ] **Step 1: Write failing tests for tools**

```python
# tests/chrome_mcp/test_tools.py
from unittest.mock import AsyncMock, patch
import pytest


@pytest.fixture
def fake_client():
    client = AsyncMock()
    client.new_tab = AsyncMock(return_value={
        "id": "T1",
        "webSocketDebuggerUrl": "ws://localhost:9222/devtools/page/T1",
    })
    client.close_tab = AsyncMock()
    client.get_dom = AsyncMock(return_value="<html><body>ok</body></html>")
    client.screenshot = AsyncMock(return_value=b"PNG-bytes")
    client.evaluate = AsyncMock(return_value="js-value")
    client.list_tabs = AsyncMock(return_value=[
        {"id": "A", "url": "https://a.com", "title": "A"},
    ])
    return client


@pytest.fixture(autouse=True)
def patch_client(fake_client):
    with patch("cdo.chrome_mcp.tools.client", fake_client):
        yield


async def test_chrome_navigate_returns_dom(fake_client):
    from cdo.chrome_mcp.tools import chrome_navigate
    out = await chrome_navigate.fn("https://example.com")
    assert "<body>ok</body>" in out
    fake_client.new_tab.assert_awaited_once_with("https://example.com")
    fake_client.close_tab.assert_awaited_once_with("T1")


async def test_chrome_screenshot_returns_data_url(fake_client):
    from cdo.chrome_mcp.tools import chrome_screenshot
    out = await chrome_screenshot.fn("https://example.com")
    assert out.startswith("data:image/png;base64,")
    assert "UE5HLWJ5dGVz" in out  # b64 of "PNG-bytes"


async def test_chrome_evaluate_returns_string(fake_client):
    from cdo.chrome_mcp.tools import chrome_evaluate
    out = await chrome_evaluate.fn("https://example.com", "document.title")
    assert "js-value" in out


async def test_chrome_list_tabs(fake_client):
    from cdo.chrome_mcp.tools import chrome_list_tabs
    out = await chrome_list_tabs.fn()
    assert "https://a.com" in out


async def test_chrome_open_close_tab_lifecycle(fake_client):
    from cdo.chrome_mcp.tools import chrome_open_tab, chrome_close_tab
    tab_id = await chrome_open_tab.fn("https://example.com")
    assert tab_id == "T1"
    await chrome_close_tab.fn("T1")
    fake_client.close_tab.assert_awaited_with("T1")


async def test_chrome_navigate_handles_chrome_offline(fake_client):
    fake_client.new_tab = AsyncMock(side_effect=Exception("ECONNREFUSED"))
    from cdo.chrome_mcp.tools import chrome_navigate
    out = await chrome_navigate.fn("https://example.com")
    assert "Chrome" in out
    assert "9222" in out
```

```python
# tests/chrome_mcp/test_server.py
import os
import pytest


def test_server_module_imports_without_chrome_running(monkeypatch):
    """Importing server.py must not require Chrome to be running.
    Connections happen lazily inside tool calls.
    """
    monkeypatch.delenv("CDO_CHROME_MCP_TRANSPORT", raising=False)
    import importlib
    import cdo.chrome_mcp.server as srv
    importlib.reload(srv)
    assert hasattr(srv, "mcp")
    assert hasattr(srv, "client")


def test_unknown_transport_raises(monkeypatch):
    monkeypatch.setenv("CDO_CHROME_MCP_TRANSPORT", "carrier-pigeon")
    import importlib
    import cdo.chrome_mcp.server as srv
    importlib.reload(srv)
    with pytest.raises(ValueError, match="carrier-pigeon"):
        srv.run()
```

- [ ] **Step 2: Run tests, verify failure**

Run: `pytest tests/chrome_mcp/test_tools.py tests/chrome_mcp/test_server.py -v`
Expected: ImportError.

- [ ] **Step 3: Implement server.py + tools.py + __main__.py**

```python
# src/cdo/chrome_mcp/server.py
"""MCP server entry. FastMCP-based; tools defined in tools.py."""

from __future__ import annotations

from mcp.server.fastmcp import FastMCP

from cdo.chrome_mcp.config import ChromeConfig
from cdo.chrome_mcp.cdp_client import CdpClient

mcp = FastMCP("cdo-chrome")
_config = ChromeConfig.from_env()
client = CdpClient(_config)


def run() -> None:
    """Run the MCP server. stdio by default; SSE when
    CDO_CHROME_MCP_TRANSPORT=sse (used by the LaunchAgent)."""
    import os
    from cdo.chrome_mcp import tools  # noqa: F401  (registers tools)

    transport = os.environ.get("CDO_CHROME_MCP_TRANSPORT", "stdio")
    if transport == "stdio":
        mcp.run()
    elif transport == "sse":
        port = int(os.environ.get("CDO_CHROME_MCP_PORT", "9379"))
        mcp.settings.host = os.environ.get("CDO_CHROME_MCP_HOST", "127.0.0.1")
        mcp.settings.port = port
        mcp.run(transport="sse")
    else:
        raise ValueError(
            f"unknown CDO_CHROME_MCP_TRANSPORT: {transport!r} "
            f"(expected 'stdio' or 'sse')"
        )
```

```python
# src/cdo/chrome_mcp/tools.py
"""MCP tool definitions for Chrome control.

Stateless per-tool tabs by default (open + use + close), with an
explicit chrome_open_tab/chrome_close_tab pair for stateful workflows.
"""

from __future__ import annotations

import base64
import json

from cdo.chrome_mcp.server import client, mcp


def _connection_error(detail: object) -> str:
    return (
        f"Chrome is not reachable at {client._cfg.cdp_url}: {detail}. "
        f"Start Chrome with `--remote-debugging-port=9222` "
        f"(or set CDO_CHROME_MCP_CDP_URL to a different port)."
    )


@mcp.tool()
async def chrome_navigate(url: str) -> str:
    """Open URL in a new Chrome tab, return the rendered DOM as HTML, close.

    Use when you want page content reflecting JavaScript execution
    (SPAs, dynamic content). For static HTML, plain HTTP fetching may
    be cheaper.
    """
    try:
        tab = await client.new_tab(url)
    except Exception as e:
        return _connection_error(e)
    try:
        return await client.get_dom(tab["webSocketDebuggerUrl"])
    finally:
        await client.close_tab(tab["id"])


@mcp.tool()
async def chrome_get_dom(url: str) -> str:
    """Alias for chrome_navigate. Open URL, return HTML, close."""
    return await chrome_navigate.fn(url)


@mcp.tool()
async def chrome_screenshot(url: str) -> str:
    """Open URL in a new tab, capture a PNG screenshot, return as data URL."""
    try:
        tab = await client.new_tab(url)
    except Exception as e:
        return _connection_error(e)
    try:
        png = await client.screenshot(tab["webSocketDebuggerUrl"])
        b64 = base64.standard_b64encode(png).decode()
        return f"data:image/png;base64,{b64}"
    finally:
        await client.close_tab(tab["id"])


@mcp.tool()
async def chrome_evaluate(url: str, expression: str) -> str:
    """Open URL, evaluate a JS expression in the page, return JSON result.

    The expression must return a JSON-serializable value (primitives,
    plain objects, arrays). Returns "null" for non-serializable results.
    """
    try:
        tab = await client.new_tab(url)
    except Exception as e:
        return _connection_error(e)
    try:
        value = await client.evaluate(
            tab["webSocketDebuggerUrl"], expression)
        return json.dumps(value)
    finally:
        await client.close_tab(tab["id"])


@mcp.tool()
async def chrome_list_tabs() -> str:
    """List all open Chrome tabs as JSON: [{id, url, title}, ...]."""
    try:
        tabs = await client.list_tabs()
    except Exception as e:
        return _connection_error(e)
    return json.dumps([
        {"id": t["id"], "url": t.get("url", ""), "title": t.get("title", "")}
        for t in tabs
    ], indent=2)


@mcp.tool()
async def chrome_open_tab(url: str) -> str:
    """Open a persistent tab and return its tab_id (for stateful sessions).

    Pair with chrome_close_tab(tab_id). For one-shot navigation prefer
    chrome_navigate which auto-closes.
    """
    try:
        tab = await client.new_tab(url)
        return tab["id"]
    except Exception as e:
        return _connection_error(e)


@mcp.tool()
async def chrome_close_tab(tab_id: str) -> str:
    """Close a previously-opened persistent tab. Idempotent."""
    try:
        await client.close_tab(tab_id)
        return f"closed {tab_id}"
    except Exception as e:
        return _connection_error(e)
```

```python
# src/cdo/chrome_mcp/__main__.py
from cdo.chrome_mcp.server import run
run()
```

- [ ] **Step 4: Run all chrome_mcp tests**

Run: `pytest tests/chrome_mcp/ -v`
Expected: 13/13 passing (2 config + 4 cdp client REST + 1 cdp send + 3 cdp helpers + 6 tools + 2 server).

- [ ] **Step 5: Commit**

```bash
git add src/cdo/chrome_mcp/server.py src/cdo/chrome_mcp/tools.py \
        src/cdo/chrome_mcp/__main__.py \
        tests/chrome_mcp/test_server.py tests/chrome_mcp/test_tools.py
git commit -m "feat(chrome_mcp): FastMCP server + 7 chrome_* tools (navigate/dom/screenshot/evaluate/list/open/close)"
```

---

### Task A6: Installer integration — ChromeMcpLaunchAgentPaths

**Files:**
- Modify: `src/cdo/installer.py`
- Modify: `tests/test_installer.py` (or create `tests/test_installer_chrome_mcp.py`)

- [ ] **Step 1: Write failing tests**

```python
# tests/test_installer_chrome_mcp.py
from pathlib import Path
from cdo import installer


def test_chrome_mcp_launch_agent_paths_default():
    paths = installer.ChromeMcpLaunchAgentPaths()
    assert paths.plist_file.name == "com.cdo.chrome-mcp.plist"


def test_write_chrome_mcp_launch_agent(tmp_path):
    paths = installer.ChromeMcpLaunchAgentPaths(base_dir=tmp_path)
    installer.write_chrome_mcp_launch_agent(
        paths, cdo_chrome_mcp_exec_path="/usr/local/bin/cdo-chrome-mcp",
        port=9379)
    contents = paths.plist_file.read_text()
    assert "<string>com.cdo.chrome-mcp</string>" in contents
    assert "/usr/local/bin/cdo-chrome-mcp" in contents
    assert "<key>CDO_CHROME_MCP_TRANSPORT</key>" in contents
    assert "<string>sse</string>" in contents
    assert "<key>CDO_CHROME_MCP_PORT</key>" in contents
    assert "<string>9379</string>" in contents


def test_remove_chrome_mcp_launch_agent_idempotent(tmp_path):
    paths = installer.ChromeMcpLaunchAgentPaths(base_dir=tmp_path)
    # No-op when absent
    installer.remove_chrome_mcp_launch_agent(paths)
    # Write then remove
    installer.write_chrome_mcp_launch_agent(
        paths, cdo_chrome_mcp_exec_path="/x/y", port=9379)
    assert paths.plist_file.exists()
    installer.remove_chrome_mcp_launch_agent(paths)
    assert not paths.plist_file.exists()
```

- [ ] **Step 2: Run tests, verify failure**

Run: `pytest tests/test_installer_chrome_mcp.py -v`
Expected: AttributeError on ChromeMcpLaunchAgentPaths.

- [ ] **Step 3: Add ChromeMcpLaunchAgentPaths and helpers to installer.py**

Append to `src/cdo/installer.py` (after the WebMcp helpers):

```python
_CHROME_MCP_LAUNCH_AGENT_LABEL = "com.cdo.chrome-mcp"


@dataclass
class ChromeMcpLaunchAgentPaths:
    """Filesystem layout for the cdo-chrome-mcp LaunchAgent .plist."""

    base_dir: Path = field(default_factory=_default_launch_agent_dir)

    @property
    def plist_file(self) -> Path:
        return self.base_dir / f"{_CHROME_MCP_LAUNCH_AGENT_LABEL}.plist"


def write_chrome_mcp_launch_agent(
    paths: ChromeMcpLaunchAgentPaths, *, cdo_chrome_mcp_exec_path: str,
    port: int = 9379,
) -> None:
    """Write a LaunchAgent .plist that runs cdo-chrome-mcp as SSE on `port`."""
    paths.base_dir.mkdir(parents=True, exist_ok=True)
    log_dir = Path.home() / "Library" / "Logs" / "cdo"
    log_dir.mkdir(parents=True, exist_ok=True)
    plist = f"""\
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key>
    <string>{_CHROME_MCP_LAUNCH_AGENT_LABEL}</string>
    <key>ProgramArguments</key>
    <array>
        <string>{cdo_chrome_mcp_exec_path}</string>
    </array>
    <key>EnvironmentVariables</key>
    <dict>
        <key>CDO_CHROME_MCP_TRANSPORT</key>
        <string>sse</string>
        <key>CDO_CHROME_MCP_PORT</key>
        <string>{port}</string>
    </dict>
    <key>RunAtLoad</key>
    <true/>
    <key>KeepAlive</key>
    <true/>
    <key>StandardOutPath</key>
    <string>{log_dir}/chrome-mcp.log</string>
    <key>StandardErrorPath</key>
    <string>{log_dir}/chrome-mcp.err.log</string>
</dict>
</plist>
"""
    paths.plist_file.write_text(plist)


def remove_chrome_mcp_launch_agent(paths: ChromeMcpLaunchAgentPaths) -> None:
    if paths.plist_file.exists():
        paths.plist_file.unlink()


def load_chrome_mcp_launch_agent(paths: ChromeMcpLaunchAgentPaths) -> None:
    subprocess.run(
        ["launchctl", "load", "-w", str(paths.plist_file)], check=False,
    )


def unload_chrome_mcp_launch_agent(paths: ChromeMcpLaunchAgentPaths) -> None:
    if paths.plist_file.exists():
        subprocess.run(
            ["launchctl", "unload", "-w", str(paths.plist_file)], check=False,
        )
```

- [ ] **Step 4: Run tests, verify pass**

Run: `pytest tests/test_installer_chrome_mcp.py -v`
Expected: 3/3 passing.

- [ ] **Step 5: Commit**

```bash
git add src/cdo/installer.py tests/test_installer_chrome_mcp.py
git commit -m "feat(installer): ChromeMcpLaunchAgentPaths + write/remove/load/unload helpers"
```

---

### Task A7: pyproject.toml — script entry + dep

**Files:**
- Modify: `pyproject.toml`

- [ ] **Step 1: Add cdo-chrome-mcp script + websockets dep**

Edit `pyproject.toml`:

```toml
# Under [project] dependencies, add:
    "websockets>=12.0",

# Under [project.scripts], add:
cdo-chrome-mcp = "cdo.chrome_mcp:main"
```

- [ ] **Step 2: Reinstall**

Run: `uv pip install -e ".[dev]"`
Expected: succeeds, websockets resolved.

- [ ] **Step 3: Verify the script entry**

Run: `which cdo-chrome-mcp && cdo-chrome-mcp --help 2>&1 | head -5 || true`
Expected: path under .venv/bin, may fail to start without Chrome (acceptable — proves entry point resolves).

- [ ] **Step 4: Commit**

```bash
git add pyproject.toml uv.lock
git commit -m "feat(pyproject): cdo-chrome-mcp script + websockets dep"
```

---

## Phase B: Mac MCP

### Task B1: MacConfig + Runner skeleton

**Files:**
- Create: `src/cdo/mac_mcp/__init__.py`
- Create: `src/cdo/mac_mcp/config.py`
- Create: `src/cdo/mac_mcp/runner.py`
- Create: `tests/mac_mcp/__init__.py`
- Create: `tests/mac_mcp/test_config.py`
- Create: `tests/mac_mcp/test_runner.py`

- [ ] **Step 1: Write failing tests**

```python
# tests/mac_mcp/test_config.py
from cdo.mac_mcp.config import MacConfig


def test_safe_mode_default(monkeypatch):
    monkeypatch.delenv("CDO_MAC_MCP_DANGER_MODE", raising=False)
    cfg = MacConfig.from_env()
    assert cfg.danger_mode is False


def test_danger_mode_explicit_opt_in(monkeypatch):
    monkeypatch.setenv("CDO_MAC_MCP_DANGER_MODE", "1")
    cfg = MacConfig.from_env()
    assert cfg.danger_mode is True
```

```python
# tests/mac_mcp/test_runner.py
from unittest.mock import patch, MagicMock
import subprocess

from cdo.mac_mcp.runner import run_subprocess


def test_run_subprocess_returns_stdout():
    with patch("subprocess.run", return_value=MagicMock(
            returncode=0, stdout="hello\n", stderr="")) as mock:
        out = run_subprocess(["echo", "hello"])
    assert out == "hello"
    mock.assert_called_once()


def test_run_subprocess_raises_on_failure():
    with patch("subprocess.run", return_value=MagicMock(
            returncode=1, stdout="", stderr="boom")):
        try:
            run_subprocess(["false"])
        except RuntimeError as e:
            assert "boom" in str(e)
        else:
            raise AssertionError("expected RuntimeError")


def test_run_subprocess_timeout():
    def raises_timeout(*a, **kw):
        raise subprocess.TimeoutExpired(cmd=a[0], timeout=kw.get("timeout"))
    with patch("subprocess.run", side_effect=raises_timeout):
        try:
            run_subprocess(["sleep", "10"], timeout=0.1)
        except RuntimeError as e:
            assert "timed out" in str(e).lower()
        else:
            raise AssertionError("expected RuntimeError")
```

- [ ] **Step 2: Run tests, verify failure**

Run: `pytest tests/mac_mcp/test_config.py tests/mac_mcp/test_runner.py -v`
Expected: ImportError.

- [ ] **Step 3: Implement config and runner**

```python
# src/cdo/mac_mcp/__init__.py
"""cdo-mac-mcp: MCP server for macOS automation via osascript (safe mode)."""
from cdo.mac_mcp.server import run as main
__all__ = ["main"]
```

```python
# src/cdo/mac_mcp/config.py
"""Configuration for cdo-mac-mcp.

danger_mode: when False (the default), only the fixed allowlist of safe
tools is registered. When True, additional tools like
mac_run_applescript and mac_send_keys are exposed. Future: gate via
this single switch only — don't sprinkle env vars per tool.
"""
from __future__ import annotations
import os
from dataclasses import dataclass


@dataclass(frozen=True)
class MacConfig:
    danger_mode: bool = False

    @classmethod
    def from_env(cls) -> "MacConfig":
        return cls(
            danger_mode=os.environ.get(
                "CDO_MAC_MCP_DANGER_MODE", "0") in ("1", "true", "yes"),
        )
```

```python
# src/cdo/mac_mcp/runner.py
"""subprocess wrapper for osascript / pbcopy / pbpaste / open / say.

Always uses subprocess.run (not Popen+communicate) for simplicity,
with a default 10s timeout to prevent hanging tools (e.g. an osascript
that triggers a permission dialog).
"""
from __future__ import annotations
import subprocess


def run_subprocess(
    argv: list[str],
    *,
    input_text: str | None = None,
    timeout: float = 10.0,
) -> str:
    """Run a command, return stdout. Raise RuntimeError on non-zero exit
    or timeout, with stderr/details in the message.
    """
    try:
        result = subprocess.run(
            argv,
            input=input_text,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired:
        raise RuntimeError(
            f"command timed out after {timeout}s: {' '.join(argv)}")
    if result.returncode != 0:
        raise RuntimeError(
            f"command failed (exit {result.returncode}): "
            f"{result.stderr.strip() or result.stdout.strip()}")
    return result.stdout.rstrip("\n")
```

- [ ] **Step 4: Run tests, verify pass**

Run: `pytest tests/mac_mcp/test_config.py tests/mac_mcp/test_runner.py -v`
Expected: 5/5 passing.

- [ ] **Step 5: Commit**

```bash
git add src/cdo/mac_mcp/__init__.py src/cdo/mac_mcp/config.py \
        src/cdo/mac_mcp/runner.py tests/mac_mcp/__init__.py \
        tests/mac_mcp/test_config.py tests/mac_mcp/test_runner.py
git commit -m "feat(mac_mcp): MacConfig (safe by default) + run_subprocess wrapper"
```

---

### Task B2: Tools — clipboard, notification, open_app, open_url

**Files:**
- Create: `src/cdo/mac_mcp/server.py`
- Create: `src/cdo/mac_mcp/tools.py`
- Create: `src/cdo/mac_mcp/__main__.py`
- Create: `tests/mac_mcp/test_tools.py`

- [ ] **Step 1: Write failing tests for clipboard + notification + open_app + open_url**

```python
# tests/mac_mcp/test_tools.py
from unittest.mock import patch
import pytest


@pytest.fixture(autouse=True)
def reset_runner_patches():
    yield


async def test_mac_clipboard_read():
    with patch("cdo.mac_mcp.tools.run_subprocess",
               return_value="hello clipboard"):
        from cdo.mac_mcp.tools import mac_clipboard_read
        out = await mac_clipboard_read.fn()
    assert out == "hello clipboard"


async def test_mac_clipboard_write_passes_text_via_stdin():
    captured = {}

    def fake_run(argv, input_text=None, timeout=10.0):
        captured["argv"] = argv
        captured["input_text"] = input_text
        return ""

    with patch("cdo.mac_mcp.tools.run_subprocess", side_effect=fake_run):
        from cdo.mac_mcp.tools import mac_clipboard_write
        await mac_clipboard_write.fn("test text")

    assert captured["argv"] == ["pbcopy"]
    assert captured["input_text"] == "test text"


async def test_mac_notification_uses_osascript():
    captured = {}

    def fake_run(argv, **kw):
        captured["argv"] = argv
        return ""

    with patch("cdo.mac_mcp.tools.run_subprocess", side_effect=fake_run):
        from cdo.mac_mcp.tools import mac_notification
        await mac_notification.fn("Title", "Body", subtitle="Sub")

    assert captured["argv"][0] == "osascript"
    assert captured["argv"][1] == "-e"
    script = captured["argv"][2]
    assert "display notification" in script
    assert '"Body"' in script
    assert '"Title"' in script
    assert '"Sub"' in script


async def test_mac_notification_escapes_quotes():
    """A title containing a double-quote must not break the script."""
    captured = {}

    def fake_run(argv, **kw):
        captured["argv"] = argv
        return ""

    with patch("cdo.mac_mcp.tools.run_subprocess", side_effect=fake_run):
        from cdo.mac_mcp.tools import mac_notification
        await mac_notification.fn('Has "quotes"', "Body")

    script = captured["argv"][2]
    # Embedded quotes must be escaped as \" in AppleScript
    assert 'Has \\"quotes\\"' in script


async def test_mac_open_app():
    captured = {}

    def fake_run(argv, **kw):
        captured["argv"] = argv
        return ""

    with patch("cdo.mac_mcp.tools.run_subprocess", side_effect=fake_run):
        from cdo.mac_mcp.tools import mac_open_app
        await mac_open_app.fn("Safari")

    assert captured["argv"][0] == "osascript"
    assert 'tell application "Safari" to activate' in captured["argv"][2]


async def test_mac_open_url_validates_scheme():
    from cdo.mac_mcp.tools import mac_open_url
    out = await mac_open_url.fn("file:///etc/passwd")
    assert "rejected" in out.lower() or "http" in out


async def test_mac_open_url_accepts_https():
    captured = {}

    def fake_run(argv, **kw):
        captured["argv"] = argv
        return ""

    with patch("cdo.mac_mcp.tools.run_subprocess", side_effect=fake_run):
        from cdo.mac_mcp.tools import mac_open_url
        await mac_open_url.fn("https://example.com")

    assert captured["argv"] == ["open", "https://example.com"]
```

- [ ] **Step 2: Run tests, verify failure**

Run: `pytest tests/mac_mcp/test_tools.py -v`
Expected: ImportError on tools.

- [ ] **Step 3: Implement server + tools**

```python
# src/cdo/mac_mcp/server.py
"""MCP server entry. FastMCP-based; tools defined in tools.py."""
from __future__ import annotations
from mcp.server.fastmcp import FastMCP
from cdo.mac_mcp.config import MacConfig

mcp = FastMCP("cdo-mac")
config = MacConfig.from_env()


def run() -> None:
    import os
    from cdo.mac_mcp import tools  # noqa: F401  (registers tools)

    transport = os.environ.get("CDO_MAC_MCP_TRANSPORT", "stdio")
    if transport == "stdio":
        mcp.run()
    elif transport == "sse":
        port = int(os.environ.get("CDO_MAC_MCP_PORT", "9380"))
        mcp.settings.host = os.environ.get("CDO_MAC_MCP_HOST", "127.0.0.1")
        mcp.settings.port = port
        mcp.run(transport="sse")
    else:
        raise ValueError(
            f"unknown CDO_MAC_MCP_TRANSPORT: {transport!r} "
            f"(expected 'stdio' or 'sse')"
        )
```

```python
# src/cdo/mac_mcp/tools.py
"""Safe-mode macOS automation tools.

Rule: every tool here must either be read-only OR have a fixed,
non-data-bearing effect (notification, app activation, URL open,
TTS). No tool takes a file path. No tool runs arbitrary AppleScript
or shell commands.
"""
from __future__ import annotations

from cdo.mac_mcp.runner import run_subprocess
from cdo.mac_mcp.server import mcp


def _applescript_escape(s: str) -> str:
    """Escape a string for safe interpolation into an AppleScript literal.

    AppleScript strings are delimited by double quotes; escape both
    backslashes and double quotes. Newlines stay as-is — AppleScript
    handles them inside a quoted string.
    """
    return s.replace("\\", "\\\\").replace('"', '\\"')


@mcp.tool()
async def mac_clipboard_read() -> str:
    """Return the current clipboard text content (UTF-8, may be empty)."""
    try:
        return run_subprocess(["pbpaste"])
    except RuntimeError as e:
        return f"clipboard read failed: {e}"


@mcp.tool()
async def mac_clipboard_write(text: str) -> str:
    """Write `text` to the clipboard, replacing its current content.

    Returns a short confirmation. Use mac_clipboard_read to verify.
    """
    try:
        run_subprocess(["pbcopy"], input_text=text)
        return f"wrote {len(text)} chars to clipboard"
    except RuntimeError as e:
        return f"clipboard write failed: {e}"


@mcp.tool()
async def mac_notification(title: str, message: str,
                           subtitle: str | None = None) -> str:
    """Display a macOS Notification Center banner.

    Args:
        title: Notification title (top line).
        message: Body text.
        subtitle: Optional subtitle (between title and body).

    Returns a short confirmation; the user will see the banner regardless.
    """
    safe_title = _applescript_escape(title)
    safe_message = _applescript_escape(message)
    if subtitle is not None:
        safe_subtitle = _applescript_escape(subtitle)
        script = (
            f'display notification "{safe_message}" '
            f'with title "{safe_title}" subtitle "{safe_subtitle}"'
        )
    else:
        script = (
            f'display notification "{safe_message}" '
            f'with title "{safe_title}"'
        )
    try:
        run_subprocess(["osascript", "-e", script])
        return "notification posted"
    except RuntimeError as e:
        return f"notification failed: {e}"


@mcp.tool()
async def mac_open_app(app_name: str) -> str:
    """Open or focus a macOS application by name (e.g. 'Safari', 'Finder').

    Equivalent to clicking the app's Dock icon. Does not pass any
    arguments to the app — it just activates it.
    """
    safe = _applescript_escape(app_name)
    script = f'tell application "{safe}" to activate'
    try:
        run_subprocess(["osascript", "-e", script])
        return f"activated {app_name}"
    except RuntimeError as e:
        return f"open_app failed: {e}"


@mcp.tool()
async def mac_open_url(url: str) -> str:
    """Open a URL in the default browser.

    Only http:// and https:// URLs are accepted (other schemes like
    file://, ssh://, x-apple-* could trigger app launches we don't want
    to expose in safe mode).
    """
    if not (url.startswith("http://") or url.startswith("https://")):
        return f"url scheme rejected (only http/https allowed): {url}"
    try:
        run_subprocess(["open", url])
        return f"opened {url}"
    except RuntimeError as e:
        return f"open_url failed: {e}"
```

```python
# src/cdo/mac_mcp/__main__.py
from cdo.mac_mcp.server import run
run()
```

- [ ] **Step 4: Run tests, verify pass**

Run: `pytest tests/mac_mcp/test_tools.py -v`
Expected: 7/7 passing.

- [ ] **Step 5: Commit**

```bash
git add src/cdo/mac_mcp/server.py src/cdo/mac_mcp/tools.py \
        src/cdo/mac_mcp/__main__.py tests/mac_mcp/test_tools.py
git commit -m "feat(mac_mcp): safe-mode tools (clipboard, notification, open_app, open_url) with applescript escaping"
```

---

### Task B3: Tools — list_running_apps, frontmost_app, say, battery, screen_info

**Files:**
- Modify: `src/cdo/mac_mcp/tools.py`
- Modify: `tests/mac_mcp/test_tools.py`

- [ ] **Step 1: Write failing tests**

```python
# Append to tests/mac_mcp/test_tools.py

async def test_mac_list_running_apps_parses():
    fake_output = "Safari, Finder, Mail"  # AppleScript returns comma-list
    with patch("cdo.mac_mcp.tools.run_subprocess", return_value=fake_output):
        from cdo.mac_mcp.tools import mac_list_running_apps
        out = await mac_list_running_apps.fn()
    assert "Safari" in out
    assert "Finder" in out


async def test_mac_get_frontmost_app():
    with patch("cdo.mac_mcp.tools.run_subprocess", return_value="Code"):
        from cdo.mac_mcp.tools import mac_get_frontmost_app
        out = await mac_get_frontmost_app.fn()
    assert out == "Code"


async def test_mac_say_uses_say_command():
    captured = {}

    def fake_run(argv, **kw):
        captured["argv"] = argv
        return ""

    with patch("cdo.mac_mcp.tools.run_subprocess", side_effect=fake_run):
        from cdo.mac_mcp.tools import mac_say
        await mac_say.fn("hello world")

    assert captured["argv"][0] == "say"
    assert captured["argv"][-1] == "hello world"


async def test_mac_say_with_voice_passes_v_flag():
    captured = {}

    def fake_run(argv, **kw):
        captured["argv"] = argv
        return ""

    with patch("cdo.mac_mcp.tools.run_subprocess", side_effect=fake_run):
        from cdo.mac_mcp.tools import mac_say
        await mac_say.fn("hello", voice="Samantha")

    assert "-v" in captured["argv"]
    assert captured["argv"][captured["argv"].index("-v") + 1] == "Samantha"


async def test_mac_battery_status_returns_text():
    fake = ("Now drawing from 'Battery Power'\n"
            " -InternalBattery-0 (id=...): 87%; discharging; ...")
    with patch("cdo.mac_mcp.tools.run_subprocess", return_value=fake):
        from cdo.mac_mcp.tools import mac_battery_status
        out = await mac_battery_status.fn()
    assert "87%" in out


async def test_mac_screen_info_returns_text():
    fake = "Resolution: 2560 x 1600\nMain Display: Yes\n"
    with patch("cdo.mac_mcp.tools.run_subprocess", return_value=fake):
        from cdo.mac_mcp.tools import mac_screen_info
        out = await mac_screen_info.fn()
    assert "2560" in out
```

- [ ] **Step 2: Run tests, verify failure**

Run: `pytest tests/mac_mcp/test_tools.py -v -k "running_apps or frontmost or mac_say or battery or screen"`
Expected: ImportError.

- [ ] **Step 3: Add 5 more tools**

Append to `src/cdo/mac_mcp/tools.py`:

```python
@mcp.tool()
async def mac_list_running_apps() -> str:
    """Return a comma-separated list of currently running app names."""
    script = 'tell application "System Events" to get name of every process where background only is false'
    try:
        return run_subprocess(["osascript", "-e", script])
    except RuntimeError as e:
        return f"list_running_apps failed: {e}"


@mcp.tool()
async def mac_get_frontmost_app() -> str:
    """Return the name of the currently focused (frontmost) application."""
    script = 'tell application "System Events" to get name of first application process whose frontmost is true'
    try:
        return run_subprocess(["osascript", "-e", script])
    except RuntimeError as e:
        return f"get_frontmost_app failed: {e}"


@mcp.tool()
async def mac_say(text: str, voice: str | None = None) -> str:
    """Speak text aloud through the system default audio output.

    Args:
        text: What to say (sent as-is to the `say` command).
        voice: Optional voice name (e.g. "Samantha", "Alex"). Run
            `say -v ?` in Terminal for the full list.
    """
    argv = ["say"]
    if voice:
        argv += ["-v", voice]
    argv.append(text)
    try:
        run_subprocess(argv, timeout=30.0)  # speech can take time
        return "spoken"
    except RuntimeError as e:
        return f"say failed: {e}"


@mcp.tool()
async def mac_battery_status() -> str:
    """Return raw `pmset -g batt` output (battery percentage, AC state,
    estimated remaining time)."""
    try:
        return run_subprocess(["pmset", "-g", "batt"])
    except RuntimeError as e:
        return f"battery_status failed: {e}"


@mcp.tool()
async def mac_screen_info() -> str:
    """Return the macOS display configuration (resolution, etc.).

    Sourced from `system_profiler SPDisplaysDataType` (slow but
    authoritative). Useful for "what monitors does this Mac have?".
    """
    try:
        return run_subprocess(
            ["system_profiler", "SPDisplaysDataType"], timeout=15.0)
    except RuntimeError as e:
        return f"screen_info failed: {e}"
```

- [ ] **Step 4: Run tests, verify pass**

Run: `pytest tests/mac_mcp/test_tools.py -v`
Expected: 13/13 passing total (7 from B2 + 6 from B3).

- [ ] **Step 5: Commit**

```bash
git add src/cdo/mac_mcp/tools.py tests/mac_mcp/test_tools.py
git commit -m "feat(mac_mcp): list_running_apps, frontmost_app, say, battery, screen_info"
```

---

### Task B4: Server transport tests

**Files:**
- Create: `tests/mac_mcp/test_server.py`

- [ ] **Step 1: Write tests**

```python
# tests/mac_mcp/test_server.py
import pytest


def test_server_module_imports(monkeypatch):
    monkeypatch.delenv("CDO_MAC_MCP_TRANSPORT", raising=False)
    import importlib
    import cdo.mac_mcp.server as srv
    importlib.reload(srv)
    assert hasattr(srv, "mcp")


def test_unknown_transport_raises(monkeypatch):
    monkeypatch.setenv("CDO_MAC_MCP_TRANSPORT", "carrier-pigeon")
    import importlib
    import cdo.mac_mcp.server as srv
    importlib.reload(srv)
    with pytest.raises(ValueError, match="carrier-pigeon"):
        srv.run()
```

- [ ] **Step 2: Run, verify pass**

Run: `pytest tests/mac_mcp/test_server.py -v`
Expected: 2/2 passing.

- [ ] **Step 3: Commit**

```bash
git add tests/mac_mcp/test_server.py
git commit -m "test(mac_mcp): server transport selection tests"
```

---

### Task B5: Installer integration — MacMcpLaunchAgentPaths

**Files:**
- Modify: `src/cdo/installer.py`
- Create: `tests/test_installer_mac_mcp.py`

- [ ] **Step 1: Write failing tests**

```python
# tests/test_installer_mac_mcp.py
from cdo import installer


def test_mac_mcp_launch_agent_paths_default():
    paths = installer.MacMcpLaunchAgentPaths()
    assert paths.plist_file.name == "com.cdo.mac-mcp.plist"


def test_write_mac_mcp_launch_agent(tmp_path):
    paths = installer.MacMcpLaunchAgentPaths(base_dir=tmp_path)
    installer.write_mac_mcp_launch_agent(
        paths, cdo_mac_mcp_exec_path="/usr/local/bin/cdo-mac-mcp",
        port=9380)
    contents = paths.plist_file.read_text()
    assert "<string>com.cdo.mac-mcp</string>" in contents
    assert "<key>CDO_MAC_MCP_TRANSPORT</key>" in contents
    assert "<string>9380</string>" in contents
    # safe mode by default — no danger flag in plist
    assert "DANGER_MODE" not in contents


def test_remove_mac_mcp_launch_agent_idempotent(tmp_path):
    paths = installer.MacMcpLaunchAgentPaths(base_dir=tmp_path)
    installer.remove_mac_mcp_launch_agent(paths)  # no-op
    installer.write_mac_mcp_launch_agent(
        paths, cdo_mac_mcp_exec_path="/x/y", port=9380)
    assert paths.plist_file.exists()
    installer.remove_mac_mcp_launch_agent(paths)
    assert not paths.plist_file.exists()
```

- [ ] **Step 2: Run, verify failure**

Run: `pytest tests/test_installer_mac_mcp.py -v`
Expected: AttributeError.

- [ ] **Step 3: Add MacMcpLaunchAgentPaths and helpers**

Append to `src/cdo/installer.py`:

```python
_MAC_MCP_LAUNCH_AGENT_LABEL = "com.cdo.mac-mcp"


@dataclass
class MacMcpLaunchAgentPaths:
    """Filesystem layout for the cdo-mac-mcp LaunchAgent .plist."""

    base_dir: Path = field(default_factory=_default_launch_agent_dir)

    @property
    def plist_file(self) -> Path:
        return self.base_dir / f"{_MAC_MCP_LAUNCH_AGENT_LABEL}.plist"


def write_mac_mcp_launch_agent(
    paths: MacMcpLaunchAgentPaths, *, cdo_mac_mcp_exec_path: str,
    port: int = 9380,
) -> None:
    paths.base_dir.mkdir(parents=True, exist_ok=True)
    log_dir = Path.home() / "Library" / "Logs" / "cdo"
    log_dir.mkdir(parents=True, exist_ok=True)
    plist = f"""\
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key>
    <string>{_MAC_MCP_LAUNCH_AGENT_LABEL}</string>
    <key>ProgramArguments</key>
    <array>
        <string>{cdo_mac_mcp_exec_path}</string>
    </array>
    <key>EnvironmentVariables</key>
    <dict>
        <key>CDO_MAC_MCP_TRANSPORT</key>
        <string>sse</string>
        <key>CDO_MAC_MCP_PORT</key>
        <string>{port}</string>
    </dict>
    <key>RunAtLoad</key>
    <true/>
    <key>KeepAlive</key>
    <true/>
    <key>StandardOutPath</key>
    <string>{log_dir}/mac-mcp.log</string>
    <key>StandardErrorPath</key>
    <string>{log_dir}/mac-mcp.err.log</string>
</dict>
</plist>
"""
    paths.plist_file.write_text(plist)


def remove_mac_mcp_launch_agent(paths: MacMcpLaunchAgentPaths) -> None:
    if paths.plist_file.exists():
        paths.plist_file.unlink()


def load_mac_mcp_launch_agent(paths: MacMcpLaunchAgentPaths) -> None:
    subprocess.run(
        ["launchctl", "load", "-w", str(paths.plist_file)], check=False,
    )


def unload_mac_mcp_launch_agent(paths: MacMcpLaunchAgentPaths) -> None:
    if paths.plist_file.exists():
        subprocess.run(
            ["launchctl", "unload", "-w", str(paths.plist_file)], check=False,
        )
```

- [ ] **Step 4: Run tests, verify pass**

Run: `pytest tests/test_installer_mac_mcp.py -v`
Expected: 3/3 passing.

- [ ] **Step 5: Commit**

```bash
git add src/cdo/installer.py tests/test_installer_mac_mcp.py
git commit -m "feat(installer): MacMcpLaunchAgentPaths + write/remove/load/unload helpers"
```

---

### Task B6: pyproject.toml — cdo-mac-mcp script

**Files:**
- Modify: `pyproject.toml`

- [ ] **Step 1: Add script entry**

In `pyproject.toml` `[project.scripts]`:

```toml
cdo-mac-mcp = "cdo.mac_mcp:main"
```

- [ ] **Step 2: Reinstall and verify**

Run: `uv pip install -e ".[dev]" && which cdo-mac-mcp`
Expected: path under .venv/bin.

- [ ] **Step 3: Commit**

```bash
git add pyproject.toml
git commit -m "feat(pyproject): cdo-mac-mcp script entry"
```

---

## Phase C: Wire both into installer + CLI + docs

### Task C1: CLI install registers all three MCP servers

**Files:**
- Modify: `src/cdo/cli.py`
- Create: `tests/test_cli_install_chrome_mac.py`

- [ ] **Step 1: Write failing tests**

```python
# tests/test_cli_install_chrome_mac.py
"""Verify cdo install writes managedMcpServers with all three entries
(web, chrome, mac) and installs all three LaunchAgents.

These tests run against tmp_path-mocked installer paths so they don't
touch the real filesystem.
"""
import json
from unittest.mock import patch
from pathlib import Path

from click.testing import CliRunner

from cdo.cli import main as cli
from cdo import installer


def test_install_writes_three_managed_mcp_servers(tmp_path, monkeypatch):
    base_dir = tmp_path / "Claude-3p"
    la_dir = tmp_path / "LaunchAgents"

    # Bypass the bootstrap path entirely (assume already bootstrapped)
    monkeypatch.setattr(
        installer, "is_claude3p_bootstrapped", lambda *a, **k: True)
    monkeypatch.setattr(installer, "quit_claude_app", lambda: None)
    monkeypatch.setattr(installer, "open_claude_app", lambda *a, **k: None)
    monkeypatch.setattr(installer, "load_launch_agent", lambda *a: None)
    monkeypatch.setattr(installer, "load_web_mcp_launch_agent", lambda *a: None)
    monkeypatch.setattr(
        installer, "load_chrome_mcp_launch_agent", lambda *a: None)
    monkeypatch.setattr(installer, "load_mac_mcp_launch_agent", lambda *a: None)

    runner = CliRunner()
    result = runner.invoke(cli, [
        "install", "--no-launch",
        "--base-dir", str(base_dir),
        "--launch-agent-dir", str(la_dir),
        "--cdo-exec", "/x/cdo",
    ])
    assert result.exit_code == 0, result.output

    cfg = json.loads((base_dir / "configLibrary"
                      / f"{installer._CONFIG_UUID}.json").read_text())
    names = [m["name"] for m in cfg["managedMcpServers"]]
    assert names == ["cdo-web", "cdo-chrome", "cdo-mac"]
    urls = {m["name"]: m["url"] for m in cfg["managedMcpServers"]}
    assert urls["cdo-chrome"] == "http://127.0.0.1:9379/sse"
    assert urls["cdo-mac"] == "http://127.0.0.1:9380/sse"


def test_install_writes_all_three_launchagent_plists(tmp_path, monkeypatch):
    base_dir = tmp_path / "Claude-3p"
    la_dir = tmp_path / "LaunchAgents"

    monkeypatch.setattr(
        installer, "is_claude3p_bootstrapped", lambda *a, **k: True)
    for name in ("quit_claude_app", "open_claude_app",
                 "load_launch_agent", "load_web_mcp_launch_agent",
                 "load_chrome_mcp_launch_agent", "load_mac_mcp_launch_agent"):
        monkeypatch.setattr(installer, name, lambda *a, **k: None)

    runner = CliRunner()
    result = runner.invoke(cli, [
        "install", "--no-launch",
        "--base-dir", str(base_dir),
        "--launch-agent-dir", str(la_dir),
        "--cdo-exec", "/x/cdo",
    ])
    assert result.exit_code == 0, result.output

    assert (la_dir / "com.cdo.proxy.plist").exists()
    assert (la_dir / "com.cdo.web-mcp.plist").exists()
    assert (la_dir / "com.cdo.chrome-mcp.plist").exists()
    assert (la_dir / "com.cdo.mac-mcp.plist").exists()
```

- [ ] **Step 2: Run, verify failure**

Run: `pytest tests/test_cli_install_chrome_mac.py -v`
Expected: assertion failures (only `cdo-web` registered, only 2 plists exist).

- [ ] **Step 3: Update install command**

In `src/cdo/cli.py`, modify the `install` command's `managed_mcp_servers` list and add the chrome/mac LaunchAgent installation. Replace the existing block starting at "Register cdo-web-mcp INSIDE the gateway config" through the end of the autostart block:

```python
    click.echo(f"Writing Claude-3p config to {paths.config_file}")
    installer.write_claude3p_config(
        paths,
        gateway_url=gateway_url,
        gateway_api_key="cdo",
        managed_mcp_servers=[
            {"name": "cdo-web",    "url": "http://127.0.0.1:9378/sse",
             "transport": "sse"},
            {"name": "cdo-chrome", "url": "http://127.0.0.1:9379/sse",
             "transport": "sse"},
            {"name": "cdo-mac",    "url": "http://127.0.0.1:9380/sse",
             "transport": "sse"},
        ],
    )

    if autostart:
        exec_path = cdo_exec or shutil.which("cdo") or sys.argv[0]
        click.echo(f"Installing LaunchAgent at {la_paths.plist_file}")
        installer.write_launch_agent(la_paths, cdo_exec_path=exec_path)
        installer.load_launch_agent(la_paths)
        click.echo("✓ proxy LaunchAgent loaded")

        # cdo-web-mcp
        web_la = installer.WebMcpLaunchAgentPaths(base_dir=la_paths.base_dir)
        web_exec = shutil.which("cdo-web-mcp") or sys.argv[0]
        installer.write_web_mcp_launch_agent(web_la, cdo_web_mcp_exec_path=web_exec)
        installer.load_web_mcp_launch_agent(web_la)
        click.echo("✓ web-mcp LaunchAgent loaded (port 9378)")

        # cdo-chrome-mcp
        chrome_la = installer.ChromeMcpLaunchAgentPaths(base_dir=la_paths.base_dir)
        chrome_exec = shutil.which("cdo-chrome-mcp") or sys.argv[0]
        installer.write_chrome_mcp_launch_agent(
            chrome_la, cdo_chrome_mcp_exec_path=chrome_exec)
        installer.load_chrome_mcp_launch_agent(chrome_la)
        click.echo("✓ chrome-mcp LaunchAgent loaded (port 9379)")

        # cdo-mac-mcp
        mac_la = installer.MacMcpLaunchAgentPaths(base_dir=la_paths.base_dir)
        mac_exec = shutil.which("cdo-mac-mcp") or sys.argv[0]
        installer.write_mac_mcp_launch_agent(
            mac_la, cdo_mac_mcp_exec_path=mac_exec)
        installer.load_mac_mcp_launch_agent(mac_la)
        click.echo("✓ mac-mcp LaunchAgent loaded (port 9380, safe mode)")
    else:
        click.echo("Skipping LaunchAgent install (--no-autostart)")
```

- [ ] **Step 4: Run, verify pass**

Run: `pytest tests/test_cli_install_chrome_mac.py -v`
Expected: 2/2 passing.

- [ ] **Step 5: Commit**

```bash
git add src/cdo/cli.py tests/test_cli_install_chrome_mac.py
git commit -m "feat(cli): install registers cdo-chrome and cdo-mac in managedMcpServers + LaunchAgents"
```

---

### Task C2: CLI restore unloads all three MCP LaunchAgents

**Files:**
- Modify: `src/cdo/cli.py`
- Create: `tests/test_cli_restore_chrome_mac.py`

- [ ] **Step 1: Write failing test**

```python
# tests/test_cli_restore_chrome_mac.py
from unittest.mock import call, patch
from click.testing import CliRunner

from cdo.cli import main as cli
from cdo import installer


def test_restore_removes_all_four_launchagents(tmp_path, monkeypatch):
    la_dir = tmp_path / "LaunchAgents"
    base_dir = tmp_path / "Claude-3p"
    la_dir.mkdir()
    # Pre-create plists so remove can delete them
    for name in ("com.cdo.proxy.plist", "com.cdo.web-mcp.plist",
                 "com.cdo.chrome-mcp.plist", "com.cdo.mac-mcp.plist"):
        (la_dir / name).write_text("<plist/>")

    monkeypatch.setattr(installer, "quit_claude_app", lambda: None)
    monkeypatch.setattr(installer, "open_claude_app", lambda *a, **k: None)
    for fn in ("unload_launch_agent", "unload_web_mcp_launch_agent",
               "unload_chrome_mcp_launch_agent", "unload_mac_mcp_launch_agent"):
        monkeypatch.setattr(installer, fn, lambda *a, **k: None)

    runner = CliRunner()
    result = runner.invoke(cli, [
        "restore",
        "--base-dir", str(base_dir),
        "--launch-agent-dir", str(la_dir),
    ])
    assert result.exit_code == 0, result.output
    for name in ("com.cdo.proxy.plist", "com.cdo.web-mcp.plist",
                 "com.cdo.chrome-mcp.plist", "com.cdo.mac-mcp.plist"):
        assert not (la_dir / name).exists(), f"{name} should be removed"
```

- [ ] **Step 2: Run, verify failure**

Run: `pytest tests/test_cli_restore_chrome_mac.py -v`

- [ ] **Step 3: Update restore command**

In `src/cdo/cli.py`, after the existing `unload_web_mcp_launch_agent` block, add:

```python
    chrome_mcp_la_paths = installer.ChromeMcpLaunchAgentPaths(
        base_dir=launch_agent_dir or installer._default_launch_agent_dir())
    click.echo("Unloading chrome-mcp LaunchAgent...")
    installer.unload_chrome_mcp_launch_agent(chrome_mcp_la_paths)
    installer.remove_chrome_mcp_launch_agent(chrome_mcp_la_paths)

    mac_mcp_la_paths = installer.MacMcpLaunchAgentPaths(
        base_dir=launch_agent_dir or installer._default_launch_agent_dir())
    click.echo("Unloading mac-mcp LaunchAgent...")
    installer.unload_mac_mcp_launch_agent(mac_mcp_la_paths)
    installer.remove_mac_mcp_launch_agent(mac_mcp_la_paths)
```

- [ ] **Step 4: Run, verify pass**

Run: `pytest tests/test_cli_restore_chrome_mac.py -v`
Expected: 1/1 passing.

- [ ] **Step 5: Commit**

```bash
git add src/cdo/cli.py tests/test_cli_restore_chrome_mac.py
git commit -m "feat(cli): restore unloads chrome-mcp and mac-mcp LaunchAgents"
```

---

### Task C3: Doctor health checks

**Files:**
- Modify: `src/cdo/cli_doctor.py`
- Modify: `tests/test_cli_doctor.py` (or create `tests/test_cli_doctor_mcp.py`)

- [ ] **Step 1: Write failing test**

```python
# tests/test_cli_doctor_mcp.py
from unittest.mock import patch, MagicMock
from click.testing import CliRunner
import httpx

from cdo.cli import main as cli


def test_doctor_reports_chrome_unavailable_when_cdp_down():
    """When Chrome isn't running with --remote-debugging-port,
    doctor should clearly say so without crashing."""

    def fake_get(url, *a, **kw):
        if "9222" in url:
            raise httpx.ConnectError("nope")
        return MagicMock(status_code=200, text="ok")

    runner = CliRunner()
    with patch("httpx.get", side_effect=fake_get):
        result = runner.invoke(cli, ["doctor"])
    assert "Chrome" in result.output or "9222" in result.output


def test_doctor_reports_mac_mcp_status():
    """doctor should mention cdo-mac-mcp's port (9380)."""
    runner = CliRunner()
    with patch("httpx.get", side_effect=httpx.ConnectError("nope")):
        result = runner.invoke(cli, ["doctor"])
    # Doctor mentions both new MCP servers
    assert "9379" in result.output or "chrome-mcp" in result.output
    assert "9380" in result.output or "mac-mcp" in result.output
```

- [ ] **Step 2: Run, verify failure**

Run: `pytest tests/test_cli_doctor_mcp.py -v`

- [ ] **Step 3: Update cli_doctor.py**

(Adapt existing doctor patterns. The doctor already does HTTP-reachability checks on port 9378 / port 8080 — add equivalent checks for 9222 / 9379 / 9380.)

In `src/cdo/cli_doctor.py`, find the existing health-check section and add:

```python
    # cdo-chrome-mcp SSE endpoint
    try:
        r = httpx.get("http://127.0.0.1:9379/sse",
                      timeout=2.0, headers={"Accept": "text/event-stream"})
        if r.status_code == 200:
            click.echo("✓ cdo-chrome-mcp SSE on :9379 reachable")
        else:
            click.echo(f"✗ cdo-chrome-mcp on :9379 returned {r.status_code}")
    except Exception as e:
        click.echo(f"✗ cdo-chrome-mcp on :9379 unreachable: {e}")

    # Chrome DevTools Protocol endpoint
    try:
        r = httpx.get("http://localhost:9222/json/version", timeout=2.0)
        if r.status_code == 200:
            click.echo(
                f"✓ Chrome DevTools at :9222 reachable "
                f"(Browser={r.json().get('Browser','?')})")
        else:
            click.echo(f"✗ Chrome :9222 returned {r.status_code}")
    except Exception:
        click.echo(
            "✗ Chrome not reachable on :9222 — start Chrome with "
            "--remote-debugging-port=9222 to enable cdo-chrome-mcp tools")

    # cdo-mac-mcp SSE endpoint
    try:
        r = httpx.get("http://127.0.0.1:9380/sse",
                      timeout=2.0, headers={"Accept": "text/event-stream"})
        if r.status_code == 200:
            click.echo("✓ cdo-mac-mcp SSE on :9380 reachable (safe mode)")
        else:
            click.echo(f"✗ cdo-mac-mcp on :9380 returned {r.status_code}")
    except Exception as e:
        click.echo(f"✗ cdo-mac-mcp on :9380 unreachable: {e}")
```

- [ ] **Step 4: Run, verify pass**

Run: `pytest tests/test_cli_doctor_mcp.py -v`

- [ ] **Step 5: Commit**

```bash
git add src/cdo/cli_doctor.py tests/test_cli_doctor_mcp.py
git commit -m "feat(doctor): health checks for chrome-mcp (:9379), Chrome CDP (:9222), mac-mcp (:9380)"
```

---

### Task C4: Documentation update

**Files:**
- Modify: `README.md`
- Modify: `docs/ARCHITECTURE.md`
- Modify: `docs/TROUBLESHOOTING.md`
- Modify: `docs/INTERNALS.md` (Chrome CDP usage notes)
- Modify: `CHANGELOG.md`
- Modify: `pyproject.toml` (bump version 0.3.0a0)
- Modify: `src/cdo/__init__.py`

- [ ] **Step 1: Bump version**

In `pyproject.toml`: `version = "0.3.0a0"`
In `src/cdo/__init__.py`: `__version__ = "0.3.0a0"`

- [ ] **Step 2: Add CHANGELOG entry**

Prepend to `CHANGELOG.md`:

```markdown
## [0.3.0a0] — 2026-05-07

### Added
- **`cdo-chrome-mcp`** — MCP server bridging the user's Chrome via DevTools
  Protocol (`localhost:9222`). 7 tools: `chrome_navigate`, `chrome_get_dom`,
  `chrome_screenshot`, `chrome_evaluate`, `chrome_list_tabs`,
  `chrome_open_tab`, `chrome_close_tab`. Runs as SSE on port 9379. Requires
  Chrome started with `--remote-debugging-port=9222`.
- **`cdo-mac-mcp`** — MCP server for macOS automation via osascript
  (safe mode). 10 tools: clipboard read/write, notification, open_app,
  open_url (http/https only), list_running_apps, get_frontmost_app, say,
  battery_status, screen_info. Runs as SSE on port 9380. Future:
  `CDO_MAC_MCP_DANGER_MODE=1` to expose `mac_run_applescript` /
  `mac_send_keys`.
- `installer.ChromeMcpLaunchAgentPaths` + `MacMcpLaunchAgentPaths` with
  the same `write_*` / `remove_*` / `load_*` / `unload_*` helper quartet
  as `WebMcpLaunchAgentPaths`.
- `cdo install` now writes 3 `managedMcpServers` entries (web, chrome,
  mac) and installs all 4 LaunchAgents (proxy + 3 MCP servers).
- `cdo doctor` health-checks ports 9379 / 9222 / 9380.

### Architecture note
Adding two new MCP servers cost ~1 file of installer plumbing each plus
1 plist template each — the `managedMcpServers` array (discovered in
v0.2.0) absorbed the registration cost cleanly.
```

- [ ] **Step 3: Update ARCHITECTURE.md**

Find the existing service-diagram section. Replace the 3-service ASCII diagram with a 5-service version showing:

```
┌──────────────────────────────────────────────────────────────────┐
│                       Claude Desktop (3P)                         │
│            ↑ user-data-dir=~/Library/.../Claude-3p                │
└────────────┬────────────────────┬───────────────────┬─────────────┘
             │ /v1/messages        │ /sse              │ /sse
             ▼                     ▼                   ▼
    ┌────────────────┐   ┌────────────────┐   ┌──────────────────┐
    │ cdo (proxy)    │   │ cdo-web-mcp    │   │ cdo-chrome-mcp   │
    │  :8080         │   │  :9378         │   │  :9379           │
    └────────┬───────┘   └────────┬───────┘   └────────┬─────────┘
             │                    │                     │ CDP
             ▼                    ▼                     ▼
       ┌────────────┐      ┌────────────┐       ┌────────────┐
       │  Ollama    │      │  camofox   │       │  Chrome    │
       │  :11434    │      │  :9377     │       │  :9222     │
       └────────────┘      └────────────┘       └────────────┘

                 │ /sse
                 ▼
        ┌────────────────┐
        │ cdo-mac-mcp    │
        │  :9380         │ → osascript / pbcopy / pbpaste / open
        └────────────────┘
```

Add a paragraph explaining: each MCP server is a separately-launched process (one LaunchAgent per server); they share nothing but the gateway-config registration; all run on `127.0.0.1` so traffic never leaves the machine.

- [ ] **Step 4: Update TROUBLESHOOTING.md**

Add new sections:

```markdown
## "chrome_navigate fails: Chrome is not reachable on :9222"

You need to start Chrome with the DevTools Protocol enabled:

    open -na 'Google Chrome' --args --remote-debugging-port=9222

Note `-n` (new instance) — running Chrome can't be retrofitted with
this flag; you have to relaunch it. Verify with:

    curl -s http://localhost:9222/json/version

Setting this on permanent: edit your shell rc to alias `chrome='open -na Google\ Chrome --args --remote-debugging-port=9222'`,
or wrap it in a LaunchAgent of your own if you want it always-on.

## "mac_open_url returned 'url scheme rejected'"

In safe mode, only `http://` and `https://` URLs are accepted. To open
`file://`, `ssh://`, `x-apple-*`, etc., set `CDO_MAC_MCP_DANGER_MODE=1`
in `~/Library/LaunchAgents/com.cdo.mac-mcp.plist` and reload the agent —
but understand you're now exposing arbitrary `open` calls to the model.
```

- [ ] **Step 5: Update README.md feature matrix**

Find the "What works" table and add three rows under "Web search":

| Feature                                | Status                                  |
|----------------------------------------|-----------------------------------------|
| Browser control (Chrome via CDP)       | Works — start Chrome with `--remote-debugging-port=9222` |
| macOS automation (clipboard, notifications, app control) | Works — safe-mode allowlist (10 tools) |
| Arbitrary AppleScript / keystroke injection | Disabled by default; opt-in via `CDO_MAC_MCP_DANGER_MODE=1` |

Add a tools section:

```markdown
### Available tools

cdo registers **20+ MCP tools** with Claude Desktop, served by three local MCP servers:

- **cdo-web-mcp** — `web_search`, `fetch_page`, `screenshot` (via camofox-browser)
- **cdo-chrome-mcp** — `chrome_navigate`, `chrome_get_dom`, `chrome_screenshot`, `chrome_evaluate`, `chrome_list_tabs`, `chrome_open_tab`, `chrome_close_tab` (via your real Chrome with `--remote-debugging-port=9222`)
- **cdo-mac-mcp** — `mac_clipboard_read/write`, `mac_notification`, `mac_open_app`, `mac_open_url`, `mac_list_running_apps`, `mac_get_frontmost_app`, `mac_say`, `mac_battery_status`, `mac_screen_info` (via osascript, safe-mode allowlist)
```

- [ ] **Step 6: Run full test suite**

Run: `pytest -q`
Expected: all green (178 baseline + ~30–35 new tests).

- [ ] **Step 7: Smoke-test cdo --version**

Run: `uv pip install -e ".[dev]" && cdo --version`
Expected: `cdo, version 0.3.0a0`.

- [ ] **Step 8: Commit + tag**

```bash
git add README.md CHANGELOG.md docs/ARCHITECTURE.md docs/TROUBLESHOOTING.md \
        docs/INTERNALS.md pyproject.toml src/cdo/__init__.py
git commit -m "docs(0.3.0a0): document chrome-mcp and mac-mcp; bump version"
git tag -a v0.3.0a0 -m "v0.3.0a0: Chrome (CDP) and macOS (osascript safe-mode) MCP servers"
```

---

## Self-Review Checklist

- [ ] All ~14 tasks have complete code blocks (no TODO/TBD/placeholders)
- [ ] All env var names follow `CDO_<SERVICE>_MCP_*` pattern
- [ ] Port assignments are non-conflicting: 8080 (proxy), 9378 (web), 9379 (chrome), 9380 (mac); plus user-managed 9222 (Chrome CDP) and 9377 (camofox)
- [ ] Plist labels are non-conflicting: `com.cdo.proxy`, `com.cdo.web-mcp`, `com.cdo.chrome-mcp`, `com.cdo.mac-mcp`
- [ ] Tests follow existing patterns (respx for httpx, AsyncMock for async clients, click.testing.CliRunner for CLI)
- [ ] Restore is fully symmetric (every install side-effect has a remove)
- [ ] Safe-mode allowlist truly contains only safe tools (no path arguments, no arbitrary code)
- [ ] AppleScript escaping is tested for embedded quotes
- [ ] CDP `Page.captureScreenshot` returns base64 (we decode it correctly)
- [ ] `chrome_evaluate` uses `returnByValue: true` so non-serializable results return None instead of crashing
- [ ] Documentation updates name actual ports/labels/files

## Execution Handoff

Plan complete. Recommended execution: **subagent-driven-development** — each task is independent, has explicit failing-test → minimal-impl → passing-test discipline, and the reviewer cycles will catch silent failures (especially in C1/C2 where the install-script changes are easy to mis-merge).
