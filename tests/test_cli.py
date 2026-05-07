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
         patch("cdo.cli.installer.run_ollama_launch_3p"), \
         patch("cdo.cli.installer.open_claude_app"), \
         patch("cdo.cli.installer.load_launch_agent"), \
         patch("cdo.cli.installer.load_web_mcp_launch_agent"):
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
    # New: web-mcp LaunchAgent must also be installed.
    assert (la_base / "com.cdo.web-mcp.plist").exists()


def test_install_no_autostart_skips_launch_agent(tmp_path):
    from unittest.mock import patch
    runner = CliRunner()
    base = tmp_path / "Claude-3p"
    la_base = tmp_path / "LaunchAgents"
    with patch("cdo.cli.installer.quit_claude_app"), \
         patch("cdo.cli.installer.run_ollama_launch_3p"), \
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
         patch("cdo.cli.installer.run_ollama_launch_3p"), \
         patch("cdo.cli.installer.open_claude_app"), \
         patch("cdo.cli.installer.load_launch_agent"), \
         patch("cdo.cli.installer.load_web_mcp_launch_agent"):
        runner.invoke(main, [
            "install", "--base-dir", str(base),
            "--launch-agent-dir", str(la_base),
            "--cdo-exec", "/usr/local/bin/cdo", "--no-launch"])
    # Then restore
    with patch("cdo.cli.installer.quit_claude_app"), \
         patch("cdo.cli.installer.unload_launch_agent"), \
         patch("cdo.cli.installer.unload_web_mcp_launch_agent"), \
         patch("cdo.cli.installer.open_claude_app"):
        result = runner.invoke(main, [
            "restore", "--base-dir", str(base),
            "--launch-agent-dir", str(la_base)])
    assert result.exit_code == 0, result.output
    assert not base.exists()
    assert not (la_base / "com.cdo.proxy.plist").exists()
    assert not (la_base / "com.cdo.web-mcp.plist").exists()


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
    must call `run_ollama_launch_3p` FIRST, then write our config on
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
         patch("cdo.cli.installer.run_ollama_launch_3p",
               side_effect=record("ollama_launch_config")), \
         patch("cdo.cli.installer.wait_for_3p_bootstrap", return_value=True), \
         patch("cdo.cli.installer.write_claude3p_config",
               side_effect=record("write_config")), \
         patch("cdo.cli.installer.write_launch_agent",
               side_effect=record("write_la")), \
         patch("cdo.cli.installer.load_launch_agent",
               side_effect=record("load_la")), \
         patch("cdo.cli.installer.write_web_mcp_launch_agent",
               side_effect=record("write_web_mcp_la")), \
         patch("cdo.cli.installer.load_web_mcp_launch_agent",
               side_effect=record("load_web_mcp_la")), \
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


def test_install_skips_ollama_launch_when_profile_already_bootstrapped(tmp_path):
    """Once `Local State` etc. exist in Claude-3p/, install must not invoke
    `ollama launch claude-desktop` — that would require OLLAMA_API_KEY for no
    benefit, since the profile is already initialized."""
    from unittest.mock import patch
    runner = CliRunner()
    base = tmp_path / "Claude-3p"
    la_base = tmp_path / "LaunchAgents"
    # Pretend Claude has already initialized the profile.
    base.mkdir(parents=True)
    (base / "Local State").write_text("{}")

    with patch("cdo.cli.installer.quit_claude_app"), \
         patch("cdo.cli.installer.run_ollama_launch_3p") as ollama, \
         patch("cdo.cli.installer.open_claude_app"), \
         patch("cdo.cli.installer.load_launch_agent"), \
         patch("cdo.cli.installer.load_web_mcp_launch_agent"):
        result = runner.invoke(main, [
            "install",
            "--base-dir", str(base),
            "--launch-agent-dir", str(la_base),
            "--cdo-exec", "/usr/local/bin/cdo",
        ])
    assert result.exit_code == 0, result.output
    assert ollama.call_count == 0, "ollama launch must be skipped when bootstrapped"
    assert "already bootstrapped" in result.output


def test_install_calls_ollama_launch_when_profile_not_bootstrapped(tmp_path):
    """Inverse: when the profile is empty, install MUST run ollama launch
    to bootstrap 3P mode — there's no other way to set it up first time."""
    from unittest.mock import patch
    runner = CliRunner()
    base = tmp_path / "Claude-3p"  # does not exist
    la_base = tmp_path / "LaunchAgents"

    with patch("cdo.cli.installer.quit_claude_app"), \
         patch("cdo.cli.installer.run_ollama_launch_3p") as ollama, \
         patch("cdo.cli.installer.wait_for_3p_bootstrap", return_value=True), \
         patch("cdo.cli.installer.open_claude_app"), \
         patch("cdo.cli.installer.load_launch_agent"), \
         patch("cdo.cli.installer.load_web_mcp_launch_agent"):
        result = runner.invoke(main, [
            "install",
            "--base-dir", str(base),
            "--launch-agent-dir", str(la_base),
            "--cdo-exec", "/usr/local/bin/cdo",
        ])
    assert result.exit_code == 0, result.output
    assert ollama.call_count == 1


def test_launch_command_skips_ollama_when_bootstrapped(tmp_path, monkeypatch):
    """`cdo launch` should be a fast path — quit + reopen via --user-data-dir.
    No ollama call, no config rewrite. Just relaunch in 3P mode."""
    from unittest.mock import patch
    from cdo.installer import Claude3pPaths as RealPaths
    base = tmp_path / "Claude-3p"
    base.mkdir(parents=True)
    (base / "Local State").write_text("{}")
    fixed = RealPaths(base_dir=base)

    monkeypatch.setattr("cdo.cli.installer.Claude3pPaths", lambda: fixed)
    runner = CliRunner()
    with patch("cdo.cli.installer.quit_claude_app"), \
         patch("cdo.cli.installer.run_ollama_launch_3p") as ollama, \
         patch("cdo.cli.installer.write_claude3p_config") as wcfg, \
         patch("cdo.cli.installer.open_claude_app") as open_app:
        result = runner.invoke(main, ["launch"])
    assert result.exit_code == 0, result.output
    assert ollama.call_count == 0
    assert wcfg.call_count == 0
    assert open_app.call_count == 1


def test_launch_command_errors_when_profile_not_bootstrapped(tmp_path, monkeypatch):
    """If the 3P profile was never bootstrapped, `cdo launch` should fail
    with a clear instruction rather than try the ollama dance."""
    from cdo.installer import Claude3pPaths as RealPaths
    base = tmp_path / "Claude-3p"  # missing
    fixed = RealPaths(base_dir=base)

    monkeypatch.setattr("cdo.cli.installer.Claude3pPaths", lambda: fixed)
    runner = CliRunner()
    result = runner.invoke(main, ["launch"])
    assert result.exit_code != 0
    assert "not bootstrapped" in result.output
    assert "cdo install --launch" in result.output


def test_doctor_reports_3p_profile_bootstrapped(tmp_path, monkeypatch):
    """When Claude-3p has been bootstrapped, doctor confirms it (✓)."""
    from cdo.config import Config
    from cdo.installer import Claude3pPaths as RealPaths
    base = tmp_path / "Claude-3p"
    base.mkdir(parents=True)
    (base / "Local State").write_text("{}")
    fixed = RealPaths(base_dir=base)

    cfg = Config()
    cfg.aliases = {"claude-opus-4-7": "qwen3:32b"}

    # Patch the source module — cli_doctor does a function-local import.
    monkeypatch.setattr("cdo.installer.Claude3pPaths", lambda: fixed)

    runner = CliRunner()
    with respx.mock(base_url=cfg.ollama.base_url) as mock:
        mock.get("/api/tags").respond(200, json={"models": [{"name": "qwen3:32b"}]})
        import cdo.cli_doctor as cli_doctor
        original = cli_doctor.load_config
        cli_doctor.load_config = lambda: cfg
        try:
            result = runner.invoke(main, ["doctor"])
        finally:
            cli_doctor.load_config = original
    assert result.exit_code == 0
    assert "Claude-3p profile bootstrapped" in result.output


def test_doctor_warns_when_3p_profile_not_bootstrapped(tmp_path, monkeypatch):
    """When Claude-3p is missing, doctor warns (ℹ) but still succeeds —
    bootstrap is optional state, not a failure."""
    from cdo.config import Config
    from cdo.installer import Claude3pPaths as RealPaths
    base = tmp_path / "Claude-3p"  # missing
    fixed = RealPaths(base_dir=base)

    cfg = Config()
    monkeypatch.setattr("cdo.installer.Claude3pPaths", lambda: fixed)

    runner = CliRunner()
    with respx.mock(base_url=cfg.ollama.base_url) as mock:
        mock.get("/api/tags").respond(200, json={"models": [{"name": "qwen3:32b"}]})
        import cdo.cli_doctor as cli_doctor
        original = cli_doctor.load_config
        cli_doctor.load_config = lambda: cfg
        try:
            result = runner.invoke(main, ["doctor"])
        finally:
            cli_doctor.load_config = original
    # Bootstrap missing is a notice, not a failure — exit code still 0.
    assert result.exit_code == 0
    assert "not bootstrapped" in result.output
    assert "cdo install --launch" in result.output


def test_install_aborts_when_3p_bootstrap_times_out(tmp_path):
    """If `ollama launch claude-desktop` fails (Claude never writes the
    profile markers), install must abort with a remediation message rather
    than proceeding to overwrite a half-baked profile."""
    from unittest.mock import patch
    runner = CliRunner()
    base = tmp_path / "Claude-3p"  # missing — wait_for_3p_bootstrap will time out
    la_base = tmp_path / "LaunchAgents"

    with patch("cdo.cli.installer.quit_claude_app"), \
         patch("cdo.cli.installer.run_ollama_launch_3p"), \
         patch("cdo.cli.installer.wait_for_3p_bootstrap", return_value=False), \
         patch("cdo.cli.installer.open_claude_app"), \
         patch("cdo.cli.installer.load_launch_agent"), \
         patch("cdo.cli.installer.load_web_mcp_launch_agent"):
        result = runner.invoke(main, [
            "install",
            "--base-dir", str(base),
            "--launch-agent-dir", str(la_base),
            "--cdo-exec", "/usr/local/bin/cdo",
        ])
    assert result.exit_code != 0, result.output
    assert "did not finish bootstrapping" in result.output
    assert "OLLAMA_API_KEY" in result.output
    # And we should NOT have written the gateway config (avoid corrupting
    # a future install attempt where ollama launch succeeds).
    assert not (base / "configLibrary"
                / "00000000-0000-4000-8000-000000000114.json").exists()


def test_install_continues_when_3p_bootstrap_succeeds(tmp_path):
    """Inverse: when bootstrap succeeds, install proceeds through the rest
    of the flow (write config, install LaunchAgent, reopen)."""
    from unittest.mock import patch
    runner = CliRunner()
    base = tmp_path / "Claude-3p"
    la_base = tmp_path / "LaunchAgents"

    with patch("cdo.cli.installer.quit_claude_app"), \
         patch("cdo.cli.installer.run_ollama_launch_3p") as ollama, \
         patch("cdo.cli.installer.wait_for_3p_bootstrap", return_value=True) as wait, \
         patch("cdo.cli.installer.open_claude_app"), \
         patch("cdo.cli.installer.load_launch_agent"), \
         patch("cdo.cli.installer.load_web_mcp_launch_agent"):
        result = runner.invoke(main, [
            "install",
            "--base-dir", str(base),
            "--launch-agent-dir", str(la_base),
            "--cdo-exec", "/usr/local/bin/cdo",
        ])
    assert result.exit_code == 0, result.output
    assert ollama.call_count == 1
    assert wait.call_count == 1
    assert (base / "configLibrary"
            / "00000000-0000-4000-8000-000000000114.json").exists()


def test_install_writes_mcp_config_when_camofox_present(tmp_path):
    """install must register cdo-web-mcp under the `managedMcpServers`
    field in the gateway config. That's the schema Claude Desktop's
    enterprise-config safeParse actually validates (discovered via
    reverse-engineering of app.asar). It expects a LIST of remote-MCP
    descriptors keyed by name+url+transport."""
    from unittest.mock import patch
    runner = CliRunner()
    base = tmp_path / "Claude-3p"
    la_base = tmp_path / "LaunchAgents"

    with patch("cdo.cli.installer.quit_claude_app"), \
         patch("cdo.cli.installer.run_ollama_launch_3p"), \
         patch("cdo.cli.installer.wait_for_3p_bootstrap", return_value=True), \
         patch("cdo.cli.installer.open_claude_app"), \
         patch("cdo.cli.installer.load_launch_agent"), \
         patch("cdo.cli.installer.load_web_mcp_launch_agent"), \
         patch("cdo.cli.installer.load_chrome_mcp_launch_agent"), \
         patch("cdo.cli.installer.load_mac_mcp_launch_agent"):
        result = runner.invoke(main, [
            "install",
            "--base-dir", str(base),
            "--launch-agent-dir", str(la_base),
            "--cdo-exec", "/usr/local/bin/cdo",
        ])
    assert result.exit_code == 0, result.output
    import json
    cfg_path = base / "configLibrary" / "00000000-0000-4000-8000-000000000114.json"
    assert cfg_path.exists()
    body = json.loads(cfg_path.read_text())
    # New schema: managedMcpServers (NOT mcpServers), array of
    # {name, url, transport} entries — all three MCP servers.
    assert body["managedMcpServers"] == [
        {"name": "cdo-web",    "url": "http://127.0.0.1:9378/sse",
         "transport": "sse"},
        {"name": "cdo-chrome", "url": "http://127.0.0.1:9379/sse",
         "transport": "sse"},
        {"name": "cdo-mac",    "url": "http://127.0.0.1:9380/sse",
         "transport": "sse"},
    ]
    # gateway URL must still be set correctly alongside.
    assert body["inferenceProvider"] == "gateway"


def test_restore_drops_mcp_entry(tmp_path):
    """restore should clean up our MCP entry too (the whole Claude-3p
    dir is removed, but verify the entry IS gone afterwards)."""
    from unittest.mock import patch
    runner = CliRunner()
    base = tmp_path / "Claude-3p"
    la_base = tmp_path / "LaunchAgents"

    # First install (writes the gateway config with managedMcpServers inside).
    with patch("cdo.cli.installer.quit_claude_app"), \
         patch("cdo.cli.installer.run_ollama_launch_3p"), \
         patch("cdo.cli.installer.wait_for_3p_bootstrap", return_value=True), \
         patch("cdo.cli.installer.open_claude_app"), \
         patch("cdo.cli.installer.load_launch_agent"), \
         patch("cdo.cli.installer.load_web_mcp_launch_agent"):
        runner.invoke(main, [
            "install", "--base-dir", str(base),
            "--launch-agent-dir", str(la_base),
            "--cdo-exec", "/usr/local/bin/cdo", "--no-launch"])
    cfg_file = base / "configLibrary" / "00000000-0000-4000-8000-000000000114.json"
    assert cfg_file.exists()
    # Then restore.
    with patch("cdo.cli.installer.quit_claude_app"), \
         patch("cdo.cli.installer.unload_launch_agent"), \
         patch("cdo.cli.installer.unload_web_mcp_launch_agent"), \
         patch("cdo.cli.installer.open_claude_app"):
        runner.invoke(main, [
            "restore", "--base-dir", str(base),
            "--launch-agent-dir", str(la_base)])
    assert not base.exists(), "Claude-3p dir removed in restore"
