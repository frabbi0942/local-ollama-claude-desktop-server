"""Tests for `cdo doctor` MCP health check (informational)."""
import contextlib
from unittest.mock import AsyncMock, patch

import httpx
from click.testing import CliRunner

from cdo.cli import main as cli
from cdo.config import Config, OllamaConfig, ServerConfig


@contextlib.contextmanager
def _doctor_isolated():
    """Stub Ollama + config so doctor exits cleanly except for our checks.

    Uses an empty alias map so nothing fails the alias-resolution step,
    and stubs Ollama to claim qwen3:32b is installed.
    """
    fake_cfg = Config(
        server=ServerConfig(),
        ollama=OllamaConfig(),
        aliases={},
        default_model=None,
    )
    from cdo.ollama_client import OllamaClient
    with patch("cdo.cli_doctor.load_config", return_value=fake_cfg), \
         patch.object(OllamaClient, "list_models",
                      AsyncMock(return_value=[{"name": "qwen3:32b"}])):
        yield


class _FakeStream:
    """Drop-in replacement for `httpx.stream(...)` context manager.

    Returned by `_stream_factory()` below — yields a response-like
    object on __enter__. The body is never read, mirroring the
    production code's quick-close pattern.
    """

    def __init__(self, status_code: int,
                 content_type: str = "text/event-stream"):
        self.status_code = status_code
        self.headers = {"content-type": content_type}

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def _stream_raises():
    def fake(method, url, *a, **kw):
        raise httpx.ConnectError("nope")
    return fake


def _stream_returns_sse():
    def fake(method, url, *a, **kw):
        return _FakeStream(200, "text/event-stream")
    return fake


def test_doctor_reports_web_mcp_port_when_unreachable():
    """Doctor should mention the cdo-web-mcp SSE port (9378) on failure."""
    runner = CliRunner()
    with _doctor_isolated():
        with patch("httpx.stream", side_effect=_stream_raises()):
            result = runner.invoke(cli, ["doctor"])
    assert result.exit_code == 0, result.output
    assert "9378" in result.output
    # cdo-chrome-mcp / cdo-mac-mcp removed in v0.5 — must NOT appear.
    assert "9379" not in result.output
    assert "9380" not in result.output


def test_doctor_reports_web_mcp_reachable_when_streaming():
    """When the MCP server responds with 200 + text/event-stream, doctor
    must show a ✓ mark (regression for the old `httpx.get` bug that
    timed out reading the streaming body)."""
    runner = CliRunner()
    with _doctor_isolated():
        with patch("httpx.stream", side_effect=_stream_returns_sse()):
            result = runner.invoke(cli, ["doctor"])
    assert result.exit_code == 0, result.output
    assert "cdo-web-mcp SSE on :9378 reachable" in result.output


def test_doctor_does_not_fail_on_mcp_unreachable():
    """MCP check is informational — must NOT increment failure count."""
    runner = CliRunner()
    with _doctor_isolated():
        with patch("httpx.stream", side_effect=_stream_raises()):
            result = runner.invoke(cli, ["doctor"])
    assert result.exit_code == 0
    assert "All checks passed" in result.output
