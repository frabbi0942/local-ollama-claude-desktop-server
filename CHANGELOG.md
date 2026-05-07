# Changelog

All notable changes to `cdo` are documented here. Format loosely follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses [SemVer](https://semver.org/) (currently in `0.x` alpha territory, so minor-version bumps may break compatibility).

## v0.3.0a0 — 2026-05-07

### Added

- **`cdo-chrome-mcp`** — new MCP server bridging the user's real Chrome via Chrome DevTools Protocol (`localhost:9222`). Runs as SSE on port `9379`. Seven tools registered with Claude Desktop: `chrome_navigate`, `chrome_get_dom`, `chrome_screenshot`, `chrome_evaluate`, `chrome_list_tabs`, `chrome_open_tab`, `chrome_close_tab`. Requires Chrome started with `--remote-debugging-port=9222`. Internally uses pure `httpx` + `websockets` — no `pychrome` or other CDP wrapper deps.
- **`cdo-mac-mcp`** — new MCP server for macOS automation via `osascript` / `pbcopy` / `pbpaste` / `open` / `say` / `pmset` / `system_profiler`. Runs as SSE on port `9380`. **Safe-mode by default**: ten read-only or fixed-effect tools (`mac_clipboard_read/write`, `mac_notification`, `mac_open_app`, `mac_open_url`, `mac_list_running_apps`, `mac_get_frontmost_app`, `mac_say`, `mac_battery_status`, `mac_screen_info`). Arbitrary-AppleScript tools and keystroke injection are deliberately not exposed in safe mode (gated by `CDO_MAC_MCP_DANGER_MODE=1` for future opt-in).
- **AppleScript escaping** in `mac_mcp` — all user-controlled strings pass through a `_applescript_escape` helper that strips newlines and escapes backslashes + quotes before interpolating into AppleScript literals.
- **`mac_open_url` host validation** — only `http(s)` URLs against non-loopback / non-link-local hosts are accepted. Blocks `localhost`, `127.0.0.0/8`, `::1`, `0.0.0.0`, and `169.254.0.0/16` (cloud IMDS range) to prevent prompt-injected models from opening browser tabs at internal services.
- **`tab_id` validation** in `cdo-chrome-mcp` — `chrome_close_tab(tab_id)` validates against `^[A-Za-z0-9_-]+$` before path interpolation, blocking path-traversal attempts like `../json/new?...`.
- **`CdpError`** — domain exception for Chrome DevTools failures, mirroring `CamofoxError` in `cdo-web-mcp`. Wraps `httpx.HTTPStatusError`, `json.JSONDecodeError`, and websocket timeouts so callers see a structured error instead of raw HTTP/JSON tracebacks.
- **`CDO_CHROME_MCP_WS_TIMEOUT`** (default `30s`) — bounds CDP command response time. Without this, a hung Chrome renderer would block MCP tools indefinitely.
- **`installer.ChromeMcpLaunchAgentPaths`** + **`MacMcpLaunchAgentPaths`** — same `write/remove/load/unload` quartet as `WebMcpLaunchAgentPaths`. Plist labels: `com.cdo.chrome-mcp` and `com.cdo.mac-mcp`. Both run via launchd as long-lived SSE servers.
- **`cdo install`** now writes 3 entries to `managedMcpServers` (cdo-web, cdo-chrome, cdo-mac) and installs 4 LaunchAgents (proxy + 3 MCP servers).
- **`cdo restore`** symmetrically unloads + removes all 4 LaunchAgents.
- **`cdo doctor`** health-checks ports 9378 / 9379 / 9380 (MCP SSE endpoints) and 9222 (Chrome CDP). MCP/CDP failures are informational — they don't block doctor exit code.

### Changed

- `pyproject.toml` adds `websockets>=12.0` runtime dep (used by the CDP client) and two new console scripts: `cdo-chrome-mcp`, `cdo-mac-mcp` (joining the existing `cdo`, `cdo-web-mcp`).
- README architecture diagram now shows 5 local services (Claude Desktop, cdo proxy, cdo-web-mcp, cdo-chrome-mcp, cdo-mac-mcp) instead of 3.

### Architecture note

Adding two new MCP servers cost ~one installer-helper file and one plist template each. The `managedMcpServers` array discovered in v0.2.0 absorbed the registration cost cleanly — the plumbing pattern from `cdo-web-mcp` is now stamped out exactly twice, with only labels / ports / env-var names differing. Any future MCP server (e.g. `cdo-files-mcp`, `cdo-ical-mcp`) follows the same pattern.

## v0.2.1a0 — 2026-05-07

### Fixed

- **`_meta.json` schema** — the field is `appliedId` (a UUID string), not `entries` (an array). Discovered by reading Claude Desktop's `TWr()` function in `app.asar`. Our previous `entries` format was silently ignored, causing 3P mode to fail to activate and Claude to fall back to the user's MAX/Anthropic plan. ([`c89970d`](#))

## v0.2.0a0 — 2026-05-07

### Added

- **`cdo-web-mcp` runs as SSE/HTTP server** on port `9378` via a second LaunchAgent. Local stdio MCP servers can't be registered via Claude Desktop's enterprise config; only remote URL-based MCP works.
- **Enterprise config schema corrected to `managedMcpServers`** — an array of `{name, url, transport: "http"|"sse", oauth?, headers?}`. Discovered by reverse-engineering `app.asar` (the schema is `gRt = Array(cRt.nullable().catch(null))` — see [docs/INTERNALS.md](docs/INTERNALS.md)).
- **`open_claude_app(user_data_dir=...)` passes `--user-data-dir` flag** so Claude.app loads the 3P profile, not the default profile.
- **`is_claude3p_bootstrapped(paths)`** — detects whether `Claude-3p/` has the Electron marker files (`Local State`, `Cookies`, `Preferences`). Skips the `ollama launch claude-desktop` bootstrap on subsequent installs (only the first run needs `OLLAMA_API_KEY`).
- **`wait_for_3p_bootstrap(paths, timeout=30)`** — polls for marker files after `ollama launch` so we don't quit Claude before it finishes writing the profile (race that left half-baked profiles crashing on launch).

### Changed

- `cdo install --launch` flow: bootstrap (only if needed) → wait → write config → install both LaunchAgents → quit + reopen with `--user-data-dir`.
- `cdo launch` no longer requires Ollama auth — fast quit-and-reopen using cached 3P profile state.
- `cdo doctor` now reports Claude-3p bootstrap state.

## v0.1.3a0 — 2026-05-06

### Added

- **`cdo-web-mcp` package** with `web_search`, `fetch_page`, `screenshot` tools backed by [camofox-browser](https://github.com/jo-inc/camofox-browser).
- `installer.write_mcp_config / remove_mcp_config_entry` (later superseded by `managedMcpServers` in v0.2.0).
- `cdo install --launch` registers `cdo-web-mcp` automatically.
- New deps: `mcp>=1.0`.

### Internal

- Plan D spec + implementation plan for the MCP bridge.

## v0.1.2a0 — 2026-05-06

### Fixed

- **Server-side tools no longer 400** — `web_search_20250305`, `bash_20250124`, `text_editor_20250429` validate but get filtered before forwarding to Ollama. ([`db4b8af`](#))
- **`cdo install --launch` install order corrected** — write our gateway config AFTER `ollama launch claude-desktop` overwrites it, not before. ([`41850eb`](#))
- **`ollama launch claude-desktop` (no `--config` flag)** is what actually relaunches Claude into 3P mode; the `--config` flag only writes a config without relaunching. ([`19d1695`](#))
- **`open_claude_app` passes `--user-data-dir`** on launch so Claude opens in 3P mode instead of the default profile. ([`43152b6`](#))
- **`cdo launch` skips ollama bootstrap** when profile is already initialized (cached state in `Claude-3p/`). ([`6a59378`](#))

### Added

- `cdo doctor` reports 3P bootstrap state.

## v0.1.1a0 — 2026-05-06

### Added

- **User-extensible model family lists** — `families.vision` and `families.tools` in `config.yaml` extend cdo's built-in heuristics for capability detection on models the heuristic doesn't recognize. Additive merge (Postel's-law style) — typos can't break detection of built-in families.

## v0.1.0a0 — 2026-05-06

### Initial release

- **Core proxy**: Anthropic Messages API → Ollama `/api/chat` translation. Streaming + non-streaming. Thinking-block extraction (`<think>`, gpt-oss Harmony, DeepSeek-R1). Native tool calling round-trip. Anthropic-format error responses.
- **Vision + PDF**: image content blocks pass through to vision-capable models; PDFs render to per-page images via [pypdfium2](https://github.com/pypdfium2-team/pypdfium2) with text extraction.
- **macOS installer**: `cdo install --launch / restore / launch / serve / doctor`. LaunchAgent autostart. CLI built with [click](https://click.palletsprojects.com).

### Specs

- [docs/superpowers/specs/2026-05-06-claude-desktop-ollama-bridge-design.md](docs/superpowers/specs/2026-05-06-claude-desktop-ollama-bridge-design.md) — original architecture spec
