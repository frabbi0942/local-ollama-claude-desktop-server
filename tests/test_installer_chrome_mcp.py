"""Tests for the ChromeMcpLaunchAgentPaths installer plumbing.

Mirrors tests for WebMcpLaunchAgentPaths — same shape (paths, write,
remove, idempotence) just for the chrome-mcp LaunchAgent.
"""
from cdo import installer


def test_chrome_mcp_launch_agent_paths_default():
    paths = installer.ChromeMcpLaunchAgentPaths()
    assert paths.plist_file.name == "com.cdo.chrome-mcp.plist"


def test_write_chrome_mcp_launch_agent(tmp_path):
    paths = installer.ChromeMcpLaunchAgentPaths(base_dir=tmp_path)
    installer.write_chrome_mcp_launch_agent(
        paths,
        cdo_chrome_mcp_exec_path="/usr/local/bin/cdo-chrome-mcp",
        port=9379,
    )
    text = paths.plist_file.read_text()
    assert "<string>com.cdo.chrome-mcp</string>" in text
    assert "/usr/local/bin/cdo-chrome-mcp" in text
    assert "<key>CDO_CHROME_MCP_TRANSPORT</key>" in text
    assert "<string>sse</string>" in text
    assert "<key>CDO_CHROME_MCP_PORT</key>" in text
    assert "<string>9379</string>" in text
    # Log paths reference ~/Library/Logs/cdo/chrome-mcp.{log,err.log}
    assert "chrome-mcp.log" in text
    assert "chrome-mcp.err.log" in text


def test_write_chrome_mcp_launch_agent_custom_port(tmp_path):
    paths = installer.ChromeMcpLaunchAgentPaths(base_dir=tmp_path)
    installer.write_chrome_mcp_launch_agent(
        paths, cdo_chrome_mcp_exec_path="/x", port=12345)
    assert "<string>12345</string>" in paths.plist_file.read_text()


def test_remove_chrome_mcp_launch_agent_idempotent(tmp_path):
    paths = installer.ChromeMcpLaunchAgentPaths(base_dir=tmp_path)
    # No-op on absent
    installer.remove_chrome_mcp_launch_agent(paths)
    # Write then remove
    installer.write_chrome_mcp_launch_agent(
        paths, cdo_chrome_mcp_exec_path="/x", port=9379)
    assert paths.plist_file.exists()
    installer.remove_chrome_mcp_launch_agent(paths)
    assert not paths.plist_file.exists()
    # Idempotent on second call
    installer.remove_chrome_mcp_launch_agent(paths)


def test_load_unload_helpers_exist():
    """Smoke test: just verify the load/unload functions are importable.
    Their behavior wraps `launchctl` subprocess calls and is harder to
    test without mocks; we trust subprocess.run(check=False) semantics.
    """
    assert callable(installer.load_chrome_mcp_launch_agent)
    assert callable(installer.unload_chrome_mcp_launch_agent)
