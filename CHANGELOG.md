# Changelog

All notable changes to `cdo` are documented here. Format loosely follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses [SemVer](https://semver.org/) (currently in `0.x` alpha territory, so minor-version bumps may break compatibility).

## v0.4.0a0 — 2026-05-07

This release follows from the first end-to-end Cowork tests of v0.3.0a0 — every change here was driven by an observed real-world failure, not a hypothetical. Five fixes + two genuinely new features.

### Added

- **`cdo chrome` command** — launches a side Chrome bound to `--remote-debugging-port=9222` by exec'ing the Chrome binary directly via `subprocess.Popen`. Bypasses macOS LaunchServices, which silently discards the `--args --remote-debugging-port=...` flags when an existing Chrome instance is running with the same Bundle ID. Spawns a side instance with `--user-data-dir=~/.chrome-cdp` so it doesn't conflict with the user's main Chrome profile. Polls the DevTools endpoint until it responds, then reports the browser version. Replaces the unreliable `open -na "Google Chrome" --args ...` recipe.
- **Tier-B system-prompt injection** — when the request has any local MCP tool (`chrome_*`, `web_search`, `fetch_page`, `mac_*`), the cdo proxy appends a system message to the Ollama request explicitly redirecting the model away from Cowork's built-in `tabs_context_mcp` / "Claude in Chrome" tools (which require a Cloud-only Anthropic extension that isn't installed in 3P deployments). Without this, local models trained on Anthropic-style prompts would reach for `tabs_context_mcp` first, hit "extension isn't connected" twice, then fall back to local tools — wasting 1-2 turns per session. With this, the model picks `chrome_navigate` directly. Cost: ~150 tokens per tools-bearing request. Skipped when no local MCP tools are in the request (preserves behavior for non-Cowork clients).

### Fixed

- **`cdo doctor` was crashing the MCP servers it was probing** — the SSE health check used `httpx.get(/sse)` which tries to read the streaming body and times out after 2s, abruptly closing the connection mid-handshake. FastMCP's SSE handler had already sent `http.response.start`; on the abrupt close, Starlette tried to send an error response → ASGI assertion `Expected 'http.response.body', got 'http.response.start'` → server crashed. After enough crashes, launchd throttled the server. **Fix:** use `httpx.stream("GET", ..., timeout=2.0)` with a context-manager close so we read only response headers and exit cleanly. Verifies `200 OK` + `content-type: text/event-stream` without consuming the body.
- **`chrome_navigate` returned 39 chars of empty `<html><body></body></html>`** — two bugs:
  1. Our `get_dom` used `DOM.getDocument` to mint a `nodeId`, then `DOM.getOuterHTML(nodeId)` to read it. CDP nodeIds are scoped to the WebSocket session that minted them, but our `send_command` opens a fresh socket per call. So the nodeId from session A was invalid in session B → `Could not find node with given id` (-32000). **Fix:** use `Runtime.evaluate("document.documentElement.outerHTML")` — single round-trip, no per-session state.
  2. After (1) fixed, calls returned 39 chars of empty shell because `_wait_for_load` polled `document.readyState === "complete"` which fires on the initial `about:blank` BEFORE Chrome's `/json/new` triggers navigation. **Fix:** composite check — `location.href !== "about:blank" && readyState === "complete" && body.innerText.length > 100`. The third clause also covers SPAs (React/Vue/Next.js apps that hit readyState=complete with an empty React root before client-side hydration paints content). Verified end-to-end: ESPN's `/soccer/scoreboard` now returns 1.08 MB of correctly-rendered DOM in 0.8s vs 39 chars in 0.0s before.
- **Sharper tool docstrings.** `chrome_navigate`, `chrome_screenshot`, and `mac_open_url` now lead with explicit "USE THIS FOR / DO NOT USE FOR" framing so the local model picks the right tool for "look up X on Y site" tasks. Without this, the model was reaching for `mac_open_url` (which only launches a URL, can't read the page) for content-extraction tasks.

### Changed

- **chrome tabs stay open and reuse on same-URL.** Previously each `chrome_navigate(url)` was open → use → close, which surprised users who'd asked to "open <site> in chrome" expecting a tab to look at. Now: tabs stay open after the call, AND a second `chrome_evaluate(url, ...)` against the SAME URL reuses the existing tab instead of opening a duplicate. Only `chrome_open_tab` (the explicit "give me a fresh tab" tool) always creates a new tab. Cleanup is via `chrome_close_tab(tab_id)` from the listing returned by `chrome_list_tabs`.
- **`chrome_get_dom` removed.** It was a literal alias of `chrome_navigate` that confused models — two tool names with identical behavior caused the model to oscillate between them in tool-use traces. Now 6 chrome tools (was 7).

### Internal

- 298 tests passing (up from 286). New tests cover SSE-stream probing in doctor, SPA-hydration `_wait_for_load`, tab reuse, Tier-B injection trigger conditions, `cdo chrome` happy/error paths.

## v0.3.0a0 — 2026-05-07

### Added

- **`cdo-chrome-mcp`** — new MCP server bridging the user's real Chrome via Chrome DevTools Protocol (`localhost:9222`). Runs as SSE on port `9379`. Six tools registered with Claude Desktop: `chrome_navigate`, `chrome_screenshot`, `chrome_evaluate`, `chrome_list_tabs`, `chrome_open_tab`, `chrome_close_tab`. Requires Chrome started with `--remote-debugging-port=9222`. Internally uses pure `httpx` + `websockets` — no `pychrome` or other CDP wrapper deps.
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
