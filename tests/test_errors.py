import json

from cdo.errors import (
    CDOError,
    InvalidRequest,
    ModelDoesNotSupportTools,
    ModelDoesNotSupportVision,
    ModelNotInstalled,
    OllamaContextOverflow,
    OllamaUnreachable,
    to_anthropic_error_response,
)


def test_ollama_unreachable_attributes():
    err = OllamaUnreachable("Ollama is not running on http://127.0.0.1:11434")
    assert err.anthropic_type == "api_error"
    assert err.http_status == 502
    assert "11434" in err.message


def test_model_not_installed_includes_remediation():
    err = ModelNotInstalled("qwen3:32b")
    assert err.anthropic_type == "not_found_error"
    assert err.http_status == 404
    assert "ollama pull qwen3:32b" in err.message


def test_model_does_not_support_tools_includes_remediation():
    err = ModelDoesNotSupportTools(model="qwen3:32b", alias="claude-opus-4-7")
    assert err.anthropic_type == "invalid_request_error"
    assert "claude-opus-4-7" in err.message
    assert "qwen3:32b" in err.message


def test_model_does_not_support_vision_includes_remediation():
    err = ModelDoesNotSupportVision(model="qwen3:32b", alias="claude-opus-4-7")
    assert err.anthropic_type == "invalid_request_error"
    assert "vision-capable" in err.message


def test_invalid_request_passthrough():
    err = InvalidRequest("max_tokens must be positive")
    assert err.anthropic_type == "invalid_request_error"
    assert err.http_status == 400


def test_overflow_is_invalid_request():
    err = OllamaContextOverflow(model="qwen3:32b", token_count=99999)
    assert err.anthropic_type == "invalid_request_error"


def test_to_anthropic_error_response_shape():
    err = ModelNotInstalled("qwen3:32b")
    body = to_anthropic_error_response(err)
    assert body == {
        "type": "error",
        "error": {
            "type": "not_found_error",
            "message": err.message,
        },
    }
    # Round-trips as JSON
    json.dumps(body)


def test_cdoerror_is_exception():
    err = CDOError("generic")
    err.anthropic_type = "api_error"
    err.http_status = 500
    assert isinstance(err, Exception)
