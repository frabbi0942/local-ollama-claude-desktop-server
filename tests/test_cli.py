from click.testing import CliRunner

from cdo.cli import main


def test_cdo_help_lists_commands():
    runner = CliRunner()
    result = runner.invoke(main, ["--help"])
    assert result.exit_code == 0
    assert "serve" in result.output
    assert "doctor" in result.output


def test_cdo_version_prints_version():
    from cdo import __version__
    runner = CliRunner()
    result = runner.invoke(main, ["--version"])
    assert result.exit_code == 0
    assert __version__ in result.output


def test_cdo_unknown_command_returns_nonzero():
    runner = CliRunner()
    result = runner.invoke(main, ["nonsense-command"])
    assert result.exit_code != 0


import respx
from click.testing import CliRunner

from cdo.cli import main


def test_doctor_passes_when_ollama_reachable_with_models():
    from cdo.config import Config
    cfg = Config()
    cfg.aliases = {"claude-opus-4-7": "qwen3:32b"}

    runner = CliRunner()
    with respx.mock(base_url=cfg.ollama.base_url) as mock:
        mock.get("/api/tags").respond(200, json={
            "models": [{"name": "qwen3:32b"}],
        })
        # We need to inject our cfg. The simplest path: monkeypatch load_config.
        import cdo.cli_doctor as cli_doctor
        original = cli_doctor.load_config
        cli_doctor.load_config = lambda: cfg
        try:
            result = runner.invoke(main, ["doctor"])
        finally:
            cli_doctor.load_config = original
    assert "Ollama reachable" in result.output
    assert "qwen3:32b" in result.output
    assert result.exit_code == 0


def test_doctor_fails_when_ollama_unreachable():
    import httpx
    from cdo.config import Config

    cfg = Config()
    runner = CliRunner()
    with respx.mock(base_url=cfg.ollama.base_url) as mock:
        mock.get("/api/tags").mock(side_effect=httpx.ConnectError("refused"))
        import cdo.cli_doctor as cli_doctor
        original = cli_doctor.load_config
        cli_doctor.load_config = lambda: cfg
        try:
            result = runner.invoke(main, ["doctor"])
        finally:
            cli_doctor.load_config = original
    assert "Ollama reachable" not in result.output or "✗" in result.output
    # Doctor returns non-zero when checks fail
    assert result.exit_code != 0


def test_doctor_warns_when_alias_target_missing():
    from cdo.config import Config
    cfg = Config()
    cfg.aliases = {"claude-opus-4-7": "missing:tag"}
    runner = CliRunner()
    with respx.mock(base_url=cfg.ollama.base_url) as mock:
        mock.get("/api/tags").respond(200, json={
            "models": [{"name": "qwen3:32b"}],  # missing:tag is not installed
        })
        import cdo.cli_doctor as cli_doctor
        original = cli_doctor.load_config
        cli_doctor.load_config = lambda: cfg
        try:
            result = runner.invoke(main, ["doctor"])
        finally:
            cli_doctor.load_config = original
    assert "missing:tag" in result.output
    assert result.exit_code != 0


def test_doctor_handles_default_model_without_aliases():
    """Regression: `installed` must be defined even when aliases is empty."""
    from cdo.config import Config
    cfg = Config()
    cfg.aliases = {}
    cfg.default_model = "qwen3:32b"

    runner = CliRunner()
    with respx.mock(base_url=cfg.ollama.base_url) as mock:
        mock.get("/api/tags").respond(
            200, json={"models": [{"name": "qwen3:32b"}]})
        import cdo.cli_doctor as cli_doctor
        original = cli_doctor.load_config
        cli_doctor.load_config = lambda: cfg
        try:
            result = runner.invoke(main, ["doctor"])
        finally:
            cli_doctor.load_config = original
    assert result.exception is None
    assert "default_model 'qwen3:32b' is installed" in result.output
    assert result.exit_code == 0


def test_install_writes_config_files(tmp_path):
    """cdo install writes Claude-3p config to the configured base_dir."""
    from unittest.mock import patch
    runner = CliRunner()
    base = tmp_path / "Claude-3p"
    la_base = tmp_path / "LaunchAgents"
    with patch("cdo.cli.installer.quit_claude_app"), \
         patch("cdo.cli.installer.run_ollama_launch_config"), \
         patch("cdo.cli.installer.open_claude_app"), \
         patch("cdo.cli.installer.load_launch_agent"):
        result = runner.invoke(main, [
            "install",
            "--base-dir", str(base),
            "--launch-agent-dir", str(la_base),
            "--cdo-exec", "/usr/local/bin/cdo",
            "--no-launch",
        ])
    assert result.exit_code == 0, result.output
    assert (base / "configLibrary"
            / "00000000-0000-4000-8000-000000000114.json").exists()
    assert (la_base / "com.cdo.proxy.plist").exists()


def test_install_no_autostart_skips_launch_agent(tmp_path):
    from unittest.mock import patch
    runner = CliRunner()
    base = tmp_path / "Claude-3p"
    la_base = tmp_path / "LaunchAgents"
    with patch("cdo.cli.installer.quit_claude_app"), \
         patch("cdo.cli.installer.run_ollama_launch_config"), \
         patch("cdo.cli.installer.open_claude_app"):
        result = runner.invoke(main, [
            "install",
            "--base-dir", str(base),
            "--launch-agent-dir", str(la_base),
            "--cdo-exec", "/usr/local/bin/cdo",
            "--no-launch",
            "--no-autostart",
        ])
    assert result.exit_code == 0
    assert (base / "configLibrary"
            / "00000000-0000-4000-8000-000000000114.json").exists()
    # LaunchAgent NOT written
    assert not (la_base / "com.cdo.proxy.plist").exists()


def test_restore_removes_config_and_launch_agent(tmp_path):
    from unittest.mock import patch
    runner = CliRunner()
    base = tmp_path / "Claude-3p"
    la_base = tmp_path / "LaunchAgents"
    # First install
    with patch("cdo.cli.installer.quit_claude_app"), \
         patch("cdo.cli.installer.run_ollama_launch_config"), \
         patch("cdo.cli.installer.open_claude_app"), \
         patch("cdo.cli.installer.load_launch_agent"):
        runner.invoke(main, [
            "install", "--base-dir", str(base),
            "--launch-agent-dir", str(la_base),
            "--cdo-exec", "/usr/local/bin/cdo", "--no-launch"])
    # Then restore
    with patch("cdo.cli.installer.quit_claude_app"), \
         patch("cdo.cli.installer.unload_launch_agent"), \
         patch("cdo.cli.installer.open_claude_app"):
        result = runner.invoke(main, [
            "restore", "--base-dir", str(base),
            "--launch-agent-dir", str(la_base)])
    assert result.exit_code == 0, result.output
    assert not base.exists()
    assert not (la_base / "com.cdo.proxy.plist").exists()


def test_models_show_lists_aliases(tmp_path, monkeypatch):
    cfg_file = tmp_path / "config.yaml"
    cfg_file.write_text("""
aliases:
  claude-opus-4-7: qwen3:32b
  claude-haiku-4-5: gemma3:12b
""")
    monkeypatch.setenv("CDO_CONFIG", str(cfg_file))
    runner = CliRunner()
    result = runner.invoke(main, ["models"])
    assert result.exit_code == 0
    assert "claude-opus-4-7 → qwen3:32b" in result.output
    assert "claude-haiku-4-5 → gemma3:12b" in result.output


def test_config_show_prints_effective_config(tmp_path, monkeypatch):
    cfg_file = tmp_path / "config.yaml"
    cfg_file.write_text("server:\n  port: 4321\n")
    monkeypatch.setenv("CDO_CONFIG", str(cfg_file))
    runner = CliRunner()
    result = runner.invoke(main, ["config", "show"])
    assert result.exit_code == 0
    assert "4321" in result.output


def test_logs_path_prints_log_path():
    runner = CliRunner()
    result = runner.invoke(main, ["logs", "--path"])
    assert result.exit_code == 0
    assert "cdo.log" in result.output


def test_install_writes_config_AFTER_ollama_launch_to_avoid_overwrite(tmp_path):
    """Regression: `ollama launch claude-desktop --config` overwrites the
    Claude-3p gateway config with https://ollama.com. Our `cdo install`
    must call `run_ollama_launch_config` FIRST, then write our config on
    top. Verify the call ORDER, not just that all functions ran.
    """
    from unittest.mock import patch, call, MagicMock
    runner = CliRunner()
    base = tmp_path / "Claude-3p"
    la_base = tmp_path / "LaunchAgents"

    sequence: list[str] = []

    def record(name):
        def _impl(*a, **kw):
            sequence.append(name)
        return _impl

    with patch("cdo.cli.installer.quit_claude_app", side_effect=record("quit")), \
         patch("cdo.cli.installer.run_ollama_launch_config",
               side_effect=record("ollama_launch_config")), \
         patch("cdo.cli.installer.write_claude3p_config",
               side_effect=record("write_config")), \
         patch("cdo.cli.installer.write_launch_agent",
               side_effect=record("write_la")), \
         patch("cdo.cli.installer.load_launch_agent",
               side_effect=record("load_la")), \
         patch("cdo.cli.installer.open_claude_app",
               side_effect=record("open_claude")):
        result = runner.invoke(main, [
            "install",
            "--base-dir", str(base),
            "--launch-agent-dir", str(la_base),
            "--cdo-exec", "/usr/local/bin/cdo",
        ])
    assert result.exit_code == 0, result.output

    # The critical invariant: ollama_launch_config must come BEFORE write_config,
    # otherwise our gateway URL gets clobbered.
    assert sequence.index("ollama_launch_config") < sequence.index("write_config"), \
        f"write_config ran before ollama_launch_config; ordering: {sequence}"
    # And open_claude must come AFTER write_config, so Claude reads our URL.
    assert sequence.index("write_config") < sequence.index("open_claude"), \
        f"open_claude ran before write_config; ordering: {sequence}"
