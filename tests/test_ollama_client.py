import json

import httpx
import pytest
import respx

from cdo.errors import ModelNotInstalled, OllamaUnreachable
from cdo.models_types import OllamaChatChunk, OllamaChatRequest, OllamaMessage
from cdo.ollama_client import OllamaClient

BASE = "http://127.0.0.1:11434"


@pytest.mark.asyncio
async def test_list_models():
    with respx.mock(base_url=BASE) as mock:
        mock.get("/api/tags").respond(
            200,
            json={"models": [
                {"name": "qwen3:32b", "size": 20_000_000_000},
                {"name": "gemma3:12b", "size": 8_000_000_000},
            ]},
        )
        client = OllamaClient(BASE)
        models = await client.list_models()
        assert [m["name"] for m in models] == ["qwen3:32b", "gemma3:12b"]


@pytest.mark.asyncio
async def test_show_model_caches_per_tag():
    with respx.mock(base_url=BASE) as mock:
        route = mock.post("/api/show").respond(
            200, json={"capabilities": ["completion", "tools", "vision"]}
        )
        client = OllamaClient(BASE)
        first = await client.show_model("qwen3:32b")
        second = await client.show_model("qwen3:32b")
        assert first == second
        # Cache hit means only ONE network call total.
        assert route.call_count == 1


@pytest.mark.asyncio
async def test_show_model_404_raises_model_not_installed():
    with respx.mock(base_url=BASE) as mock:
        mock.post("/api/show").respond(404, json={"error": "model not found"})
        client = OllamaClient(BASE)
        with pytest.raises(ModelNotInstalled):
            await client.show_model("qwen99:bogus")


@pytest.mark.asyncio
async def test_chat_stream_yields_parsed_chunks():
    body_lines = [
        json.dumps({"model": "qwen3:32b",
                    "message": {"role": "assistant", "content": "Hi"},
                    "done": False}) + "\n",
        json.dumps({"model": "qwen3:32b",
                    "message": {"role": "assistant", "content": " there"},
                    "done": False}) + "\n",
        json.dumps({"model": "qwen3:32b",
                    "message": {"role": "assistant", "content": ""},
                    "done": True, "done_reason": "stop"}) + "\n",
    ]
    with respx.mock(base_url=BASE) as mock:
        mock.post("/api/chat").respond(200, content="".join(body_lines))
        client = OllamaClient(BASE)
        req = OllamaChatRequest(
            model="qwen3:32b",
            messages=[OllamaMessage(role="user", content="hi")],
            stream=True,
        )
        chunks = []
        async for chunk in client.stream_chat(req):
            chunks.append(chunk)
        assert len(chunks) == 3
        assert isinstance(chunks[0], OllamaChatChunk)
        assert chunks[0].message.content == "Hi"
        assert chunks[2].done is True


@pytest.mark.asyncio
async def test_unreachable_ollama_raises_friendly_error():
    with respx.mock(base_url=BASE) as mock:
        mock.get("/api/tags").mock(side_effect=httpx.ConnectError("refused"))
        client = OllamaClient(BASE)
        with pytest.raises(OllamaUnreachable):
            await client.list_models()


@pytest.mark.asyncio
async def test_show_model_unreachable_raises_friendly_error():
    with respx.mock(base_url=BASE) as mock:
        mock.post("/api/show").mock(side_effect=httpx.ConnectError("refused"))
        client = OllamaClient(BASE)
        with pytest.raises(OllamaUnreachable):
            await client.show_model("qwen3:32b")


@pytest.mark.asyncio
async def test_stream_chat_unreachable_raises_friendly_error():
    with respx.mock(base_url=BASE) as mock:
        mock.post("/api/chat").mock(side_effect=httpx.ConnectError("refused"))
        client = OllamaClient(BASE)
        req = OllamaChatRequest(
            model="qwen3:32b",
            messages=[OllamaMessage(role="user", content="hi")],
            stream=True,
        )
        with pytest.raises(OllamaUnreachable):
            async for _ in client.stream_chat(req):
                pass


@pytest.mark.asyncio
async def test_read_timeout_raises_friendly_error():
    with respx.mock(base_url=BASE) as mock:
        mock.get("/api/tags").mock(side_effect=httpx.ReadTimeout("slow"))
        client = OllamaClient(BASE)
        with pytest.raises(OllamaUnreachable):
            await client.list_models()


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


@pytest.mark.asyncio
async def test_model_supports_uses_user_supplied_vision_family():
    """A model whose family is in the user's extra_vision_families should be
    detected as vision-capable on the heuristic path."""
    with respx.mock(base_url=BASE) as mock:
        mock.post("/api/show").respond(200, json={"details": {}})
        client = OllamaClient(
            BASE,
            extra_vision_families=["bakllava", "internvl"],
        )
        assert await client.model_supports("bakllava:7b", "vision") is True


@pytest.mark.asyncio
async def test_model_supports_uses_user_supplied_tool_family():
    with respx.mock(base_url=BASE) as mock:
        mock.post("/api/show").respond(200, json={"details": {}})
        client = OllamaClient(
            BASE,
            extra_tool_families=["mistral-small"],
        )
        assert await client.model_supports("mistral-small:24b", "tools") is True


@pytest.mark.asyncio
async def test_model_supports_extra_families_normalized_to_lowercase():
    """User config may have casing inconsistencies — the lookup must be
    case-insensitive on the user-supplied extras (matching how built-ins work)."""
    with respx.mock(base_url=BASE) as mock:
        mock.post("/api/show").respond(200, json={"details": {}})
        client = OllamaClient(BASE, extra_vision_families=["BAKLLAVA"])
        assert await client.model_supports("bakllava:7b", "vision") is True
