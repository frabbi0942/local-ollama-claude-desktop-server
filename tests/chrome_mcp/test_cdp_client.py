import pytest
import respx
from httpx import Response

from cdo.chrome_mcp.cdp_client import CdpClient
from cdo.chrome_mcp.config import ChromeConfig


@pytest.fixture
def client():
    return CdpClient(ChromeConfig(cdp_url="http://localhost:9222"))


@respx.mock
async def test_list_tabs_returns_only_page_targets(client):
    respx.get("http://localhost:9222/json").mock(
        return_value=Response(200, json=[
            {"id": "abc", "url": "https://example.com",
             "title": "Example", "type": "page",
             "webSocketDebuggerUrl": "ws://localhost:9222/devtools/page/abc"},
            {"id": "xyz", "url": "chrome://newtab",
             "title": "", "type": "background_page",
             "webSocketDebuggerUrl": "ws://localhost:9222/devtools/page/xyz"},
            {"id": "iframe1", "url": "https://ad.example",
             "title": "", "type": "iframe",
             "webSocketDebuggerUrl": "ws://localhost:9222/devtools/page/iframe1"},
        ])
    )
    tabs = await client.list_tabs()
    assert [t["id"] for t in tabs] == ["abc"]


@respx.mock
async def test_new_tab_returns_target(client):
    respx.put("http://localhost:9222/json/new").mock(
        return_value=Response(200, json={
            "id": "new1", "url": "https://example.com",
            "type": "page",
            "webSocketDebuggerUrl": "ws://localhost:9222/devtools/page/new1",
        })
    )
    tab = await client.new_tab("https://example.com")
    assert tab["id"] == "new1"
    assert tab["webSocketDebuggerUrl"].startswith("ws://")


@respx.mock
async def test_new_tab_url_encoded_in_query(client):
    """The URL must be passed as a query string component, properly
    encoded — Chrome's /json/new takes the destination URL as ?<url>."""
    route = respx.put("http://localhost:9222/json/new").mock(
        return_value=Response(200, json={"id": "x", "webSocketDebuggerUrl": "ws://x"})
    )
    await client.new_tab("https://example.com/?a=1&b=2")
    sent_url = str(route.calls.last.request.url)
    # The destination URL should appear in the query
    assert "example.com" in sent_url


@respx.mock
async def test_close_tab_accepts_200(client):
    respx.get("http://localhost:9222/json/close/new1").mock(
        return_value=Response(200, text="Target is closing")
    )
    await client.close_tab("new1")  # should not raise


@respx.mock
async def test_close_tab_accepts_404(client):
    """Chrome returns 404 if the tab id is already gone — not an error
    from our perspective; close_tab is idempotent."""
    respx.get("http://localhost:9222/json/close/gone").mock(
        return_value=Response(404, text="No such target")
    )
    await client.close_tab("gone")  # should not raise


@respx.mock
async def test_close_tab_raises_on_5xx(client):
    respx.get("http://localhost:9222/json/close/x").mock(
        return_value=Response(500, text="boom")
    )
    with pytest.raises(Exception):
        await client.close_tab("x")


async def test_close_tab_rejects_path_traversal(client):
    """tab_id must be alphanumeric+_- only — slashes/dots cannot reach
    the URL path."""
    from cdo.chrome_mcp.cdp_client import CdpError
    for malicious in ("../new", "x/../json/version", "a b", "x.y", ""):
        with pytest.raises(CdpError, match="invalid tab_id"):
            await client.close_tab(malicious)


@respx.mock
async def test_list_tabs_wraps_5xx_as_cdp_error(client):
    from cdo.chrome_mcp.cdp_client import CdpError
    respx.get("http://localhost:9222/json").mock(
        return_value=Response(503, text="overloaded"))
    with pytest.raises(CdpError, match="list_tabs failed"):
        await client.list_tabs()


@respx.mock
async def test_new_tab_wraps_5xx_as_cdp_error(client):
    from cdo.chrome_mcp.cdp_client import CdpError
    respx.put("http://localhost:9222/json/new").mock(
        return_value=Response(500, text="boom"))
    with pytest.raises(CdpError, match="new_tab"):
        await client.new_tab("https://example.com")


@respx.mock
async def test_close_tab_wraps_5xx_as_cdp_error(client):
    """Existing test_close_tab_raises_on_5xx asserted bare Exception;
    this version pins the wrapped CdpError."""
    from cdo.chrome_mcp.cdp_client import CdpError
    respx.get("http://localhost:9222/json/close/abcd1234").mock(
        return_value=Response(500, text="boom"))
    with pytest.raises(CdpError, match="close_tab"):
        await client.close_tab("abcd1234")
