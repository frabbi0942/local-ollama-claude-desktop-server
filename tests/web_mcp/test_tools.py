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
