"""GET /v1/models — list aliases + raw Ollama tags."""

from __future__ import annotations

import time
from typing import Any

from fastapi import APIRouter, Request

router = APIRouter()


@router.get("/v1/models")
async def list_models(req: Request) -> dict[str, Any]:
    cfg = req.app.state.cfg
    ollama = req.app.state.ollama
    raw = await ollama.list_models()
    raw_names = [m["name"] for m in raw]
    now = int(time.time())

    data: list[dict[str, Any]] = []
    seen: set[str] = set()
    for alias in cfg.aliases:
        data.append({
            "id": alias, "object": "model", "type": "model",
            "created": now, "owned_by": "cdo",
        })
        seen.add(alias)
    for name in raw_names:
        if name in seen:
            continue
        data.append({
            "id": name, "object": "model", "type": "model",
            "created": now, "owned_by": "ollama",
        })
        seen.add(name)
    return {"data": data, "object": "list", "has_more": False}
