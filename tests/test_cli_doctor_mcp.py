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


def test_doctor_reports_chrome_cdp_unreachable():
    """When Chrome isn't running with --remote-debugging-port,
    doctor should suggest the flag without crashing."""

    def fake_get(url, *a, **kw):
        if "9222" in url:
            raise httpx.ConnectError("nope")
        return MagicMock(status_code=200)

    runner = CliRunner()
    with _doctor_isolated():
        with patch("httpx.get", side_effect=fake_get):
            result = runner.invoke(cli, ["doctor"])
    assert result.exit_code == 0
    assert "9222" in result.output
    assert "remote-debugging-port" in result.output


def test_doctor_reports_all_three_mcp_ports():
    """Doctor should mention all 3 MCP SSE ports (9378/9379/9380)."""
    runner = CliRunner()
    with _doctor_isolated():
        with patch("httpx.get", side_effect=httpx.ConnectError("nope")):
            result = runner.invoke(cli, ["doctor"])
    assert result.exit_code == 0
    assert "9378" in result.output
    assert "9379" in result.output
    assert "9380" in result.output


def test_doctor_reports_chrome_cdp_reachable_when_up():
    """When Chrome IS responding on 9222, doctor reports the browser version."""

    def fake_get(url, *a, **kw):
        if "9222" in url:
            mock = MagicMock(status_code=200)
            mock.json.return_value = {"Browser": "Chrome/126.0.6478.182"}
            return mock
        # MCP endpoints all unreachable
        raise httpx.ConnectError("nope")

    runner = CliRunner()
    with _doctor_isolated():
        with patch("httpx.get", side_effect=fake_get):
            result = runner.invoke(cli, ["doctor"])
    assert result.exit_code == 0
    assert "Chrome/126" in result.output


def test_doctor_does_not_fail_on_mcp_unreachable():
    """MCP/CDP checks are informational — must NOT increment failure count."""
    runner = CliRunner()
    with _doctor_isolated():
        with patch("httpx.get", side_effect=httpx.ConnectError("nope")):
            result = runner.invoke(cli, ["doctor"])
    assert result.exit_code == 0
    # The trailer should say "All checks passed", not "N check(s) failed"
    assert "All checks passed" in result.output
