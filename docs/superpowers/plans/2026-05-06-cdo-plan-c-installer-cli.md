# cdo Plan C — macOS Installer + CLI

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development to implement this plan task-by-task.

**Goal:** Wrap the working proxy (Plans A + B) in a single-command install experience matching the docs spec §4. After Plan C, the user runs `cdo install --launch` and Claude Desktop boots in 3P mode pointed at our local proxy.

**Architecture:** A new `installer.py` module owns macOS-specific work (Claude-3p config write, LaunchAgent install, Claude.app lifecycle via osascript). A new `cli.py` exposes click-based commands. Both delegate to existing modules where possible — `cdo serve` is a thin wrapper over `uvicorn cdo.server:app`, `cdo doctor` calls `OllamaClient.list_models()`.

**Tech Stack:** Click (CLI parsing), `subprocess` (for `osascript`, `open`, `ollama launch claude-desktop --config`, `pkill`), `plistlib` (LaunchAgent .plist write), `uvicorn` (reused — already a dep).

**Spec:** `docs/superpowers/specs/2026-05-06-claude-desktop-ollama-bridge-design.md` §4

**Out of scope (deferred to v0.2 or later):**
- Linux + Windows installer support
- Pre-built standalone PyInstaller binary
- Web dashboard at `/`
- Self-update via `cdo update` actually executing the upgrade (we just print the command)
- Reverse-engineering Claude.app's profile-discovery env var

**After Plan C:** A user installs once with `pipx install claude-desktop-ollama` (or `uv tool install`) and runs `cdo install --launch`. The proxy starts at login via LaunchAgent, Claude.app opens pointed at the local gateway, `cdo doctor` reports green.

---

## File structure (created during Plan C)

```
.
├── pyproject.toml                # Modified — add click dep + [project.scripts]
├── src/cdo/
│   ├── __main__.py               # NEW — `python -m cdo`
│   ├── cli.py                    # NEW — click group + commands
│   └── installer.py              # NEW — macOS-specific install/restore
└── tests/
    ├── test_cli.py               # NEW
    └── test_installer.py         # NEW
```

---

## Task C1: CLI bootstrap

**Files:**
- Modify: `pyproject.toml` — add `click>=8.1` dep + `[project.scripts]`
- Create: `src/cdo/cli.py`
- Create: `src/cdo/__main__.py`
- Create: `tests/test_cli.py`

- [ ] **Step C1.1: Add click dep + script entry**

In `pyproject.toml`, add to `dependencies`:
```toml
    "click>=8.1",
```

Add a new top-level section:
```toml
[project.scripts]
cdo = "cdo.cli:main"
```

- [ ] **Step C1.2: Reinstall**

```bash
source .venv/bin/activate
uv pip install -e ".[dev]"
which cdo
```
Expected: `which cdo` returns a path inside `.venv/bin/`.

- [ ] **Step C1.3: Write the CLI scaffold**

Create `src/cdo/cli.py`:
```python
"""cdo command-line entry point."""

from __future__ import annotations

import click

from cdo import __version__


@click.group(help="Run Claude Desktop on local Ollama models.")
@click.version_option(__version__, "--version", "-V", prog_name="cdo")
def main() -> None:
    """Top-level cdo command."""


@main.command(help="Run the proxy server in the foreground.")
@click.option("--host", default=None, help="Bind host (overrides config).")
@click.option("--port", type=int, default=None, help="Bind port (overrides config).")
def serve(host: str | None, port: int | None) -> None:
    from cdo.config import load_config
    import uvicorn

    cfg = load_config()
    uvicorn.run(
        "cdo.server:app",
        host=host or cfg.server.host,
        port=port or cfg.server.port,
        log_level=cfg.server.log_level,
        reload=False,
    )


@main.command(help="Diagnose proxy + Ollama configuration.")
def doctor() -> None:
    from cdo.cli_doctor import run_doctor
    raise SystemExit(run_doctor())
```

Create `src/cdo/__main__.py`:
```python
from cdo.cli import main

if __name__ == "__main__":
    main()
```

- [ ] **Step C1.4: Write the test**

Create `tests/test_cli.py`:
```python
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
```

- [ ] **Step C1.5: Run tests**

```bash
pytest tests/test_cli.py -v
```
Expected: 3 passed.

Note: the `doctor` command will fail to import `cdo.cli_doctor` at runtime (module not yet created) but that's fine — the tests above only exercise `--help`, `--version`, and unknown-command, none of which run `doctor`.

- [ ] **Step C1.6: Commit**

```bash
git add pyproject.toml src/cdo/cli.py src/cdo/__main__.py tests/test_cli.py
git commit -m "feat(cli): bootstrap click-based command group with serve and doctor stubs"
```

---

## Task C2: cdo doctor command

**Files:**
- Create: `src/cdo/cli_doctor.py` — reusable doctor logic
- Modify: `tests/test_cli.py` — add doctor tests

The doctor command should be a function returning an exit code, not a click decorator, so it can be unit-tested.

- [ ] **Step C2.1: Write the test**

Append to `tests/test_cli.py`:
```python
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
```

- [ ] **Step C2.2: Run tests (should fail — module missing)**

```bash
pytest tests/test_cli.py -v
```
Expected: 3 of the new tests fail with ImportError on `cdo.cli_doctor`.

- [ ] **Step C2.3: Implement `src/cdo/cli_doctor.py`**

```python
"""Diagnostic checks for `cdo doctor`."""

from __future__ import annotations

import asyncio

import click

from cdo.config import Config, load_config
from cdo.errors import OllamaUnreachable
from cdo.ollama_client import OllamaClient


def run_doctor() -> int:
    """Run all checks. Returns 0 on success, non-zero if any check failed."""
    cfg = load_config()
    return asyncio.run(_run_async(cfg))


async def _run_async(cfg: Config) -> int:
    failures = 0

    # 1. Ollama reachable + at least one model installed
    client = OllamaClient(cfg.ollama.base_url)
    try:
        models = await client.list_models()
        names = [m["name"] for m in models]
        click.echo(f"✓ Ollama reachable at {cfg.ollama.base_url}")
        if not names:
            click.echo("✗ No Ollama models installed. Run: ollama pull qwen3:32b")
            failures += 1
        else:
            click.echo(f"✓ Found {len(names)} model(s): {', '.join(names)}")
    except OllamaUnreachable as e:
        click.echo(f"✗ {e.message}")
        failures += 1
        return failures  # No point continuing without Ollama

    # 2. All configured aliases resolve to installed models
    if cfg.aliases:
        installed = set(names)
        for alias, target in cfg.aliases.items():
            if target in installed:
                click.echo(f"✓ Alias '{alias}' → '{target}' is installed")
            else:
                click.echo(
                    f"✗ Alias '{alias}' → '{target}' is not installed. "
                    f"Run: ollama pull {target}"
                )
                failures += 1
    else:
        click.echo("ℹ No aliases configured (using passthrough mode)")

    # 3. Default model installed if set
    if cfg.default_model:
        if cfg.default_model in installed:
            click.echo(f"✓ default_model '{cfg.default_model}' is installed")
        else:
            click.echo(
                f"✗ default_model '{cfg.default_model}' is not installed. "
                f"Run: ollama pull {cfg.default_model}"
            )
            failures += 1

    if failures == 0:
        click.echo("\nAll checks passed.")
    else:
        click.echo(f"\n{failures} check(s) failed.")

    return failures
```

- [ ] **Step C2.4: Run tests (should pass)**

```bash
pytest tests/test_cli.py -v
```
Expected: 6 passed (3 from C1 + 3 new).

- [ ] **Step C2.5: Commit**

```bash
git add src/cdo/cli_doctor.py tests/test_cli.py
git commit -m "feat(cli): doctor command checking Ollama health and alias targets"
```

---

## Task C3: Installer — Claude-3p config write/restore

**Files:**
- Create: `src/cdo/installer.py` (Claude-3p portion only — LaunchAgent in C4)
- Create: `tests/test_installer.py`

This task handles writing/removing `~/Library/Application Support/Claude-3p/configLibrary/00000000-0000-4000-8000-000000000114.json` and `_meta.json`. We use a configurable base directory for testability.

- [ ] **Step C3.1: Write the test**

Create `tests/test_installer.py`:
```python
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
    assert meta == {"entries": ["00000000-0000-4000-8000-000000000114"]}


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
```

- [ ] **Step C3.2: Run tests (should fail)**

```bash
pytest tests/test_installer.py -v
```
Expected: ModuleNotFoundError on `cdo.installer`.

- [ ] **Step C3.3: Implement `src/cdo/installer.py`**

```python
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
    paths: Claude3pPaths, *, gateway_url: str, gateway_api_key: str
) -> None:
    """Write the gateway config files Claude.app reads in 3P mode."""
    paths.config_dir.mkdir(parents=True, exist_ok=True)
    cfg = {
        "inferenceProvider": "gateway",
        "inferenceGatewayBaseUrl": gateway_url,
        "inferenceGatewayApiKey": gateway_api_key,
        "disableDeploymentModeChooser": True,
    }
    paths.config_file.write_text(json.dumps(cfg, indent=2))
    meta = {"entries": [_CONFIG_UUID]}
    paths.meta_file.write_text(json.dumps(meta))


def remove_claude3p_config(paths: Claude3pPaths) -> None:
    """Remove the Claude-3p directory entirely. No-op if absent."""
    if paths.base_dir.exists():
        shutil.rmtree(paths.base_dir)
```

- [ ] **Step C3.4: Run tests (should pass)**

```bash
pytest tests/test_installer.py -v
```
Expected: 5 passed.

- [ ] **Step C3.5: Commit**

```bash
git add src/cdo/installer.py tests/test_installer.py
git commit -m "feat(installer): write/remove Claude-3p gateway config"
```

---

## Task C4: Installer — LaunchAgent + Claude.app lifecycle

**Files:**
- Modify: `src/cdo/installer.py` — add LaunchAgent + Claude.app helpers
- Modify: `tests/test_installer.py` — add tests with subprocess mocked

- [ ] **Step C4.1: Append tests**

Append to `tests/test_installer.py`:
```python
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
```

- [ ] **Step C4.2: Run tests (should fail)**

Expected: ImportError on `LaunchAgentPaths`, etc.

- [ ] **Step C4.3: Implement LaunchAgent + Claude.app helpers in `src/cdo/installer.py`**

Append to the existing file:

```python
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


def open_claude_app() -> None:
    """Open Claude.app via macOS `open -a`."""
    subprocess.run(["open", "-a", "Claude"], check=False)


def run_ollama_launch_config() -> None:
    """Invoke `ollama launch claude-desktop --config` to point Claude.app at
    the alternate user-data dir. This is the only piece of the install flow
    we don't own ourselves; future versions may replace it.
    """
    subprocess.run(
        ["ollama", "launch", "claude-desktop", "--config"],
        check=False,
    )
```

- [ ] **Step C4.4: Run tests**

```bash
pytest tests/test_installer.py -v
```
Expected: 11 passed (5 + 6 new).

- [ ] **Step C4.5: Commit**

```bash
git add src/cdo/installer.py tests/test_installer.py
git commit -m "feat(installer): LaunchAgent + Claude.app lifecycle helpers"
```

---

## Task C5: cdo install / restore / launch CLI commands

**Files:**
- Modify: `src/cdo/cli.py` — wire installer into commands
- Modify: `tests/test_cli.py` — add CLI integration tests

- [ ] **Step C5.1: Add tests**

Append to `tests/test_cli.py`:
```python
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
```

- [ ] **Step C5.2: Update `src/cdo/cli.py`**

Replace the file with:

```python
"""cdo command-line entry point."""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

import click

from cdo import __version__, installer


@click.group(help="Run Claude Desktop on local Ollama models.")
@click.version_option(__version__, "--version", "-V", prog_name="cdo")
def main() -> None:
    """Top-level cdo command."""


@main.command(help="Run the proxy server in the foreground.")
@click.option("--host", default=None, help="Bind host (overrides config).")
@click.option("--port", type=int, default=None, help="Bind port (overrides config).")
def serve(host: str | None, port: int | None) -> None:
    from cdo.config import load_config
    import uvicorn

    cfg = load_config()
    uvicorn.run(
        "cdo.server:app",
        host=host or cfg.server.host,
        port=port or cfg.server.port,
        log_level=cfg.server.log_level,
        reload=False,
    )


@main.command(help="Diagnose proxy + Ollama configuration.")
def doctor() -> None:
    from cdo.cli_doctor import run_doctor
    raise SystemExit(run_doctor())


@main.command(help="Install Claude-3p gateway config + LaunchAgent.")
@click.option("--launch/--no-launch", default=True,
              help="Open Claude.app in 3P mode after install.")
@click.option("--autostart/--no-autostart", default=True,
              help="Install LaunchAgent so cdo serve runs at login.")
@click.option("--base-dir", default=None,
              type=click.Path(file_okay=False, path_type=Path),
              help="Override Claude-3p base directory (test only).")
@click.option("--launch-agent-dir", default=None,
              type=click.Path(file_okay=False, path_type=Path),
              help="Override LaunchAgent base directory (test only).")
@click.option("--cdo-exec", default=None,
              help="Path to cdo binary for LaunchAgent (defaults to which cdo).")
def install(launch: bool, autostart: bool,
            base_dir: Path | None, launch_agent_dir: Path | None,
            cdo_exec: str | None) -> None:
    from cdo.config import load_config

    cfg = load_config()
    paths = installer.Claude3pPaths(
        base_dir=base_dir or installer._default_base_dir())
    la_paths = installer.LaunchAgentPaths(
        base_dir=launch_agent_dir or installer._default_launch_agent_dir())

    click.echo("Quitting Claude.app if running...")
    installer.quit_claude_app()

    click.echo(f"Writing Claude-3p config to {paths.config_file}")
    installer.write_claude3p_config(
        paths,
        gateway_url=f"http://{cfg.server.host}:{cfg.server.port}",
        gateway_api_key="cdo",
    )

    if autostart:
        exec_path = cdo_exec or shutil.which("cdo") or sys.argv[0]
        click.echo(f"Installing LaunchAgent at {la_paths.plist_file}")
        installer.write_launch_agent(la_paths, cdo_exec_path=exec_path)
        installer.load_launch_agent(la_paths)
        click.echo("✓ LaunchAgent loaded — cdo serve will start at login.")
    else:
        click.echo("Skipping LaunchAgent install (--no-autostart)")

    if launch:
        click.echo("Pointing Claude.app at Claude-3p profile...")
        installer.run_ollama_launch_config()
        installer.open_claude_app()
        click.echo("✓ Claude.app opened in 3P mode")
    else:
        click.echo("Skipping launch (--no-launch). Run `cdo launch` to start.")


@main.command(help="Remove Claude-3p config + LaunchAgent.")
@click.option("--base-dir", default=None,
              type=click.Path(file_okay=False, path_type=Path),
              help="Override Claude-3p base directory (test only).")
@click.option("--launch-agent-dir", default=None,
              type=click.Path(file_okay=False, path_type=Path),
              help="Override LaunchAgent base directory (test only).")
def restore(base_dir: Path | None, launch_agent_dir: Path | None) -> None:
    paths = installer.Claude3pPaths(
        base_dir=base_dir or installer._default_base_dir())
    la_paths = installer.LaunchAgentPaths(
        base_dir=launch_agent_dir or installer._default_launch_agent_dir())

    click.echo("Quitting Claude.app if running...")
    installer.quit_claude_app()

    click.echo("Unloading LaunchAgent...")
    installer.unload_launch_agent(la_paths)
    installer.remove_launch_agent(la_paths)

    click.echo(f"Removing {paths.base_dir}")
    installer.remove_claude3p_config(paths)

    click.echo("Reopening Claude.app in default mode...")
    installer.open_claude_app()
    click.echo("✓ Restored.")


@main.command(help="Reopen Claude.app in 3P mode (config must already exist).")
def launch() -> None:
    installer.quit_claude_app()
    installer.run_ollama_launch_config()
    installer.open_claude_app()
    click.echo("✓ Claude.app opened in 3P mode")
```

- [ ] **Step C5.3: Run tests**

```bash
pytest tests/test_cli.py tests/test_installer.py -v
```
Expected: 17 passed (6 from earlier + 3 new install/restore + 8 from installer task).

Full suite: `pytest -q` should show ~106 passed.

- [ ] **Step C5.4: Commit**

```bash
git add src/cdo/cli.py tests/test_cli.py
git commit -m "feat(cli): install, restore, and launch commands wired to installer"
```

---

## Task C6: cdo models, logs, config commands + README + tag

**Files:**
- Modify: `src/cdo/cli.py` — add `models`, `logs`, `config` subcommands
- Modify: `tests/test_cli.py` — add tests
- Modify: `README.md` — final cleanup
- Modify: `docs/SMOKE_TEST.md` — replace manual setup section

- [ ] **Step C6.1: Add models / logs / config tests**

Append to `tests/test_cli.py`:
```python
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
```

- [ ] **Step C6.2: Add the commands to `src/cdo/cli.py`**

Append before the file's end:

```python
@main.command(help="List configured aliases (alias → ollama tag).")
def models() -> None:
    from cdo.config import load_config

    cfg = load_config()
    if not cfg.aliases:
        click.echo("No aliases configured.")
        return
    for alias, target in cfg.aliases.items():
        click.echo(f"  {alias} → {target}")
    if cfg.default_model:
        click.echo(f"\ndefault_model: {cfg.default_model}")


@main.group(help="Inspect or edit the cdo config.")
def config() -> None:
    pass


@config.command("show", help="Print the effective merged config.")
def config_show() -> None:
    from cdo.config import load_config

    cfg = load_config()
    click.echo(cfg.model_dump_json(indent=2))


@main.command(help="Tail the cdo proxy log.")
@click.option("--path", "show_path", is_flag=True,
              help="Print the log path and exit.")
@click.option("-f", "--follow", "follow", is_flag=True,
              help="Follow log output (like tail -f).")
def logs(show_path: bool, follow: bool) -> None:
    log_path = Path.home() / "Library" / "Logs" / "cdo" / "cdo.log"
    if show_path or not log_path.exists():
        click.echo(str(log_path))
        if not log_path.exists() and not show_path:
            click.echo("(log file does not exist yet)")
        return
    import subprocess
    cmd = ["tail"]
    if follow:
        cmd.append("-f")
    cmd.append(str(log_path))
    subprocess.run(cmd)
```

- [ ] **Step C6.3: Update README**

Replace the "Run" + "Test from Claude Desktop" sections in `README.md` with:

```markdown
## Run

```bash
cdo install --launch
```

That's it. `install` writes the Claude-3p gateway config, installs a
LaunchAgent so the proxy starts at login, points Claude.app at the
alternate profile, and opens Claude.app in 3P mode.

To verify:

```bash
cdo doctor
```

To revert:

```bash
cdo restore
```

## Manual setup (only if you don't want the installer)

```bash
cdo serve &  # foreground
# Then patch ~/Library/Application Support/Claude-3p/configLibrary/...
# manually as documented in docs/MANUAL_SETUP.md
```
```

Also bump the status banner from "Plan A alpha" to "v0.1 alpha":

```markdown
> **Status: v0.1 alpha.** All planned features ship: streaming chat,
> thinking blocks, tool calling, vision, PDF, and a one-command installer.
```

- [ ] **Step C6.4: Update SMOKE_TEST.md**

Add cases 10 and 11:
```markdown
### 10. Install / restore round trip
- Run `cdo install --no-launch` (writes config, installs LaunchAgent, doesn't open Claude).
- `cdo doctor` should now show all green.
- Run `cdo restore`.
- Verify `~/Library/Application Support/Claude-3p/` is gone and `~/Library/LaunchAgents/com.cdo.proxy.plist` is gone.

### 11. Doctor catches misconfigurations
- Set an alias to a non-existent model: `cdo models set claude-opus-4-7 missing:tag`.
- Run `cdo doctor`.
- **Pass:** Doctor reports the alias as broken with the exact `ollama pull` command.
```

- [ ] **Step C6.5: Run final suite**

```bash
pytest -q
```
Note final count.

- [ ] **Step C6.6: Commit + tag**

```bash
git add src/cdo/cli.py tests/test_cli.py README.md docs/SMOKE_TEST.md
git commit -m "feat(cli): models/logs/config commands; finalize README for v0.1"
git tag -a plan-c-complete -m "Plan C complete: macOS installer + full CLI"
git tag -a v0.1.0a0 -m "First alpha release of cdo (claude-desktop-ollama)"
```

---

## Plan C complete

After this point:
- `cdo install --launch` is the one-command setup
- `cdo doctor` validates every part of the stack
- LaunchAgent autostart works; `cdo restore` cleanly reverses it
- Full CLI surface: serve, doctor, install, restore, launch, models, config, logs, version
- v0.1.0a0 tagged for release

The project is shippable as `pipx install claude-desktop-ollama` or `uv tool install claude-desktop-ollama`.
