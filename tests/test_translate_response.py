from collections.abc import AsyncIterator

import pytest

from cdo.models_types import OllamaChatChunk, OllamaMessage, OllamaToolCall
from cdo.translate.response import from_ollama_stream


async def _stream(*chunks: OllamaChatChunk) -> AsyncIterator[OllamaChatChunk]:
    for c in chunks:
        yield c


def _chunk(content: str = "", *, done: bool = False, done_reason: str | None = None,
           tool_calls: list[OllamaToolCall] | None = None) -> OllamaChatChunk:
    return OllamaChatChunk(
        model="qwen3:32b",
        message=OllamaMessage(role="assistant", content=content,
                              tool_calls=tool_calls),
        done=done,
        done_reason=done_reason,
    )


@pytest.mark.asyncio
async def test_simple_text_stream_emits_correct_event_sequence():
    stream = _stream(
        _chunk("Hi"),
        _chunk(" there"),
        _chunk(done=True, done_reason="stop"),
    )
    events = []
    async for evt in from_ollama_stream(stream, model_alias="claude-opus-4-7"):
        events.append(evt)

    types = [e["type"] for e in events]
    assert types[0] == "message_start"
    assert types[1] == "content_block_start"
    assert events[1]["content_block"]["type"] == "text"
    text_deltas = [
        e["delta"]["text"] for e in events
        if e["type"] == "content_block_delta" and e["delta"]["type"] == "text_delta"
    ]
    assert "".join(text_deltas) == "Hi there"
    assert events[-2]["type"] == "message_delta"
    assert events[-2]["delta"]["stop_reason"] == "end_turn"
    assert events[-1]["type"] == "message_stop"


@pytest.mark.asyncio
async def test_thinking_block_emits_separate_thinking_then_text_blocks():
    stream = _stream(
        _chunk("<think>thoughts</think>final"),
        _chunk(done=True, done_reason="stop"),
    )
    events = []
    async for evt in from_ollama_stream(stream, model_alias="claude-opus-4-7"):
        events.append(evt)

    starts = [e for e in events if e["type"] == "content_block_start"]
    assert starts[0]["content_block"]["type"] == "thinking"
    assert starts[1]["content_block"]["type"] == "text"

    thinking_deltas = "".join(
        e["delta"]["thinking"] for e in events
        if e["type"] == "content_block_delta"
        and e["delta"]["type"] == "thinking_delta"
    )
    text_deltas = "".join(
        e["delta"]["text"] for e in events
        if e["type"] == "content_block_delta"
        and e["delta"]["type"] == "text_delta"
    )
    assert thinking_deltas == "thoughts"
    assert text_deltas == "final"


@pytest.mark.asyncio
async def test_tool_use_block_emitted_with_toolu_prefix():
    stream = _stream(
        _chunk(
            done=True, done_reason="stop",
            tool_calls=[OllamaToolCall(
                id="call_abc", function={"name": "get_weather",
                                         "arguments": {"city": "Tokyo"}})],
        ),
    )
    events = []
    async for evt in from_ollama_stream(stream, model_alias="claude-opus-4-7"):
        events.append(evt)

    tu_starts = [e for e in events if e["type"] == "content_block_start"
                 and e["content_block"]["type"] == "tool_use"]
    assert len(tu_starts) == 1
    assert tu_starts[0]["content_block"]["id"] == "toolu_call_abc"
    assert tu_starts[0]["content_block"]["name"] == "get_weather"

    deltas = [e for e in events if e["type"] == "content_block_delta"
              and e["delta"]["type"] == "input_json_delta"]
    combined = "".join(d["delta"]["partial_json"] for d in deltas)
    import json
    assert json.loads(combined) == {"city": "Tokyo"}

    md = [e for e in events if e["type"] == "message_delta"][0]
    assert md["delta"]["stop_reason"] == "tool_use"


@pytest.mark.asyncio
async def test_message_id_starts_with_msg_prefix():
    stream = _stream(_chunk("hi"), _chunk(done=True, done_reason="stop"))
    events = []
    async for evt in from_ollama_stream(stream, model_alias="claude-opus-4-7"):
        events.append(evt)
    assert events[0]["message"]["id"].startswith("msg_")


@pytest.mark.asyncio
async def test_done_reason_length_maps_to_max_tokens():
    stream = _stream(_chunk("trunc"), _chunk(done=True, done_reason="length"))
    events = []
    async for evt in from_ollama_stream(stream, model_alias="claude-opus-4-7"):
        events.append(evt)
    md = [e for e in events if e["type"] == "message_delta"][0]
    assert md["delta"]["stop_reason"] == "max_tokens"


@pytest.mark.asyncio
async def test_usage_populated_from_final_chunk():
    final = _chunk(done=True, done_reason="stop")
    final.prompt_eval_count = 12
    final.eval_count = 7
    stream = _stream(_chunk("hi"), final)
    events = []
    async for evt in from_ollama_stream(stream, model_alias="claude-opus-4-7"):
        events.append(evt)
    md = [e for e in events if e["type"] == "message_delta"][0]
    assert md["usage"]["output_tokens"] == 7
    msg_start = events[0]
    assert msg_start["message"]["usage"]["input_tokens"] == 0  # not known yet at start
