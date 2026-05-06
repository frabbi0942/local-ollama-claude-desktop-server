import json

import respx
from fastapi.testclient import TestClient

from cdo.config import Config
from cdo.server import create_app


def _ollama_stream_lines(*items: dict) -> str:
    return "".join(json.dumps(it) + "\n" for it in items)


def test_non_streaming_text_chat():
    cfg = Config()
    cfg.aliases = {"claude-opus-4-7": "qwen3:32b"}
    app = create_app(cfg)
    body = _ollama_stream_lines(
        {"model": "qwen3:32b",
         "message": {"role": "assistant", "content": "Hi there"},
         "done": False},
        {"model": "qwen3:32b",
         "message": {"role": "assistant", "content": ""},
         "done": True, "done_reason": "stop"},
    )
    with respx.mock(base_url=cfg.ollama.base_url) as mock:
        mock.post("/api/chat").respond(200, content=body)
        client = TestClient(app)
        resp = client.post("/v1/messages", json={
            "model": "claude-opus-4-7",
            "messages": [{"role": "user", "content": "Hi"}],
            "max_tokens": 100,
        })
        assert resp.status_code == 200
        out = resp.json()
        assert out["type"] == "message"
        assert out["role"] == "assistant"
        assert out["content"][0]["type"] == "text"
        assert out["content"][0]["text"] == "Hi there"
        assert out["stop_reason"] == "end_turn"
        assert out["model"] == "claude-opus-4-7"


def test_streaming_text_chat():
    cfg = Config()
    cfg.aliases = {"claude-opus-4-7": "qwen3:32b"}
    app = create_app(cfg)
    body = _ollama_stream_lines(
        {"model": "qwen3:32b",
         "message": {"role": "assistant", "content": "Hi"},
         "done": False},
        {"model": "qwen3:32b",
         "message": {"role": "assistant", "content": " there"},
         "done": False},
        {"model": "qwen3:32b",
         "message": {"role": "assistant", "content": ""},
         "done": True, "done_reason": "stop"},
    )
    with respx.mock(base_url=cfg.ollama.base_url) as mock:
        mock.post("/api/chat").respond(200, content=body)
        client = TestClient(app)
        with client.stream("POST", "/v1/messages", json={
            "model": "claude-opus-4-7",
            "messages": [{"role": "user", "content": "Hi"}],
            "max_tokens": 100,
            "stream": True,
        }) as resp:
            assert resp.status_code == 200
            assert resp.headers["content-type"].startswith("text/event-stream")
            payload = resp.read().decode()
    # Verify SSE framing
    assert "event: message_start" in payload
    assert "event: content_block_start" in payload
    assert "event: content_block_delta" in payload
    assert "event: content_block_stop" in payload
    assert "event: message_delta" in payload
    assert "event: message_stop" in payload


def test_streaming_with_thinking_block():
    cfg = Config()
    cfg.aliases = {"claude-opus-4-7": "qwen3:32b"}
    app = create_app(cfg)
    body = _ollama_stream_lines(
        {"model": "qwen3:32b",
         "message": {"role": "assistant", "content": "<think>plan</think>final"},
         "done": False},
        {"model": "qwen3:32b",
         "message": {"role": "assistant", "content": ""},
         "done": True, "done_reason": "stop"},
    )
    with respx.mock(base_url=cfg.ollama.base_url) as mock:
        mock.post("/api/chat").respond(200, content=body)
        client = TestClient(app)
        with client.stream("POST", "/v1/messages", json={
            "model": "claude-opus-4-7",
            "messages": [{"role": "user", "content": "Hi"}],
            "max_tokens": 100,
            "stream": True,
        }) as resp:
            payload = resp.read().decode()
    # We should see two block_start events: thinking then text.
    assert payload.count("\"type\": \"thinking\"") >= 1
    assert "\"thinking_delta\"" in payload
    assert "\"text_delta\"" in payload


def test_streaming_tool_use():
    cfg = Config()
    cfg.aliases = {"claude-opus-4-7": "qwen3:32b"}
    app = create_app(cfg)
    body = _ollama_stream_lines(
        {"model": "qwen3:32b",
         "message": {"role": "assistant", "content": "",
                     "tool_calls": [{"id": "call_xyz",
                                     "function": {"name": "get_weather",
                                                  "arguments": {"city": "Tokyo"}}}]},
         "done": True, "done_reason": "stop"},
    )
    with respx.mock(base_url=cfg.ollama.base_url) as mock:
        mock.post("/api/chat").respond(200, content=body)
        client = TestClient(app)
        with client.stream("POST", "/v1/messages", json={
            "model": "claude-opus-4-7",
            "messages": [{"role": "user", "content": "weather?"}],
            "max_tokens": 100,
            "stream": True,
            "tools": [{"name": "get_weather",
                       "description": "x",
                       "input_schema": {"type": "object",
                                        "properties": {"city": {"type": "string"}}}}],
        }) as resp:
            payload = resp.read().decode()
    assert "\"type\": \"tool_use\"" in payload
    assert "toolu_call_xyz" in payload
    assert "\"stop_reason\": \"tool_use\"" in payload


def test_invalid_request_returns_anthropic_error():
    cfg = Config()
    app = create_app(cfg)
    client = TestClient(app)
    # max_tokens missing — Pydantic should reject.
    resp = client.post("/v1/messages", json={
        "model": "claude-opus-4-7",
        "messages": [],
    })
    assert resp.status_code == 400
    body = resp.json()
    assert body["error"]["type"] == "invalid_request_error"


def test_streaming_emits_error_event_when_ollama_unreachable():
    import httpx
    cfg = Config()
    cfg.aliases = {"claude-opus-4-7": "qwen3:32b"}
    app = create_app(cfg)
    with respx.mock(base_url=cfg.ollama.base_url) as mock:
        mock.post("/api/chat").mock(side_effect=httpx.ConnectError("refused"))
        client = TestClient(app)
        with client.stream("POST", "/v1/messages", json={
            "model": "claude-opus-4-7",
            "messages": [{"role": "user", "content": "hi"}],
            "max_tokens": 100,
            "stream": True,
        }) as resp:
            assert resp.status_code == 200
            payload = resp.read().decode()
    # An error event must appear in the SSE body.
    assert "event: error" in payload
    assert "\"type\": \"api_error\"" in payload


def test_image_with_non_vision_model_raises():
    cfg = Config()
    cfg.aliases = {"claude-opus-4-7": "qwen3:32b"}  # not vision-capable
    app = create_app(cfg)
    with respx.mock(base_url=cfg.ollama.base_url) as mock:
        mock.post("/api/show").respond(
            200, json={"capabilities": ["completion", "tools"]})
        client = TestClient(app)
        resp = client.post("/v1/messages", json={
            "model": "claude-opus-4-7",
            "messages": [{"role": "user", "content": [
                {"type": "image",
                 "source": {"type": "base64",
                            "media_type": "image/png",
                            "data": "iVBORw0KGgo="}}]}],
            "max_tokens": 100,
        })
        assert resp.status_code == 400
        body = resp.json()
        assert body["error"]["type"] == "invalid_request_error"
        assert "vision" in body["error"]["message"].lower()
