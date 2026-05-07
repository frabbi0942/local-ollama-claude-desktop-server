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


async def test_chrome_navigate_returns_dom(fake_client):
    from cdo.chrome_mcp.tools import chrome_navigate
    out = await chrome_navigate("https://example.com")
    assert "<body>ok</body>" in out
    fake_client.new_tab.assert_awaited_once_with("https://example.com")
    # Tab is intentionally LEFT OPEN — user wants to see the page.
    fake_client.close_tab.assert_not_awaited()


async def test_chrome_navigate_leaves_tab_open_on_get_dom_failure(fake_client):
    """Even when get_dom errors, the tab stays open. The user opened it
    deliberately; closing it would surprise them."""
    fake_client.get_dom = AsyncMock(side_effect=Exception("DOM error"))
    from cdo.chrome_mcp.tools import chrome_navigate
    out = await chrome_navigate("https://example.com")
    assert "DOM error" in out or "failed" in out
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
