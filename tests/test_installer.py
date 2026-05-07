import json
from pathlib import Path

import pytest

from cdo.installer import (
    Claude3pPaths,
    write_claude3p_config,
    remove_claude3p_config,
)


def test_write_claude3p_config_creates_files(tmp_path: Path):
    paths = Claude3pPaths(base_dir=tmp_path / "Claude-3p")
    write_claude3p_config(paths, gateway_url="http://127.0.0.1:4000",
                          gateway_api_key="cdo")
    cfg_file = paths.config_file
    meta_file = paths.meta_file
    assert cfg_file.exists()
    assert meta_file.exists()
    body = json.loads(cfg_file.read_text())
    assert body["inferenceProvider"] == "gateway"
    assert body["inferenceGatewayBaseUrl"] == "http://127.0.0.1:4000"
    assert body["inferenceGatewayApiKey"] == "cdo"
    assert body["disableDeploymentModeChooser"] is True
    meta = json.loads(meta_file.read_text())
    # Claude reads `appliedId` (not `entries`!) — see TWr() in app.asar.
    assert meta == {"appliedId": "00000000-0000-4000-8000-000000000114"}


def test_write_claude3p_config_idempotent(tmp_path: Path):
    paths = Claude3pPaths(base_dir=tmp_path / "Claude-3p")
    write_claude3p_config(paths, gateway_url="http://127.0.0.1:4000",
                          gateway_api_key="cdo")
    write_claude3p_config(paths, gateway_url="http://127.0.0.1:4000",
                          gateway_api_key="cdo")
    body = json.loads(paths.config_file.read_text())
    assert body["inferenceGatewayBaseUrl"] == "http://127.0.0.1:4000"


def test_remove_claude3p_config_deletes_directory(tmp_path: Path):
    paths = Claude3pPaths(base_dir=tmp_path / "Claude-3p")
    write_claude3p_config(paths, gateway_url="http://127.0.0.1:4000",
                          gateway_api_key="cdo")
    assert paths.base_dir.exists()
    remove_claude3p_config(paths)
    assert not paths.base_dir.exists()


def test_remove_claude3p_config_idempotent(tmp_path: Path):
    paths = Claude3pPaths(base_dir=tmp_path / "does-not-exist")
    # Should not raise
    remove_claude3p_config(paths)


def test_default_paths_point_at_application_support():
    paths = Claude3pPaths()
    assert "Application Support" in str(paths.base_dir)
    assert paths.base_dir.name == "Claude-3p"
    assert paths.config_file.name == "00000000-0000-4000-8000-000000000114.json"
    assert paths.meta_file.name == "_meta.json"


import subprocess
from unittest.mock import MagicMock, patch

from cdo.installer import (
    LaunchAgentPaths,
    write_launch_agent,
    remove_launch_agent,
    quit_claude_app,
    open_claude_app,
)


def test_write_launch_agent_creates_plist(tmp_path: Path):
    paths = LaunchAgentPaths(base_dir=tmp_path / "LaunchAgents")
    write_launch_agent(paths, cdo_exec_path="/usr/local/bin/cdo")
    assert paths.plist_file.exists()
    content = paths.plist_file.read_text()
    assert "com.cdo.proxy" in content
    assert "/usr/local/bin/cdo" in content
    assert "<string>serve</string>" in content


def test_remove_launch_agent_deletes_plist(tmp_path: Path):
    paths = LaunchAgentPaths(base_dir=tmp_path / "LaunchAgents")
    write_launch_agent(paths, cdo_exec_path="/usr/local/bin/cdo")
    assert paths.plist_file.exists()
    remove_launch_agent(paths)
    assert not paths.plist_file.exists()


def test_remove_launch_agent_idempotent(tmp_path: Path):
    paths = LaunchAgentPaths(base_dir=tmp_path / "LaunchAgents")
    remove_launch_agent(paths)  # no-op


def test_quit_claude_app_uses_osascript():
    with patch("cdo.installer.subprocess.run") as run:
        run.return_value = MagicMock(returncode=0)
        quit_claude_app()
    args, kwargs = run.call_args_list[0]
    assert args[0][0] == "osascript"
    assert "Claude" in " ".join(args[0])


def test_quit_claude_app_falls_back_to_pkill_on_failure():
    with patch("cdo.installer.subprocess.run") as run:
        run.side_effect = [
            subprocess.CalledProcessError(1, "osascript"),  # osascript fails
            MagicMock(returncode=0),  # pkill succeeds (or no-op)
        ]
        quit_claude_app()
    assert run.call_count == 2
    assert run.call_args_list[1][0][0][0] == "pkill"


def test_open_claude_app_uses_open_dash_a():
    with patch("cdo.installer.subprocess.run") as run:
        run.return_value = MagicMock(returncode=0)
        open_claude_app()
    args, _ = run.call_args_list[0]
    assert args[0][0] == "open"
    assert args[0][1] == "-a"
    assert args[0][2] == "Claude"


def test_open_claude_app_passes_user_data_dir_when_provided(tmp_path: Path):
    """Regression: Claude.app default profile may have stale OAuth state;
    after `cdo install --launch`, we MUST point Claude at Claude-3p via
    --user-data-dir or it opens the (potentially broken) default profile."""
    target = tmp_path / "Claude-3p"
    with patch("cdo.installer.subprocess.run") as run:
        run.return_value = MagicMock(returncode=0)
        open_claude_app(user_data_dir=target)
    args, _ = run.call_args_list[0]
    cmd = args[0]
    assert cmd[:3] == ["open", "-a", "Claude"]
    assert "--args" in cmd
    user_data_arg = next(a for a in cmd if a.startswith("--user-data-dir="))
    assert user_data_arg == f"--user-data-dir={target}"


def test_open_claude_app_omits_user_data_dir_by_default():
    """Calling without args opens the default profile — used by `cdo restore`."""
    with patch("cdo.installer.subprocess.run") as run:
        run.return_value = MagicMock(returncode=0)
        open_claude_app()
    args, _ = run.call_args_list[0]
    cmd = args[0]
    assert cmd == ["open", "-a", "Claude"]


def test_is_claude3p_bootstrapped_false_when_dir_missing(tmp_path: Path):
    from cdo.installer import is_claude3p_bootstrapped
    paths = Claude3pPaths(base_dir=tmp_path / "nonexistent")
    assert is_claude3p_bootstrapped(paths) is False


def test_is_claude3p_bootstrapped_false_when_only_our_config(tmp_path: Path):
    """Our gateway config alone is NOT a bootstrap signal — Claude needs to
    have written its own Electron state files for the profile to be ready."""
    from cdo.installer import is_claude3p_bootstrapped
    paths = Claude3pPaths(base_dir=tmp_path / "Claude-3p")
    write_claude3p_config(paths, gateway_url="http://x", gateway_api_key="cdo")
    assert is_claude3p_bootstrapped(paths) is False


def test_is_claude3p_bootstrapped_true_when_local_state_exists(tmp_path: Path):
    from cdo.installer import is_claude3p_bootstrapped
    paths = Claude3pPaths(base_dir=tmp_path / "Claude-3p")
    paths.base_dir.mkdir(parents=True)
    (paths.base_dir / "Local State").write_text("{}")
    assert is_claude3p_bootstrapped(paths) is True


def test_is_claude3p_bootstrapped_true_when_cookies_exists(tmp_path: Path):
    from cdo.installer import is_claude3p_bootstrapped
    paths = Claude3pPaths(base_dir=tmp_path / "Claude-3p")
    paths.base_dir.mkdir(parents=True)
    (paths.base_dir / "Cookies").write_text("")
    assert is_claude3p_bootstrapped(paths) is True


def test_wait_for_3p_bootstrap_succeeds_when_markers_appear(tmp_path: Path):
    """If the marker files appear within the timeout, returns True."""
    import threading
    import time as time_module
    from cdo.installer import wait_for_3p_bootstrap

    paths = Claude3pPaths(base_dir=tmp_path / "Claude-3p")

    def write_marker():
        time_module.sleep(0.3)
        paths.base_dir.mkdir(parents=True, exist_ok=True)
        (paths.base_dir / "Local State").write_text("{}")

    threading.Thread(target=write_marker).start()
    assert wait_for_3p_bootstrap(paths, timeout=2.0, poll_interval=0.1) is True


def test_wait_for_3p_bootstrap_returns_false_on_timeout(tmp_path: Path):
    """If markers never appear, returns False after timeout (no crash)."""
    from cdo.installer import wait_for_3p_bootstrap

    paths = Claude3pPaths(base_dir=tmp_path / "Claude-3p-empty")
    assert wait_for_3p_bootstrap(paths, timeout=0.3, poll_interval=0.1) is False


def test_wait_for_3p_bootstrap_returns_immediately_when_already_done(tmp_path: Path):
    """If markers already exist when called, returns True without waiting."""
    import time as time_module
    from cdo.installer import wait_for_3p_bootstrap

    paths = Claude3pPaths(base_dir=tmp_path / "Claude-3p")
    paths.base_dir.mkdir(parents=True)
    (paths.base_dir / "Local State").write_text("{}")

    start = time_module.monotonic()
    assert wait_for_3p_bootstrap(paths, timeout=10.0) is True
    elapsed = time_module.monotonic() - start
    assert elapsed < 0.5, f"should return fast, took {elapsed}s"


def test_write_web_mcp_launch_agent_creates_plist(tmp_path: Path):
    """The cdo-web-mcp LaunchAgent plist must encode SSE transport, the
    chosen port, and the cdo-web-mcp exec path so launchd starts it as
    an HTTP/SSE server reachable at the URL we register in
    managedMcpServers."""
    from cdo.installer import (
        WebMcpLaunchAgentPaths,
        write_web_mcp_launch_agent,
    )

    paths = WebMcpLaunchAgentPaths(base_dir=tmp_path / "LaunchAgents")
    write_web_mcp_launch_agent(
        paths, cdo_web_mcp_exec_path="/usr/local/bin/cdo-web-mcp", port=9378)
    assert paths.plist_file.exists()
    content = paths.plist_file.read_text()
    # Label and exec path
    assert "com.cdo.web-mcp" in content
    assert "/usr/local/bin/cdo-web-mcp" in content
    # SSE transport via env var
    assert "CDO_WEB_MCP_TRANSPORT" in content
    assert "<string>sse</string>" in content
    # Port via env var
    assert "CDO_WEB_MCP_PORT" in content
    assert "<string>9378</string>" in content
    # Camofox env preserved
    assert "CAMOFOX_URL" in content


def test_write_web_mcp_launch_agent_uses_default_port(tmp_path: Path):
    from cdo.installer import (
        WebMcpLaunchAgentPaths,
        write_web_mcp_launch_agent,
    )

    paths = WebMcpLaunchAgentPaths(base_dir=tmp_path / "LaunchAgents")
    write_web_mcp_launch_agent(
        paths, cdo_web_mcp_exec_path="/usr/local/bin/cdo-web-mcp")
    content = paths.plist_file.read_text()
    assert "<string>9378</string>" in content


def test_remove_web_mcp_launch_agent_deletes_plist(tmp_path: Path):
    from cdo.installer import (
        WebMcpLaunchAgentPaths,
        write_web_mcp_launch_agent,
        remove_web_mcp_launch_agent,
    )

    paths = WebMcpLaunchAgentPaths(base_dir=tmp_path / "LaunchAgents")
    write_web_mcp_launch_agent(
        paths, cdo_web_mcp_exec_path="/usr/local/bin/cdo-web-mcp")
    assert paths.plist_file.exists()
    remove_web_mcp_launch_agent(paths)
    assert not paths.plist_file.exists()


def test_remove_web_mcp_launch_agent_idempotent(tmp_path: Path):
    from cdo.installer import (
        WebMcpLaunchAgentPaths,
        remove_web_mcp_launch_agent,
    )
    paths = WebMcpLaunchAgentPaths(base_dir=tmp_path / "LaunchAgents")
    remove_web_mcp_launch_agent(paths)  # no-op


def test_web_mcp_launch_agent_default_paths_in_launch_agents_dir():
    from cdo.installer import WebMcpLaunchAgentPaths
    paths = WebMcpLaunchAgentPaths()
    assert "LaunchAgents" in str(paths.base_dir)
    assert paths.plist_file.name == "com.cdo.web-mcp.plist"
