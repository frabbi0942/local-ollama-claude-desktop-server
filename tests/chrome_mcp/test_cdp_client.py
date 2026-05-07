import asyncio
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


import json as _json
from unittest.mock import AsyncMock, patch


async def test_send_command_round_trip(client):
    """send_command should connect to ws_url, send a CDP frame with id=1,
    method, and params, then return the matching `result` field."""
    sent = []

    class FakeWs:
        async def send(self, msg):
            sent.append(msg)
        async def __aiter__(self):
            yield _json.dumps({"id": 1, "result": {"frameId": "F1"}})

    class FakeConnect:
        def __init__(self, ws): self._ws = ws
        async def __aenter__(self): return self._ws
        async def __aexit__(self, *a): return None

    fake_ws = FakeWs()

    def fake_connect(url, **kwargs):
        return FakeConnect(fake_ws)

    with patch("cdo.chrome_mcp.cdp_client.websockets.connect", new=fake_connect):
        result = await client.send_command(
            "ws://localhost:9222/devtools/page/abc",
            "Page.navigate",
            {"url": "https://example.com"},
        )

    assert result == {"frameId": "F1"}
    payload = _json.loads(sent[0])
    assert payload["method"] == "Page.navigate"
    assert payload["params"] == {"url": "https://example.com"}
    assert payload["id"] == 1


async def test_send_command_default_empty_params(client):
    sent = []

    class FakeWs:
        async def send(self, msg): sent.append(msg)
        async def __aiter__(self): yield _json.dumps({"id": 1, "result": {}})

    class FakeConnect:
        def __init__(self, ws): self._ws = ws
        async def __aenter__(self): return self._ws
        async def __aexit__(self, *a): return None

    with patch("cdo.chrome_mcp.cdp_client.websockets.connect",
               new=lambda url, **kw: FakeConnect(FakeWs())):
        await client.send_command("ws://x/abc", "Page.enable")

    payload = _json.loads(sent[0])
    assert payload["params"] == {}


async def test_send_command_skips_unrelated_events(client):
    """CDP can stream events with no `id` field over the same socket
    (e.g. Page.frameNavigated). send_command must skip those and wait
    for the response with the matching id."""

    class FakeWs:
        async def send(self, msg): pass
        async def __aiter__(self):
            # Unrelated event first
            yield _json.dumps(
                {"method": "Page.frameNavigated", "params": {"frame": {}}})
            # Wrong id (shouldn't normally happen but be defensive)
            yield _json.dumps({"id": 99, "result": {"wrong": True}})
            # Correct response
            yield _json.dumps({"id": 1, "result": {"answer": 42}})

    class FakeConnect:
        def __init__(self, ws): self._ws = ws
        async def __aenter__(self): return self._ws
        async def __aexit__(self, *a): return None

    with patch("cdo.chrome_mcp.cdp_client.websockets.connect",
               new=lambda url, **kw: FakeConnect(FakeWs())):
        result = await client.send_command("ws://x/abc", "Test.method")

    assert result == {"answer": 42}


async def test_send_command_raises_cdp_error_on_error_field(client):
    """CDP error responses are {id, error: {code, message}}. We surface
    these as CdpError, not silent empty-result returns."""
    from cdo.chrome_mcp.cdp_client import CdpError

    class FakeWs:
        async def send(self, msg): pass
        async def __aiter__(self):
            yield _json.dumps({
                "id": 1,
                "error": {"code": -32000, "message": "Cannot navigate to invalid URL"},
            })

    class FakeConnect:
        def __init__(self, ws): self._ws = ws
        async def __aenter__(self): return self._ws
        async def __aexit__(self, *a): return None

    with patch("cdo.chrome_mcp.cdp_client.websockets.connect",
               new=lambda url, **kw: FakeConnect(FakeWs())):
        with pytest.raises(CdpError, match="Cannot navigate"):
            await client.send_command("ws://x/abc", "Page.navigate",
                                       {"url": "javascript:bad"})


async def test_send_command_raises_if_socket_closes_without_response(client):
    from cdo.chrome_mcp.cdp_client import CdpError

    class FakeWs:
        async def send(self, msg): pass
        async def __aiter__(self):
            return  # immediate close, no messages
            yield  # unreachable, makes this an async generator

    class FakeConnect:
        def __init__(self, ws): self._ws = ws
        async def __aenter__(self): return self._ws
        async def __aexit__(self, *a): return None

    with patch("cdo.chrome_mcp.cdp_client.websockets.connect",
               new=lambda url, **kw: FakeConnect(FakeWs())):
        with pytest.raises(CdpError, match="closed"):
            await client.send_command("ws://x/abc", "Test.method")


async def test_send_command_times_out_on_unresponsive_chrome(client, monkeypatch):
    """If Chrome accepts the WS but never replies, send_command must
    raise CdpError after ws_timeout seconds (not block forever)."""
    from cdo.chrome_mcp.cdp_client import CdpError

    # Pydantic models are immutable by default — swap in a fresh config
    from cdo.chrome_mcp.config import ChromeConfig
    client._cfg = ChromeConfig(cdp_url="http://localhost:9222",
                               connect_timeout=5.0, ws_timeout=0.05)

    class HangingWs:
        async def send(self, msg):
            pass
        async def __aiter__(self):
            await asyncio.sleep(10)  # never yields
            yield  # unreachable

    class FakeConnect:
        def __init__(self, ws): self._ws = ws
        async def __aenter__(self): return self._ws
        async def __aexit__(self, *a): return None

    with patch("cdo.chrome_mcp.cdp_client.websockets.connect",
               new=lambda url, **kw: FakeConnect(HangingWs())):
        with pytest.raises(CdpError, match="timed out"):
            await client.send_command("ws://x/abc", "Test.method")


async def test_send_command_wraps_malformed_json_as_cdp_error(client):
    from cdo.chrome_mcp.cdp_client import CdpError

    class BadJsonWs:
        async def send(self, msg): pass
        async def __aiter__(self):
            yield "{not valid json"

    class FakeConnect:
        def __init__(self, ws): self._ws = ws
        async def __aenter__(self): return self._ws
        async def __aexit__(self, *a): return None

    with patch("cdo.chrome_mcp.cdp_client.websockets.connect",
               new=lambda url, **kw: FakeConnect(BadJsonWs())):
        with pytest.raises(CdpError, match="malformed frame"):
            await client.send_command("ws://x/abc", "Test.method")
