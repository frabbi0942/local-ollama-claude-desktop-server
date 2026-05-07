"""macOS installer: Claude-3p config + LaunchAgent + Claude.app lifecycle."""

from __future__ import annotations

import json
import shutil
from dataclasses import dataclass, field
from pathlib import Path

_CONFIG_UUID = "00000000-0000-4000-8000-000000000114"


def _default_base_dir() -> Path:
    return Path.home() / "Library" / "Application Support" / "Claude-3p"


@dataclass
class Claude3pPaths:
    """Filesystem layout under Claude.app's alternate user-data directory."""

    base_dir: Path = field(default_factory=_default_base_dir)

    @property
    def config_dir(self) -> Path:
        return self.base_dir / "configLibrary"

    @property
    def config_file(self) -> Path:
        return self.config_dir / f"{_CONFIG_UUID}.json"

    @property
    def meta_file(self) -> Path:
        return self.config_dir / "_meta.json"


def write_claude3p_config(
    paths: Claude3pPaths,
    *,
    gateway_url: str,
    gateway_api_key: str,
    mcp_servers: dict | None = None,
) -> None:
    """Write the gateway config files Claude.app reads in 3P mode.

    Claude Desktop's [custom-3p] log line "Credentials loaded from
    enterprise config { ... mcpServerCount: N }" shows that MCP servers
    are loaded from the SAME file as the gateway credentials, NOT from
    a separate mcp.json. So we merge `mcp_servers` into this file.
    """
    paths.config_dir.mkdir(parents=True, exist_ok=True)
    cfg = {
        "inferenceProvider": "gateway",
        "inferenceGatewayBaseUrl": gateway_url,
        "inferenceGatewayApiKey": gateway_api_key,
        "disableDeploymentModeChooser": True,
    }
    if mcp_servers:
        cfg["mcpServers"] = mcp_servers
    paths.config_file.write_text(json.dumps(cfg, indent=2))
    meta = {"entries": [_CONFIG_UUID]}
    paths.meta_file.write_text(json.dumps(meta))


def remove_claude3p_config(paths: Claude3pPaths) -> None:
    """Remove the Claude-3p directory entirely. No-op if absent."""
    if paths.base_dir.exists():
        shutil.rmtree(paths.base_dir)


# These files are written by Claude.app the first time it runs in 3P mode
# and are evidence that bootstrap has already happened. If any one of them
# exists, we can skip the `ollama launch claude-desktop` call (which now
# requires OLLAMA_API_KEY) and just reopen Claude with --user-data-dir.
_BOOTSTRAP_MARKERS = ("Local State", "Cookies", "Preferences")


def is_claude3p_bootstrapped(paths: Claude3pPaths) -> bool:
    """Return True if Claude.app has previously initialized the 3P profile.

    The 3P bootstrap (via `ollama launch claude-desktop`) writes the gateway
    config AND relaunches Claude pointing at the alternate user-data-dir.
    Claude on first launch then writes Electron state files (Local State,
    Cookies, Preferences) into that directory. The presence of any of those
    files means subsequent launches can use --user-data-dir directly without
    re-running the ollama bootstrap.

    Returns False if the directory is missing or contains only our own config
    files (i.e. cdo wrote the gateway config but Claude never opened it).
    """
    if not paths.base_dir.exists():
        return False
    return any(
        (paths.base_dir / marker).exists() for marker in _BOOTSTRAP_MARKERS
    )


import subprocess

_LAUNCH_AGENT_LABEL = "com.cdo.proxy"


def _default_launch_agent_dir() -> Path:
    return Path.home() / "Library" / "LaunchAgents"


@dataclass
class LaunchAgentPaths:
    base_dir: Path = field(default_factory=_default_launch_agent_dir)

    @property
    def plist_file(self) -> Path:
        return self.base_dir / f"{_LAUNCH_AGENT_LABEL}.plist"


def write_launch_agent(paths: LaunchAgentPaths, *, cdo_exec_path: str) -> None:
    """Write a LaunchAgent .plist that runs `cdo serve` at login."""
    paths.base_dir.mkdir(parents=True, exist_ok=True)
    log_dir = Path.home() / "Library" / "Logs" / "cdo"
    log_dir.mkdir(parents=True, exist_ok=True)
    plist = f"""\
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key>
    <string>{_LAUNCH_AGENT_LABEL}</string>
    <key>ProgramArguments</key>
    <array>
        <string>{cdo_exec_path}</string>
        <string>serve</string>
    </array>
    <key>RunAtLoad</key>
    <true/>
    <key>KeepAlive</key>
    <true/>
    <key>StandardOutPath</key>
    <string>{log_dir}/cdo.log</string>
    <key>StandardErrorPath</key>
    <string>{log_dir}/cdo.err.log</string>
</dict>
</plist>
"""
    paths.plist_file.write_text(plist)


def remove_launch_agent(paths: LaunchAgentPaths) -> None:
    """Remove the LaunchAgent .plist. No-op if absent."""
    if paths.plist_file.exists():
        paths.plist_file.unlink()


def load_launch_agent(paths: LaunchAgentPaths) -> None:
    """Load the LaunchAgent into launchd (starts the proxy now and at login)."""
    subprocess.run(
        ["launchctl", "load", "-w", str(paths.plist_file)],
        check=False,
    )


def unload_launch_agent(paths: LaunchAgentPaths) -> None:
    """Unload the LaunchAgent from launchd. No-op if not loaded."""
    if paths.plist_file.exists():
        subprocess.run(
            ["launchctl", "unload", "-w", str(paths.plist_file)],
            check=False,
        )


def quit_claude_app() -> None:
    """Quit Claude.app via osascript; fall back to pkill on failure."""
    try:
        subprocess.run(
            ["osascript", "-e", 'tell application "Claude" to quit'],
            check=True,
            capture_output=True,
            timeout=10,
        )
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
        # Best-effort fallback if Claude isn't running or refuses to quit.
        subprocess.run(["pkill", "-f", "Claude.app"], check=False)


def open_claude_app(user_data_dir: Path | None = None) -> None:
    """Open Claude.app, optionally pointed at an alternate user-data dir.

    Without `user_data_dir`, opens Claude in its default profile (normal
    Anthropic-cloud mode). With `user_data_dir`, passes
    `--user-data-dir=PATH` through `open -a Claude --args ...` so Claude
    runs against that profile — e.g. the Claude-3p directory in our case.

    Once 3P mode has been bootstrapped once via `ollama launch
    claude-desktop`, the auth state lives inside the user-data-dir and
    subsequent launches via this path stay in 3P mode without re-running
    the bootstrap.
    """
    cmd = ["open", "-a", "Claude"]
    if user_data_dir is not None:
        cmd += ["--args", f"--user-data-dir={user_data_dir}"]
    subprocess.run(cmd, check=False)


def run_ollama_launch_3p() -> None:
    """Invoke `ollama launch claude-desktop` (no --config).

    Side effects (this is what we depend on):
      1. Quits any running Claude.app
      2. Writes a Claude-3p gateway config (with the WRONG url —
         `https://ollama.com`) — caller MUST overwrite this with the correct
         local-proxy URL afterwards
      3. Relaunches Claude.app in 3P mode pointed at the Claude-3p profile

    IMPORTANT: this returns IMMEDIATELY after spawning Claude.app — Claude
    takes 2–5s to write its Electron profile files (Local State, Cookies,
    Preferences). Killing Claude before those land leaves a half-baked
    profile that crashes on subsequent --user-data-dir launches. Callers
    that intend to quit Claude afterwards should call
    `wait_for_3p_bootstrap()` first to let the profile finish initializing.

    Why we use this instead of `ollama launch claude-desktop --config`:
    `--config` ALSO writes the bad URL but does NOT relaunch Claude in
    3P mode. Claude.app's 3P-mode activation is bound up with the
    relaunch, not just with the config file's presence — pointing Claude
    at the alternate user-data-dir via `--user-data-dir` alone leaves it
    in normal claude.ai-login mode. So the bootstrap requires the
    relaunch side-effect.
    """
    subprocess.run(
        ["ollama", "launch", "claude-desktop"],
        check=False,
    )


def wait_for_3p_bootstrap(
    paths: Claude3pPaths, timeout: float = 30.0, poll_interval: float = 0.5
) -> bool:
    """Block until Claude.app has finished writing the Claude-3p profile,
    or `timeout` seconds elapse. Returns True if bootstrap completed.

    "Bootstrap completed" means at least one of the marker files exists
    (Local State, Cookies, Preferences) — see is_claude3p_bootstrapped.

    This MUST be called between `run_ollama_launch_3p()` and any operation
    that quits Claude or modifies the profile. Without it, the installer
    races Claude's initialization and corrupts the profile.
    """
    import time

    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if is_claude3p_bootstrapped(paths):
            return True
        time.sleep(poll_interval)
    return False


def write_mcp_config(
    paths: Claude3pPaths, *, server_name: str, command: str,
    env: dict[str, str],
) -> None:
    """Write or merge an MCP server entry into Claude-3p's mcp.json.

    Format follows Anthropic's MCP spec:
        {"mcpServers": {"<name>": {"command": "...", "env": {...}}}}

    Idempotent: re-running with the same `server_name` updates that entry
    without affecting other entries.
    """
    paths.base_dir.mkdir(parents=True, exist_ok=True)
    cfg_file = paths.base_dir / "mcp.json"
    existing: dict = {}
    if cfg_file.exists():
        try:
            existing = json.loads(cfg_file.read_text())
        except (ValueError, OSError):
            existing = {}
    servers = existing.setdefault("mcpServers", {})
    servers[server_name] = {"command": command, "env": env}
    cfg_file.write_text(json.dumps(existing, indent=2))


def remove_mcp_config_entry(paths: Claude3pPaths, *, server_name: str) -> None:
    """Drop a single MCP server entry from mcp.json. No-op if absent."""
    cfg_file = paths.base_dir / "mcp.json"
    if not cfg_file.exists():
        return
    try:
        existing = json.loads(cfg_file.read_text())
    except (ValueError, OSError):
        return
    servers = existing.get("mcpServers", {})
    if server_name in servers:
        del servers[server_name]
        cfg_file.write_text(json.dumps(existing, indent=2))
