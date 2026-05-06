"""Error hierarchy with Anthropic-format response conversion."""

from __future__ import annotations

from typing import Any


class CDOError(Exception):
    """Base for all errors that should produce an Anthropic-format response."""

    anthropic_type: str = "api_error"
    http_status: int = 500
    message: str = ""

    def __init__(self, message: str = "") -> None:
        self.message = message or self.message
        super().__init__(self.message)


class OllamaUnreachable(CDOError):
    anthropic_type = "api_error"
    http_status = 502


class ModelNotInstalled(CDOError):
    anthropic_type = "not_found_error"
    http_status = 404

    def __init__(self, model: str) -> None:
        super().__init__(
            f"Model '{model}' is not installed. Run: ollama pull {model}"
        )


class ModelDoesNotSupportTools(CDOError):
    anthropic_type = "invalid_request_error"
    http_status = 400

    def __init__(self, model: str, alias: str) -> None:
        super().__init__(
            f"Model '{model}' (alias '{alias}') does not support tools. "
            f"Map the alias to a tool-capable model: "
            f"cdo models set {alias} <tool-capable-model>"
        )


class ModelDoesNotSupportVision(CDOError):
    anthropic_type = "invalid_request_error"
    http_status = 400

    def __init__(self, model: str, alias: str) -> None:
        super().__init__(
            f"Model '{model}' (alias '{alias}') does not support images. "
            f"Map the alias to a vision-capable model: "
            f"cdo models set {alias} <vision-capable-model>"
        )


class InvalidRequest(CDOError):
    anthropic_type = "invalid_request_error"
    http_status = 400


class OllamaContextOverflow(CDOError):
    anthropic_type = "invalid_request_error"
    http_status = 400

    def __init__(self, model: str, token_count: int) -> None:
        super().__init__(
            f"Request exceeds context window of model '{model}' "
            f"(needed {token_count} tokens). Shorten the conversation or "
            f"switch to a model with a larger context."
        )


def to_anthropic_error_response(err: CDOError) -> dict[str, Any]:
    """Render an Anthropic-format error JSON body."""
    return {
        "type": "error",
        "error": {
            "type": err.anthropic_type,
            "message": err.message,
        },
    }
