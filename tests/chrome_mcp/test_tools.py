"""Tests for chrome_mcp tool functions.

The tools call into a module-level `client` (CdpClient instance) at
src/cdo/chrome_mcp/server.py. We patch that attribute to inject an
AsyncMock so we don't need a real Chrome at test time.

Note: FastMCP 1.x @mcp.tool() returns the plain async function, so
tools are called directly (not via a .fn attribute).
"""
from unittest.mock import AsyncMock, patch

import pytest


@pytest.fixture
def fake_client():
    c = AsyncMock()
    c._cfg = AsyncMock()
    c._cfg.cdp_url = "http://localhost:9222"
    c.new_tab = AsyncMock(return_value={
        "id": "T1",
        "webSocketDebuggerUrl": "ws://localhost:9222/devtools/page/T1",
    })
    c.close_tab = AsyncMock()
    c.get_text = AsyncMock(return_value="visible text content")
    c.get_dom = AsyncMock(return_value="<html><body>ok</body></html>")
    c.screenshot = AsyncMock(return_value=b"PNG-bytes")
    c.evaluate = AsyncMock(return_value="js-value")
    c.list_tabs = AsyncMock(return_value=[
        {"id": "A", "url": "https://a.com", "title": "A", "type": "page",
         "webSocketDebuggerUrl": "ws://x/A"},
    ])
    return c


@pytest.fixture(autouse=True)
def patch_module_client(fake_client):
    with patch("cdo.chrome_mcp.tools.client", fake_client):
        yield


async def test_chrome_navigate_returns_text_not_html(fake_client):
    """chrome_navigate should return body.innerText (light) NOT outerHTML
    (heavy). Heavy sites blow up local model context windows."""
    from cdo.chrome_mcp.tools import chrome_navigate
    out = await chrome_navigate("https://example.com")
    assert out == "visible text content"
    fake_client.new_tab.assert_awaited_once_with("https://example.com")
    fake_client.get_text.assert_awaited()  # text path
    fake_client.get_dom.assert_not_awaited()  # NOT HTML path
    fake_client.close_tab.assert_not_awaited()


async def test_chrome_navigate_leaves_tab_open_on_get_text_failure(fake_client):
    """Even when get_text errors, the tab stays open. User opened it
    deliberately; closing it would surprise them."""
    fake_client.get_text = AsyncMock(side_effect=Exception("text error"))
    from cdo.chrome_mcp.tools import chrome_navigate
    out = await chrome_navigate("https://example.com")
    assert "text error" in out or "failed" in out
    fake_client.close_tab.assert_not_awaited()


async def test_chrome_get_html_returns_full_outerhtml(fake_client):
    """chrome_get_html (separate tool) is the explicit HTML path —
    use sparingly for heavy sites."""
    from cdo.chrome_mcp.tools import chrome_get_html
    out = await chrome_get_html("https://example.com")
    assert "<body>ok</body>" in out
    fake_client.get_dom.assert_awaited()  # HTML path
    fake_client.close_tab.assert_not_awaited()


async def test_chrome_screenshot_leaves_tab_open(fake_client):
    from cdo.chrome_mcp.tools import chrome_screenshot
    await chrome_screenshot("https://example.com")
    fake_client.close_tab.assert_not_awaited()


async def test_chrome_evaluate_leaves_tab_open(fake_client):
    from cdo.chrome_mcp.tools import chrome_evaluate
    await chrome_evaluate("https://example.com", "document.title")
    fake_client.close_tab.assert_not_awaited()


async def test_chrome_screenshot_returns_data_url(fake_client):
    from cdo.chrome_mcp.tools import chrome_screenshot
    out = await chrome_screenshot("https://example.com")
    assert out.startswith("data:image/png;base64,")
    # b64 of "PNG-bytes" = "UE5HLWJ5dGVz"
    assert "UE5HLWJ5dGVz" in out


async def test_chrome_evaluate_returns_json(fake_client):
    from cdo.chrome_mcp.tools import chrome_evaluate
    out = await chrome_evaluate("https://example.com", "document.title")
    # We JSON-stringify the value
    assert out == '"js-value"'


async def test_chrome_list_tabs(fake_client):
    from cdo.chrome_mcp.tools import chrome_list_tabs
    out = await chrome_list_tabs()
    assert "https://a.com" in out
    assert '"id": "A"' in out


async def test_chrome_open_tab_returns_id(fake_client):
    from cdo.chrome_mcp.tools import chrome_open_tab
    tab_id = await chrome_open_tab("https://example.com")
    assert tab_id == "T1"


async def test_chrome_close_tab(fake_client):
    from cdo.chrome_mcp.tools import chrome_close_tab
    out = await chrome_close_tab("T1")
    assert "closed" in out
    fake_client.close_tab.assert_awaited_with("T1")


async def test_chrome_navigate_handles_chrome_offline(fake_client):
    fake_client.new_tab = AsyncMock(side_effect=Exception("ECONNREFUSED"))
    from cdo.chrome_mcp.tools import chrome_navigate
    out = await chrome_navigate("https://example.com")
    # Friendly error mentioning the CDP URL and the --remote-debugging-port hint
    assert "9222" in out or "remote-debugging-port" in out




async def test_chrome_list_tabs_skips_entries_missing_id(fake_client):
    fake_client.list_tabs = AsyncMock(return_value=[
        {"id": "ok", "url": "https://a.com", "title": "A", "type": "page"},
        {"url": "https://no-id.com", "title": "no id"},          # missing id
    ])
    from cdo.chrome_mcp.tools import chrome_list_tabs
    out = await chrome_list_tabs()
    # Should include the ok tab; should NOT include "no-id.com"; should NOT raise
    assert '"id": "ok"' in out
    assert "no-id.com" not in out


async def test_chrome_list_tabs_handles_chrome_offline(fake_client):
    fake_client.list_tabs = AsyncMock(side_effect=Exception("ECONNREFUSED"))
    from cdo.chrome_mcp.tools import chrome_list_tabs
    out = await chrome_list_tabs()
    assert "9222" in out or "Chrome" in out


async def test_chrome_navigate_reuses_existing_tab_for_same_url(fake_client):
    """When chrome_navigate is called twice with the same URL, the
    second call should NOT open a new tab — it should reuse the existing
    one."""
    fake_client.list_tabs = AsyncMock(return_value=[
        {"id": "EXISTING", "url": "https://example.com",
         "title": "Example", "type": "page",
         "webSocketDebuggerUrl": "ws://localhost:9222/devtools/page/EXISTING"},
    ])
    from cdo.chrome_mcp.tools import chrome_navigate
    out = await chrome_navigate("https://example.com")
    assert out == "visible text content"
    # No new_tab call — we reused
    fake_client.new_tab.assert_not_awaited()
    fake_client.list_tabs.assert_awaited()


async def test_chrome_navigate_creates_tab_when_url_not_open(fake_client):
    """If no tab matches, fall back to new_tab (existing behavior)."""
    fake_client.list_tabs = AsyncMock(return_value=[
        {"id": "OTHER", "url": "https://other.com", "type": "page",
         "webSocketDebuggerUrl": "ws://x/OTHER"},
    ])
    from cdo.chrome_mcp.tools import chrome_navigate
    await chrome_navigate("https://example.com")
    fake_client.new_tab.assert_awaited_once_with("https://example.com")


async def test_chrome_navigate_creates_tab_when_list_tabs_fails(fake_client):
    """If list_tabs raises (transient CDP issue), still try to open
    a new tab — don't break the tool entirely."""
    fake_client.list_tabs = AsyncMock(side_effect=Exception("CDP hiccup"))
    from cdo.chrome_mcp.tools import chrome_navigate
    out = await chrome_navigate("https://example.com")
    assert out == "visible text content"
    fake_client.new_tab.assert_awaited_once_with("https://example.com")


async def test_chrome_evaluate_reuses_existing_tab(fake_client):
    """Same reuse behavior for chrome_evaluate."""
    fake_client.list_tabs = AsyncMock(return_value=[
        {"id": "EXISTING", "url": "https://example.com", "type": "page",
         "webSocketDebuggerUrl": "ws://x/EXISTING"},
    ])
    from cdo.chrome_mcp.tools import chrome_evaluate
    await chrome_evaluate("https://example.com", "document.title")
    fake_client.new_tab.assert_not_awaited()


async def test_chrome_screenshot_reuses_existing_tab(fake_client):
    fake_client.list_tabs = AsyncMock(return_value=[
        {"id": "EXISTING", "url": "https://example.com", "type": "page",
         "webSocketDebuggerUrl": "ws://x/EXISTING"},
    ])
    from cdo.chrome_mcp.tools import chrome_screenshot
    await chrome_screenshot("https://example.com")
    fake_client.new_tab.assert_not_awaited()


async def test_chrome_evaluate_reuses_tab_after_spa_url_drift(fake_client):
    """Model navigates to /ai/image, the
    SPA pushes ?model=... onto the tab via history.pushState, then a
    follow-up chrome_evaluate(SAME url) must reuse that tab — not open
    a duplicate. Pre-fix, exact-string match in _find_or_create_tab
    failed here and a new tab was created on every call."""
    fake_client.list_tabs = AsyncMock(return_value=[
        {"id": "EXISTING",
         "url": "https://higgsfield.ai/ai/image?model=nano-banana-pro",
         "type": "page",
         "webSocketDebuggerUrl": "ws://x/EXISTING"},
    ])
    from cdo.chrome_mcp.tools import chrome_evaluate
    await chrome_evaluate("https://higgsfield.ai/ai/image", "document.title")
    fake_client.new_tab.assert_not_awaited()


async def test_chrome_evaluate_does_not_reuse_when_passed_query_differs(fake_client):
    """Counterpart to the SPA-drift test: when the model EXPLICITLY
    asks for a specific query string, a tab on the same path with a
    different query is NOT the same tab. We must open a new one."""
    fake_client.list_tabs = AsyncMock(return_value=[
        {"id": "EXISTING",
         "url": "https://example.com/search?q=A",
         "type": "page",
         "webSocketDebuggerUrl": "ws://x/EXISTING"},
    ])
    from cdo.chrome_mcp.tools import chrome_evaluate
    await chrome_evaluate("https://example.com/search?q=B", "document.title")
    fake_client.new_tab.assert_awaited_once_with("https://example.com/search?q=B")


async def test_chrome_open_tab_always_opens_new(fake_client):
    """chrome_open_tab is the explicit 'open a new tab' tool — it should
    NOT reuse, even if a tab with the same URL already exists. The model
    chose this tool deliberately when it wants a fresh tab."""
    fake_client.list_tabs = AsyncMock(return_value=[
        {"id": "EXISTING", "url": "https://example.com", "type": "page",
         "webSocketDebuggerUrl": "ws://x/EXISTING"},
    ])
    from cdo.chrome_mcp.tools import chrome_open_tab
    tab_id = await chrome_open_tab("https://example.com")
    # new_tab was called (no reuse)
    fake_client.new_tab.assert_awaited_once_with("https://example.com")
    assert tab_id == "T1"  # the fixture's new_tab return
