"""Async HTTP wrapper around Ollama's REST API."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from typing import Any

import httpx

from cdo.errors import ModelNotInstalled, OllamaUnreachable
from cdo.models_types import OllamaChatChunk, OllamaChatRequest


class OllamaClient:
    """Single-process Ollama client. Caches /api/show responses per tag."""

    def __init__(self, base_url: str, timeout: float = 600.0) -> None:
        self._base_url = base_url.rstrip("/")
        self._timeout = httpx.Timeout(timeout, connect=5.0)
        self._show_cache: dict[str, dict[str, Any]] = {}

    async def list_models(self) -> list[dict[str, Any]]:
        try:
            async with httpx.AsyncClient(
                base_url=self._base_url, timeout=self._timeout
            ) as c:
                resp = await c.get("/api/tags")
                resp.raise_for_status()
                return resp.json().get("models", [])
        except httpx.TransportError as e:
            raise OllamaUnreachable(
                f"Ollama is not running on {self._base_url} ({e})"
            ) from e

    async def show_model(self, tag: str) -> dict[str, Any]:
        if tag in self._show_cache:
            return self._show_cache[tag]
        try:
            async with httpx.AsyncClient(
                base_url=self._base_url, timeout=self._timeout
            ) as c:
                resp = await c.post("/api/show", json={"name": tag})
        except httpx.TransportError as e:
            raise OllamaUnreachable(
                f"Ollama is not running on {self._base_url} ({e})"
            ) from e

        if resp.status_code == 404:
            raise ModelNotInstalled(tag)
        resp.raise_for_status()
        data = resp.json()
        self._show_cache[tag] = data
        return data

    async def stream_chat(
        self, req: OllamaChatRequest
    ) -> AsyncIterator[OllamaChatChunk]:
        """Yield parsed chunks from POST /api/chat with stream=true."""
        try:
            async with httpx.AsyncClient(
                base_url=self._base_url, timeout=self._timeout
            ) as c:
                async with c.stream(
                    "POST",
                    "/api/chat",
                    json=req.model_dump(exclude_none=True),
                ) as resp:
                    if resp.status_code == 404:
                        raise ModelNotInstalled(req.model)
                    resp.raise_for_status()
                    async for line in resp.aiter_lines():
                        if not line.strip():
                            continue
                        yield OllamaChatChunk.model_validate(json.loads(line))
        except httpx.TransportError as e:
            raise OllamaUnreachable(
                f"Ollama is not running on {self._base_url} ({e})"
            ) from e
