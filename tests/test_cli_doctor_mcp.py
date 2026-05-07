"""Tests for `cdo doctor` MCP + Chrome CDP health checks (informational)."""
import contextlib
from unittest.mock import AsyncMock, patch, MagicMock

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

    def __init__(self, status_code: int, content_type: str = "text/event-stream"):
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


def test_doctor_reports_chrome_cdp_unreachable():
    """When Chrome isn't running with --remote-debugging-port,
    doctor should suggest the flag without crashing."""
    def fake_get(url, *a, **kw):
        if "9222" in url:
            raise httpx.ConnectError("nope")
        return MagicMock(status_code=200)

    runner = CliRunner()
    with _doctor_isolated():
        with patch("httpx.stream", side_effect=_stream_raises()):
            with patch("httpx.get", side_effect=fake_get):
                result = runner.invoke(cli, ["doctor"])
    assert result.exit_code == 0, result.output
    assert "9222" in result.output
    assert "remote-debugging-port" in result.output


def test_doctor_reports_all_three_mcp_ports_when_unreachable():
    """Doctor should mention all 3 MCP SSE ports (9378/9379/9380) on failure."""
    runner = CliRunner()
    with _doctor_isolated():
        with patch("httpx.stream", side_effect=_stream_raises()):
            with patch("httpx.get", side_effect=httpx.ConnectError("nope")):
                result = runner.invoke(cli, ["doctor"])
    assert result.exit_code == 0, result.output
    assert "9378" in result.output
    assert "9379" in result.output
    assert "9380" in result.output


def test_doctor_reports_mcp_servers_reachable_when_streaming():
    """When MCP servers respond with 200 + text/event-stream, doctor
    must show ✓ marks (regression test for the old `httpx.get` bug
    that timed out reading the streaming body)."""
    runner = CliRunner()
    with _doctor_isolated():
        with patch("httpx.stream", side_effect=_stream_returns_sse()):
            with patch("httpx.get", side_effect=httpx.ConnectError("nope")):
                result = runner.invoke(cli, ["doctor"])
    assert result.exit_code == 0, result.output
    assert "cdo-web-mcp SSE on :9378 reachable" in result.output
    assert "cdo-chrome-mcp SSE on :9379 reachable" in result.output
    assert "cdo-mac-mcp SSE on :9380 reachable" in result.output


def test_doctor_reports_chrome_cdp_reachable_when_up():
    """When Chrome IS responding on 9222, doctor reports the browser version."""
    def fake_get(url, *a, **kw):
        if "9222" in url:
            mock = MagicMock(status_code=200)
            mock.json.return_value = {"Browser": "Chrome/126.0.6478.182"}
            return mock
        raise httpx.ConnectError("nope")

    runner = CliRunner()
    with _doctor_isolated():
        with patch("httpx.stream", side_effect=_stream_raises()):
            with patch("httpx.get", side_effect=fake_get):
                result = runner.invoke(cli, ["doctor"])
    assert result.exit_code == 0
    assert "Chrome/126" in result.output


def test_doctor_does_not_fail_on_mcp_unreachable():
    """MCP/CDP checks are informational — must NOT increment failure count."""
    runner = CliRunner()
    with _doctor_isolated():
        with patch("httpx.stream", side_effect=_stream_raises()):
            with patch("httpx.get", side_effect=httpx.ConnectError("nope")):
                result = runner.invoke(cli, ["doctor"])
    assert result.exit_code == 0
    assert "All checks passed" in result.output
