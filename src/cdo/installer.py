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
    managed_mcp_servers: list | None = None,
) -> None:
    """Write the gateway config files Claude.app reads in 3P mode.

    `managed_mcp_servers` is the LIST written into the `managedMcpServers`
    field of the enterprise config (the schema Claude Desktop's safeParse
    actually validates — discovered by reverse-engineering app.asar). Each
    entry must have shape:
        {name: str, url: str, transport: "http"|"sse",
         oauth?: bool|object, headers?: dict[str, str]}

    Note: only REMOTE MCP (http/sse over URL) is registrable via this
    enterprise config. Local stdio MCP servers can only be configured
    through Claude Desktop's "Developer Settings" UI.
    """
    paths.config_dir.mkdir(parents=True, exist_ok=True)
    cfg = {
        "inferenceProvider": "gateway",
        "inferenceGatewayBaseUrl": gateway_url,
        "inferenceGatewayApiKey": gateway_api_key,
        "disableDeploymentModeChooser": True,
    }
    if managed_mcp_servers:
        cfg["managedMcpServers"] = managed_mcp_servers
    paths.config_file.write_text(json.dumps(cfg, indent=2))
    # Claude reads `_meta.json` and plucks `appliedId` (a UUID matching one of
    # the *.json files in configLibrary/). Discovered via reverse-engineering
    # — see `TWr()` in app.asar/.vite/build/index.js. Writing `entries: [...]`
    # (our previous format) was silently ignored, causing 3P mode to fail
    # to activate because `bWr()` got an empty config and treated source as
    # "none".
    meta = {"appliedId": _CONFIG_UUID}
    paths.meta_file.write_text(json.dumps(meta))


def remove_claude3p_config(paths: Claude3pPaths) -> None:
    """Remove the Claude-3p directory entirely. No-op if absent."""
    if paths.base_dir.exists():
        shutil.rmtree(paths.base_dir)


def _default_claude_default_dir() -> Path:
    return Path.home() / "Library" / "Application Support" / "Claude"


@dataclass
class ClaudeDefaultPaths:
    """Filesystem layout of the user's *default* Claude.app profile.

    Counterpart to `Claude3pPaths`. We never write into this directory —
    it's read-only source for `import_from_default_profile()`.
    """

    base_dir: Path = field(default_factory=_default_claude_default_dir)


@dataclass
class ImportSummary:
    """Result of `import_from_default_profile`. Used by the CLI to print
    a human-readable summary; tests assert on the counts."""

    extensions_copied: int = 0
    mcp_servers_copied: int = 0
    skipped: list[str] = field(default_factory=list)


# Items we copy verbatim from the default profile. Each is one of:
#   ("dir", relpath)  — directory tree
#   ("file", relpath) — single file
# Anything not on this list is intentionally NOT copied. In particular,
# we EXCLUDE Electron runtime state (Cookies, Local State, IndexedDB,
# Session Storage, Cache, *-journal, DIPS-wal, Preferences) — those are
# tied to the source profile's encryption key and have on-disk locks;
# copying them produces a wedged Claude-3p profile.
_IMPORT_ITEMS: tuple[tuple[str, str], ...] = (
    ("dir",  "Claude Extensions"),
    ("dir",  "Claude Extensions Settings"),
    ("file", "extensions-installations.json"),
    ("file", "extensions-blocklist.json"),
    ("file", "claude_desktop_config.json"),
)


def import_from_default_profile(
    src: ClaudeDefaultPaths,
    dst: Claude3pPaths,
    *,
    overwrite: bool = False,
) -> ImportSummary:
    """Copy importable connector/extension config from the default
    Claude profile to the Claude-3p profile.

    Behavior:
      - Source items missing → recorded as skipped, no error.
      - Destination already has the item + overwrite=False → skipped.
      - Destination already has the item + overwrite=True → replaced.
      - Electron runtime state is never touched (see `_IMPORT_ITEMS`).

    Returns an `ImportSummary` so the CLI can report what happened
    without re-walking the filesystem.
    """
    summary = ImportSummary()
    if not src.base_dir.exists():
        summary.skipped.append(f"source {src.base_dir} does not exist")
        return summary
    dst.base_dir.mkdir(parents=True, exist_ok=True)

    for kind, rel in _IMPORT_ITEMS:
        src_path = src.base_dir / rel
        dst_path = dst.base_dir / rel
        if not src_path.exists():
            summary.skipped.append(f"{rel} (not in default profile)")
            continue
        if dst_path.exists() and not overwrite:
            summary.skipped.append(f"{rel} (already in 3p profile)")
            continue
        if kind == "dir":
            if dst_path.exists():
                shutil.rmtree(dst_path)
            shutil.copytree(src_path, dst_path)
            if rel == "Claude Extensions":
                summary.extensions_copied = sum(
                    1 for child in dst_path.iterdir() if child.is_dir())
        else:  # file
            dst_path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src_path, dst_path)
            if rel == "claude_desktop_config.json":
                try:
                    body = json.loads(dst_path.read_text())
                    summary.mcp_servers_copied = len(
                        body.get("mcpServers", {}) or {})
                except (ValueError, OSError):
                    pass
    return summary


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


_WEB_MCP_LAUNCH_AGENT_LABEL = "com.cdo.web-mcp"


@dataclass
class WebMcpLaunchAgentPaths:
    """Filesystem layout for the cdo-web-mcp LaunchAgent .plist."""

    base_dir: Path = field(default_factory=_default_launch_agent_dir)

    @property
    def plist_file(self) -> Path:
        return self.base_dir / f"{_WEB_MCP_LAUNCH_AGENT_LABEL}.plist"


def write_web_mcp_launch_agent(
    paths: WebMcpLaunchAgentPaths, *, cdo_web_mcp_exec_path: str,
    port: int = 9378,
) -> None:
    """Write a LaunchAgent .plist that runs cdo-web-mcp as SSE on `port`.

    The Claude Desktop enterprise config's `managedMcpServers` field only
    accepts REMOTE MCP (URL-based, http/sse transport). To make our local
    web-MCP server reachable that way, we run it as a long-lived SSE
    server listening on 127.0.0.1:port via launchd.
    """
    paths.base_dir.mkdir(parents=True, exist_ok=True)
    log_dir = Path.home() / "Library" / "Logs" / "cdo"
    log_dir.mkdir(parents=True, exist_ok=True)
    plist = f"""\
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key>
    <string>{_WEB_MCP_LAUNCH_AGENT_LABEL}</string>
    <key>ProgramArguments</key>
    <array>
        <string>{cdo_web_mcp_exec_path}</string>
    </array>
    <key>EnvironmentVariables</key>
    <dict>
        <key>CDO_WEB_MCP_TRANSPORT</key>
        <string>sse</string>
        <key>CDO_WEB_MCP_PORT</key>
        <string>{port}</string>
        <key>CAMOFOX_URL</key>
        <string>http://localhost:9377</string>
        <key>CAMOFOX_USER_ID</key>
        <string>cdo-web-mcp</string>
    </dict>
    <key>RunAtLoad</key>
    <true/>
    <key>KeepAlive</key>
    <true/>
    <key>StandardOutPath</key>
    <string>{log_dir}/web-mcp.log</string>
    <key>StandardErrorPath</key>
    <string>{log_dir}/web-mcp.err.log</string>
</dict>
</plist>
"""
    paths.plist_file.write_text(plist)


def remove_web_mcp_launch_agent(paths: WebMcpLaunchAgentPaths) -> None:
    """Remove the cdo-web-mcp LaunchAgent .plist. No-op if absent."""
    if paths.plist_file.exists():
        paths.plist_file.unlink()


def load_web_mcp_launch_agent(paths: WebMcpLaunchAgentPaths) -> None:
    """Load the cdo-web-mcp LaunchAgent (start now, run at login)."""
    subprocess.run(
        ["launchctl", "load", "-w", str(paths.plist_file)], check=False,
    )


def unload_web_mcp_launch_agent(paths: WebMcpLaunchAgentPaths) -> None:
    """Unload the cdo-web-mcp LaunchAgent. No-op if not loaded."""
    if paths.plist_file.exists():
        subprocess.run(
            ["launchctl", "unload", "-w", str(paths.plist_file)], check=False,
        )


_CHROME_MCP_LAUNCH_AGENT_LABEL = "com.cdo.chrome-mcp"


@dataclass
class ChromeMcpLaunchAgentPaths:
    """Filesystem layout for the cdo-chrome-mcp LaunchAgent .plist.

    Mirrors WebMcpLaunchAgentPaths. The cdo-chrome-mcp server runs as
    SSE on 127.0.0.1:9379 (default) and is registered with Claude
    Desktop via the gateway config's `managedMcpServers` array.
    """

    base_dir: Path = field(default_factory=_default_launch_agent_dir)

    @property
    def plist_file(self) -> Path:
        return self.base_dir / f"{_CHROME_MCP_LAUNCH_AGENT_LABEL}.plist"


def write_chrome_mcp_launch_agent(
    paths: ChromeMcpLaunchAgentPaths, *, cdo_chrome_mcp_exec_path: str,
    port: int = 9379,
) -> None:
    """Write a LaunchAgent .plist that runs cdo-chrome-mcp as SSE on `port`.

    The Claude Desktop enterprise config's `managedMcpServers` field
    accepts only REMOTE MCP (URL-based, http/sse transport). To make
    cdo-chrome-mcp reachable that way, we run it as a long-lived SSE
    server on 127.0.0.1:port via launchd.
    """
    paths.base_dir.mkdir(parents=True, exist_ok=True)
    log_dir = Path.home() / "Library" / "Logs" / "cdo"
    log_dir.mkdir(parents=True, exist_ok=True)
    plist = f"""\
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key>
    <string>{_CHROME_MCP_LAUNCH_AGENT_LABEL}</string>
    <key>ProgramArguments</key>
    <array>
        <string>{cdo_chrome_mcp_exec_path}</string>
    </array>
    <key>EnvironmentVariables</key>
    <dict>
        <key>CDO_CHROME_MCP_TRANSPORT</key>
        <string>sse</string>
        <key>CDO_CHROME_MCP_PORT</key>
        <string>{port}</string>
    </dict>
    <key>RunAtLoad</key>
    <true/>
    <key>KeepAlive</key>
    <true/>
    <key>StandardOutPath</key>
    <string>{log_dir}/chrome-mcp.log</string>
    <key>StandardErrorPath</key>
    <string>{log_dir}/chrome-mcp.err.log</string>
</dict>
</plist>
"""
    paths.plist_file.write_text(plist)


def remove_chrome_mcp_launch_agent(paths: ChromeMcpLaunchAgentPaths) -> None:
    """Remove the cdo-chrome-mcp LaunchAgent .plist. No-op if absent."""
    if paths.plist_file.exists():
        paths.plist_file.unlink()


def load_chrome_mcp_launch_agent(paths: ChromeMcpLaunchAgentPaths) -> None:
    """Load the cdo-chrome-mcp LaunchAgent (start now, run at login)."""
    subprocess.run(
        ["launchctl", "load", "-w", str(paths.plist_file)], check=False,
    )


def unload_chrome_mcp_launch_agent(paths: ChromeMcpLaunchAgentPaths) -> None:
    """Unload the cdo-chrome-mcp LaunchAgent. No-op if not loaded."""
    if paths.plist_file.exists():
        subprocess.run(
            ["launchctl", "unload", "-w", str(paths.plist_file)], check=False,
        )


_MAC_MCP_LAUNCH_AGENT_LABEL = "com.cdo.mac-mcp"


@dataclass
class MacMcpLaunchAgentPaths:
    """Filesystem layout for the cdo-mac-mcp LaunchAgent .plist.

    Mirrors WebMcpLaunchAgentPaths and ChromeMcpLaunchAgentPaths.
    cdo-mac-mcp runs as SSE on 127.0.0.1:9380 (default) in safe mode
    — no DANGER_MODE flag is written into the plist.
    """

    base_dir: Path = field(default_factory=_default_launch_agent_dir)

    @property
    def plist_file(self) -> Path:
        return self.base_dir / f"{_MAC_MCP_LAUNCH_AGENT_LABEL}.plist"


def write_mac_mcp_launch_agent(
    paths: MacMcpLaunchAgentPaths, *, cdo_mac_mcp_exec_path: str,
    port: int = 9380,
) -> None:
    """Write a LaunchAgent .plist that runs cdo-mac-mcp as SSE on `port`.

    Safe-mode by default — CDO_MAC_MCP_DANGER_MODE is not set in the
    plist's environment, so the server starts with the read/notification
    /open allowlist only.
    """
    paths.base_dir.mkdir(parents=True, exist_ok=True)
    log_dir = Path.home() / "Library" / "Logs" / "cdo"
    log_dir.mkdir(parents=True, exist_ok=True)
    plist = f"""\
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key>
    <string>{_MAC_MCP_LAUNCH_AGENT_LABEL}</string>
    <key>ProgramArguments</key>
    <array>
        <string>{cdo_mac_mcp_exec_path}</string>
    </array>
    <key>EnvironmentVariables</key>
    <dict>
        <key>CDO_MAC_MCP_TRANSPORT</key>
        <string>sse</string>
        <key>CDO_MAC_MCP_PORT</key>
        <string>{port}</string>
    </dict>
    <key>RunAtLoad</key>
    <true/>
    <key>KeepAlive</key>
    <true/>
    <key>StandardOutPath</key>
    <string>{log_dir}/mac-mcp.log</string>
    <key>StandardErrorPath</key>
    <string>{log_dir}/mac-mcp.err.log</string>
</dict>
</plist>
"""
    paths.plist_file.write_text(plist)


def remove_mac_mcp_launch_agent(paths: MacMcpLaunchAgentPaths) -> None:
    """Remove the cdo-mac-mcp LaunchAgent .plist. No-op if absent."""
    if paths.plist_file.exists():
        paths.plist_file.unlink()


def load_mac_mcp_launch_agent(paths: MacMcpLaunchAgentPaths) -> None:
    """Load the cdo-mac-mcp LaunchAgent (start now, run at login)."""
    subprocess.run(
        ["launchctl", "load", "-w", str(paths.plist_file)], check=False,
    )


def unload_mac_mcp_launch_agent(paths: MacMcpLaunchAgentPaths) -> None:
    """Unload the cdo-mac-mcp LaunchAgent. No-op if not loaded."""
    if paths.plist_file.exists():
        subprocess.run(
            ["launchctl", "unload", "-w", str(paths.plist_file)], check=False,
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
