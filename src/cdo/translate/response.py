"""Translate Ollama streaming chunks into Anthropic SSE event dicts."""

from __future__ import annotations

import json
import secrets
from collections.abc import AsyncIterator
from typing import Any

from cdo.models_types import OllamaChatChunk
from cdo.sanitizer import (
    Sanitizer,
    TextEvent,
    ThinkingDelta,
    ThinkingEnter,
    ThinkingExit,
)


_TOOLU_PREFIX = "toolu_"


def _new_message_id() -> str:
    return "msg_" + secrets.token_hex(12)


def _map_done_reason(reason: str | None) -> str:
    if reason == "length":
        return "max_tokens"
    if reason in (None, "stop"):
        return "end_turn"
    return "end_turn"


async def from_ollama_stream(
    stream: AsyncIterator[OllamaChatChunk],
    *,
    model_alias: str,
) -> AsyncIterator[dict[str, Any]]:
    """Yield Anthropic SSE event dicts.

    Caller is responsible for serializing each event to the wire format
    (`event: <type>\\ndata: <json>\\n\\n`).
    """
    sanitizer = Sanitizer()

    msg_id = _new_message_id()
    output_tokens = 0
    input_tokens = 0
    stop_reason = "end_turn"
    saw_tool_use = False

    # Track block state. Either no block is open, or one of: text / thinking / tool_use.
    current_block_type: str | None = None
    current_index = -1

    yield {
        "type": "message_start",
        "message": {
            "id": msg_id,
            "type": "message",
            "role": "assistant",
            "model": model_alias,
            "content": [],
            "stop_reason": None,
            "stop_sequence": None,
            "usage": {"input_tokens": 0, "output_tokens": 0},
        },
    }

    def _close_current() -> dict[str, Any] | None:
        nonlocal current_block_type
        if current_block_type is None:
            return None
        evt = {"type": "content_block_stop", "index": current_index}
        current_block_type = None
        return evt

    def _open(block_type: str, content_block: dict[str, Any]) -> dict[str, Any]:
        nonlocal current_block_type, current_index
        current_index += 1
        current_block_type = block_type
        return {
            "type": "content_block_start",
            "index": current_index,
            "content_block": content_block,
        }

    def _delta(delta_obj: dict[str, Any]) -> dict[str, Any]:
        return {"type": "content_block_delta", "index": current_index, "delta": delta_obj}

    async for chunk in stream:
        # Counters from Ollama's final chunk.
        if chunk.eval_count is not None:
            output_tokens = chunk.eval_count
        if chunk.prompt_eval_count is not None:
            input_tokens = chunk.prompt_eval_count

        # Process text/thinking content via the sanitizer.
        for ev in sanitizer.feed(chunk.message.content):
            if isinstance(ev, ThinkingEnter):
                close = _close_current()
                if close:
                    yield close
                yield _open("thinking", {"type": "thinking", "thinking": ""})
            elif isinstance(ev, ThinkingExit):
                close = _close_current()
                if close:
                    yield close
            elif isinstance(ev, ThinkingDelta):
                if current_block_type != "thinking":
                    yield _open("thinking", {"type": "thinking", "thinking": ""})
                yield _delta({"type": "thinking_delta", "thinking": ev.text})
            elif isinstance(ev, TextEvent):
                if current_block_type != "text":
                    yield _open("text", {"type": "text", "text": ""})
                yield _delta({"type": "text_delta", "text": ev.text})

        # Tool calls.
        if chunk.message.tool_calls:
            close = _close_current()
            if close:
                yield close
            for tc in chunk.message.tool_calls:
                fn_name = tc.function.get("name", "")
                fn_args = tc.function.get("arguments", {})
                tool_id = (tc.id or "") if tc.id else secrets.token_hex(8)
                yield _open(
                    "tool_use",
                    {
                        "type": "tool_use",
                        "id": _TOOLU_PREFIX + tool_id,
                        "name": fn_name,
                        "input": {},
                    },
                )
                yield _delta({
                    "type": "input_json_delta",
                    "partial_json": json.dumps(fn_args),
                })
                close = _close_current()
                if close:
                    yield close
            saw_tool_use = True

        if chunk.done:
            close = _close_current()
            if close:
                yield close
            stop_reason = "tool_use" if saw_tool_use else _map_done_reason(chunk.done_reason)

    # Flush sanitizer (handles dangling `<` etc).
    for ev in sanitizer.flush():
        if isinstance(ev, TextEvent) and ev.text:
            if current_block_type != "text":
                yield _open("text", {"type": "text", "text": ""})
            yield _delta({"type": "text_delta", "text": ev.text})

    close = _close_current()
    if close:
        yield close

    yield {
        "type": "message_delta",
        "delta": {"stop_reason": stop_reason, "stop_sequence": None},
        "usage": {"input_tokens": input_tokens, "output_tokens": output_tokens},
    }
    yield {"type": "message_stop"}
