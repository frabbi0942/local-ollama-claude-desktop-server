from unittest.mock import MagicMock, patch
import subprocess

import pytest

from cdo.mac_mcp.runner import run_subprocess


def test_run_subprocess_returns_stdout_stripped():
    with patch("cdo.mac_mcp.runner.subprocess.run", return_value=MagicMock(
            returncode=0, stdout="hello\n", stderr="")) as m:
        out = run_subprocess(["echo", "hello"])
    assert out == "hello"
    m.assert_called_once()


def test_run_subprocess_passes_stdin_text():
    """input_text= goes through to subprocess.run as the input kwarg."""
    captured = {}
    def fake_run(argv, **kw):
        captured["argv"] = argv
        captured["input"] = kw.get("input")
        return MagicMock(returncode=0, stdout="", stderr="")
    with patch("cdo.mac_mcp.runner.subprocess.run", side_effect=fake_run):
        run_subprocess(["pbcopy"], input_text="clipboard text")
    assert captured["argv"] == ["pbcopy"]
    assert captured["input"] == "clipboard text"


def test_run_subprocess_raises_on_nonzero_with_stderr():
    with patch("cdo.mac_mcp.runner.subprocess.run", return_value=MagicMock(
            returncode=1, stdout="", stderr="boom: file not found")):
        with pytest.raises(RuntimeError, match="boom"):
            run_subprocess(["false"])


def test_run_subprocess_raises_on_nonzero_falls_back_to_stdout():
    """Some commands write errors to stdout. Surface that too."""
    with patch("cdo.mac_mcp.runner.subprocess.run", return_value=MagicMock(
            returncode=2, stdout="error in stdout", stderr="")):
        with pytest.raises(RuntimeError, match="error in stdout"):
            run_subprocess(["weird"])


def test_run_subprocess_timeout_becomes_runtimeerror():
    def raise_timeout(*a, **kw):
        raise subprocess.TimeoutExpired(cmd=a[0], timeout=kw.get("timeout"))
    with patch("cdo.mac_mcp.runner.subprocess.run", side_effect=raise_timeout):
        with pytest.raises(RuntimeError, match="timed out"):
            run_subprocess(["sleep", "10"], timeout=0.1)


def test_run_subprocess_default_timeout_is_finite():
    """We must never call subprocess.run with timeout=None (infinite),
    because a hung osascript or system_profiler would block the MCP
    tool indefinitely."""
    captured = {}
    def fake_run(argv, **kw):
        captured["timeout"] = kw.get("timeout")
        return MagicMock(returncode=0, stdout="", stderr="")
    with patch("cdo.mac_mcp.runner.subprocess.run", side_effect=fake_run):
        run_subprocess(["echo"])
    assert captured["timeout"] is not None
    assert isinstance(captured["timeout"], (int, float))
    assert 0 < captured["timeout"] <= 60.0
