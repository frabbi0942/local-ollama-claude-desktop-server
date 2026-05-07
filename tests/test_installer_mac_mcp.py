"""Tests for the MacMcpLaunchAgentPaths installer plumbing.

Mirrors test_installer_chrome_mcp.py — same shape, just for the
mac-mcp LaunchAgent.
"""
from cdo import installer


def test_mac_mcp_launch_agent_paths_default():
    paths = installer.MacMcpLaunchAgentPaths()
    assert paths.plist_file.name == "com.cdo.mac-mcp.plist"


def test_write_mac_mcp_launch_agent(tmp_path):
    paths = installer.MacMcpLaunchAgentPaths(base_dir=tmp_path)
    installer.write_mac_mcp_launch_agent(
        paths,
        cdo_mac_mcp_exec_path="/usr/local/bin/cdo-mac-mcp",
        port=9380,
    )
    text = paths.plist_file.read_text()
    assert "<string>com.cdo.mac-mcp</string>" in text
    assert "/usr/local/bin/cdo-mac-mcp" in text
    assert "<key>CDO_MAC_MCP_TRANSPORT</key>" in text
    assert "<string>sse</string>" in text
    assert "<key>CDO_MAC_MCP_PORT</key>" in text
    assert "<string>9380</string>" in text
    assert "mac-mcp.log" in text
    assert "mac-mcp.err.log" in text
    # Safe-mode by default — DANGER_MODE flag must NOT be in the plist.
    assert "DANGER_MODE" not in text


def test_write_mac_mcp_launch_agent_custom_port(tmp_path):
    paths = installer.MacMcpLaunchAgentPaths(base_dir=tmp_path)
    installer.write_mac_mcp_launch_agent(
        paths, cdo_mac_mcp_exec_path="/x", port=12345)
    assert "<string>12345</string>" in paths.plist_file.read_text()


def test_remove_mac_mcp_launch_agent_idempotent(tmp_path):
    paths = installer.MacMcpLaunchAgentPaths(base_dir=tmp_path)
    installer.remove_mac_mcp_launch_agent(paths)  # no-op
    installer.write_mac_mcp_launch_agent(
        paths, cdo_mac_mcp_exec_path="/x", port=9380)
    assert paths.plist_file.exists()
    installer.remove_mac_mcp_launch_agent(paths)
    assert not paths.plist_file.exists()
    installer.remove_mac_mcp_launch_agent(paths)  # idempotent


def test_load_unload_helpers_exist():
    assert callable(installer.load_mac_mcp_launch_agent)
    assert callable(installer.unload_mac_mcp_launch_agent)
