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


@pytest.mark.asyncio
async def test_close_tab_swallows_transport_error():
    """Regression: close_tab must not raise when camofox is unreachable —
    callers wrap it in try/finally and a raise here would mask the
    original exception."""
    with respx.mock(base_url=BASE) as mock:
        mock.delete("/tabs/tab-abc").mock(side_effect=httpx.ConnectError("x"))
        # Must not raise.
        await _client().close_tab("tab-abc")


@pytest.mark.asyncio
async def test_open_tab_raises_when_response_missing_tab_id():
    """Regression: a 200 with unexpected body shape used to return an
    empty string, causing later /tabs//snapshot calls to 404 mysteriously.
    Now raises CamofoxError immediately."""
    with respx.mock(base_url=BASE) as mock:
        mock.post("/tabs/open").respond(200, json={"unexpected": "shape"})
        with pytest.raises(CamofoxError, match="missing tabId"):
            await _client().open_tab("https://example.com")
