"""FastAPI app factory."""

from __future__ import annotations

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from cdo.config import Config, load_config
from cdo.errors import CDOError, to_anthropic_error_response
from cdo.ollama_client import OllamaClient
from cdo.routes import health, messages as messages_route, models as models_route


def create_app(cfg: Config | None = None) -> FastAPI:
    cfg = cfg or load_config()
    app = FastAPI(title="cdo", version="0.1.0a0")

    # Shared resources.
    app.state.cfg = cfg
    app.state.ollama = OllamaClient(
        cfg.ollama.base_url,
        timeout=cfg.ollama.request_timeout,
        extra_vision_families=cfg.families.vision,
        extra_tool_families=cfg.families.tools,
    )

    # Routes.
    app.include_router(health.router)
    app.include_router(models_route.router)
    app.include_router(messages_route.router)

    # Global exception handler — every CDOError becomes Anthropic-format JSON.
    @app.exception_handler(CDOError)
    async def _cdo_error_handler(_req: Request, exc: CDOError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.http_status,
            content=to_anthropic_error_response(exc),
        )

    return app


# Default app for `uvicorn cdo.server:app`
app = create_app()
