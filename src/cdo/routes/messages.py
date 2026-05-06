"""POST /v1/messages — main entrypoint."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import ValidationError

from cdo.config import resolve_alias
from cdo.errors import CDOError, InvalidRequest, ModelDoesNotSupportVision
from cdo.models_types import AnthMessagesRequest
from cdo.translate.request import to_ollama_request
from cdo.translate.response import from_ollama_stream

router = APIRouter()


def _request_has_media(req: AnthMessagesRequest) -> bool:
    from cdo.models_types import AnthDocumentBlock, AnthImageBlock
    for msg in req.messages:
        for block in msg.content:
            if isinstance(block, (AnthImageBlock, AnthDocumentBlock)):
                return True
    return False


def _sse_serialize(event: dict[str, Any]) -> bytes:
    return f"event: {event['type']}\ndata: {json.dumps(event, ensure_ascii=False)}\n\n".encode()


@router.post("/v1/messages")
async def post_messages(req: Request):
    raw = await req.json()
    try:
        anth_req = AnthMessagesRequest.model_validate(raw)
    except ValidationError as e:
        raise InvalidRequest(str(e)) from e

    cfg = req.app.state.cfg
    ollama = req.app.state.ollama
    ollama_model = resolve_alias(cfg, anth_req.model)

    # If the request includes images or PDFs, the resolved model must support vision.
    if _request_has_media(anth_req):
        if not await ollama.model_supports(ollama_model, "vision"):
            raise ModelDoesNotSupportVision(model=ollama_model, alias=anth_req.model)

    ollama_req = to_ollama_request(
        anth_req, ollama_model=ollama_model, media_cfg=cfg.media
    )

    if anth_req.stream:
        return StreamingResponse(
            _sse_iter(req, ollama, ollama_req, anth_req.model),
            media_type="text/event-stream",
            headers={"cache-control": "no-cache"},
        )

    return JSONResponse(
        await _collect_non_streaming(ollama, ollama_req, anth_req.model)
    )


async def _sse_iter(req: Request, ollama, ollama_req, model_alias: str) -> AsyncIterator[bytes]:
    try:
        ollama_req = ollama_req.model_copy(update={"stream": True})
        stream = ollama.stream_chat(ollama_req)
        async for event in from_ollama_stream(stream, model_alias=model_alias):
            if await req.is_disconnected():
                # Client closed the connection — stop pulling tokens.
                # Closing the generator unwinds the httpx stream context manager,
                # which sends Ollama a TCP RST so it stops generating.
                return
            yield _sse_serialize(event)
    except CDOError as e:
        yield _sse_serialize({
            "type": "error",
            "error": {"type": e.anthropic_type, "message": e.message},
        })
    except Exception as e:  # noqa: BLE001
        yield _sse_serialize({
            "type": "error",
            "error": {"type": "api_error", "message": str(e)},
        })


async def _collect_non_streaming(ollama, ollama_req, model_alias: str) -> dict[str, Any]:
    ollama_req = ollama_req.model_copy(update={"stream": True})
    stream = ollama.stream_chat(ollama_req)

    content_blocks: list[dict[str, Any]] = []
    open_block: dict[str, Any] | None = None
    msg_id = ""
    stop_reason = "end_turn"
    usage = {"input_tokens": 0, "output_tokens": 0}

    async for event in from_ollama_stream(stream, model_alias=model_alias):
        et = event["type"]
        if et == "message_start":
            msg_id = event["message"]["id"]
        elif et == "content_block_start":
            open_block = dict(event["content_block"])
        elif et == "content_block_delta" and open_block is not None:
            d = event["delta"]
            if d["type"] == "text_delta":
                open_block["text"] = open_block.get("text", "") + d["text"]
            elif d["type"] == "thinking_delta":
                open_block["thinking"] = open_block.get("thinking", "") + d["thinking"]
            elif d["type"] == "input_json_delta":
                open_block.setdefault("_partial_json", "")
                open_block["_partial_json"] += d["partial_json"]
        elif et == "content_block_stop" and open_block is not None:
            if open_block.get("type") == "tool_use":
                open_block["input"] = json.loads(open_block.pop("_partial_json", "{}"))
            content_blocks.append(open_block)
            open_block = None
        elif et == "message_delta":
            stop_reason = event["delta"]["stop_reason"]
            usage = event["usage"]

    return {
        "id": msg_id,
        "type": "message",
        "role": "assistant",
        "model": model_alias,
        "content": content_blocks,
        "stop_reason": stop_reason,
        "stop_sequence": None,
        "usage": usage,
    }
