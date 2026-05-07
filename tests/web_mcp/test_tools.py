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
