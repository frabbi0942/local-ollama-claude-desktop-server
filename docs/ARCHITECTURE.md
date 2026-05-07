# Architecture

How the pieces fit together.

## Component overview

```
┌────────────────────────────────────────────────────────────────────────────┐
│                          Claude Desktop (3P mode)                           │
│                       --user-data-dir=Claude-3p/                            │
│                                                                             │
│   Reads:  Claude-3p/configLibrary/_meta.json     { appliedId: ... }        │
│           Claude-3p/configLibrary/<UUID>.json    enterprise config          │
│             ├── inferenceProvider: "gateway"                                │
│             ├── inferenceGatewayBaseUrl: http://127.0.0.1:4000              │
│             └── managedMcpServers: [cdo-web, cdo-chrome, cdo-mac]           │
└──────┬──────────────┬──────────────────┬──────────────────┬─────────────────┘
       │              │                  │                  │
       │ Anthropic    │ MCP/SSE          │ MCP/SSE          │ MCP/SSE
       │ Messages API │ (web tools)      │ (Chrome control) │ (macOS automation)
       ▼              ▼                  ▼                  ▼
   ┌──────────┐  ┌──────────────┐  ┌─────────────────┐  ┌─────────────────┐
   │ cdo      │  │ cdo-web-mcp  │  │ cdo-chrome-mcp  │  │ cdo-mac-mcp     │
   │ proxy    │  │ :9378/sse    │  │ :9379/sse       │  │ :9380/sse       │
   │ :4000    │  │              │  │                 │  │ (safe mode)     │
   │          │  │ • web_search │  │ • chrome_navi…  │  │ • mac_clipboard │
   │ • alias  │  │ • fetch_page │  │ • chrome_dom    │  │ • mac_notif…    │
   │ • trans- │  │ • screenshot │  │ • chrome_eval   │  │ • mac_open_app  │
   │   late   │  │              │  │ • chrome_screen…│  │ • mac_open_url  │
   │ • SSE    │  │              │  │ • chrome_list…  │  │ • mac_say       │
   │   framing│  │              │  │ • chrome_open…  │  │ • mac_battery   │
   └────┬─────┘  └──────┬───────┘  │ • chrome_close… │  │ • mac_screen    │
        │               │           └────────┬────────┘  │ • mac_list_apps │
        │ /api/chat     │ HTTP                │ CDP       │ • mac_frontmost│
        ▼               ▼                     ▼           └────────┬────────┘
  ┌──────────┐    ┌──────────────┐   ┌──────────────────┐          │
  │ Ollama   │    │ camofox      │   │ Chrome           │          ▼
  │ :11434   │    │ :9377        │   │ :9222 (DevTools) │   subprocess:
  │          │    │              │   │                  │   osascript
  │ qwen3:…  │    │ Camoufox     │   │ user's real      │   pbcopy/pbpaste
  │ gemma3:… │    │ Firefox      │   │ browser session  │   open / say
  │ llama:…  │    │ → internet   │   │ → internet       │   pmset
  └──────────┘    └──────────────┘   └──────────────────┘   system_profiler
```

Five local services (cdo proxy + 3 MCP servers + camofox), four LaunchAgents (proxy + web-mcp + chrome-mcp + mac-mcp), one external Firefox process spawned by camofox, plus the user-managed Chrome with `--remote-debugging-port=9222`.

## Process model

After `cdo install --launch`, five launchd-managed and external processes run:

| Process              | Owner    | Listens on   | Purpose                              |
|----------------------|----------|--------------|--------------------------------------|
| `cdo serve`          | LaunchAgent `com.cdo.proxy`        | 127.0.0.1:4000 | FastAPI + httpx Anthropic↔Ollama proxy |
| `cdo-web-mcp`        | LaunchAgent `com.cdo.web-mcp`      | 127.0.0.1:9378 | FastMCP SSE server, web tools (camofox) |
| `cdo-chrome-mcp`     | LaunchAgent `com.cdo.chrome-mcp`   | 127.0.0.1:9379 | FastMCP SSE server, Chrome tools (CDP)  |
| `cdo-mac-mcp`        | LaunchAgent `com.cdo.mac-mcp`      | 127.0.0.1:9380 | FastMCP SSE server, macOS tools (osascript) |
| Ollama               | (external — `ollama serve` or menu-bar app) | 127.0.0.1:11434 | Local model runtime               |
| camofox-browser      | (external — `npm start` from camofox repo)  | 127.0.0.1:9377 | Anti-detect Firefox                  |
| Chrome               | (user-launched — `--remote-debugging-port=9222`) | 127.0.0.1:9222 | DevTools Protocol endpoint            |

Plus Claude.app itself, launched via `open -a Claude --args --user-data-dir=...Claude-3p`.

LaunchAgent plists are installed at:
- `~/Library/LaunchAgents/com.cdo.proxy.plist`
- `~/Library/LaunchAgents/com.cdo.web-mcp.plist`
- `~/Library/LaunchAgents/com.cdo.chrome-mcp.plist`
- `~/Library/LaunchAgents/com.cdo.mac-mcp.plist`

All have `RunAtLoad: true` and `KeepAlive: true` — the proxy and MCP servers start at login and respawn on crash.

## Request flow — text chat (Cowork)

```
1. User types in Cowork → Claude Desktop sends POST /v1/messages?beta=true
   with body { model: "claude-opus-4-7", messages: [...], stream: true,
               tools?: [...], system?: ... }

2. cdo proxy:
   a. AnthMessagesRequest.model_validate(body)
   b. resolve_alias("claude-opus-4-7") → "qwen3:32b" (per config)
   c. to_ollama_request(req, ollama_model="qwen3:32b")
      - Walks Anthropic content blocks → flattens to Ollama messages
      - tool_use blocks → tool_calls; tool_result blocks → tool-role messages
      - thinking blocks dropped from history (model gets fresh context)
      - server-side tools (web_search_20250305 etc.) dropped silently
      - images / PDFs through media.prepare_image / prepare_pdf
   d. ollama_client.stream_chat(payload) → opens streaming POST /api/chat
   e. For each Ollama JSON-line chunk:
      - Run text content through Sanitizer (handles <think>, </think>,
        chat-template tokens, gpt-oss Harmony channels)
      - Sanitizer events → SSE event dicts
      - tool_calls → Anthropic tool_use blocks (with toolu_ prefix)
   f. SSE stream → client

3. Claude Desktop renders the response, possibly issuing tool_use_results.
```

## Request flow — web search (Cowork tool call)

```
1. Local model (in Ollama, via cdo proxy) emits a tool_call to "web_search"
   with arguments {query: "weather in Elmont"}.

2. Claude Desktop sees the tool_use block (with toolu_ prefix), looks up
   "web_search" in its registered MCP servers (managedMcpServers, loaded
   from configLibrary/<UUID>.json).

3. Claude Desktop POSTs to cdo-web-mcp's MCP session:
   POST http://127.0.0.1:9378/messages/?session_id=...
        { "jsonrpc": "2.0", "method": "tools/call",
          "params": { "name": "web_search", "arguments": {...} } }

4. cdo-web-mcp.tools.web_search(query):
   a. CamofoxClient.open_tab("https://html.duckduckgo.com/html/?q=...")
        → POST http://127.0.0.1:9377/tabs/open
        → returns tab_id
   b. CamofoxClient.snapshot(tab_id)
        → GET http://127.0.0.1:9377/tabs/{tab_id}/snapshot
        → returns accessibility-tree text
   c. CamofoxClient.close_tab(tab_id)  [in finally:]
   d. Returns "Search results for: <query>\n\n<snapshot text>"

5. Claude Desktop streams the result back to the model as a tool_result
   in the next /v1/messages turn.

6. Model synthesizes the final answer using the search results.
```

## Module map

```
src/cdo/
├── __init__.py            # version + package marker
├── __main__.py            # python -m cdo entry
├── cli.py                 # click CLI: serve / install / restore / launch / ...
├── cli_doctor.py          # cdo doctor — async checks
├── config.py              # Pydantic Config + load_config(YAML) + resolve_alias
├── errors.py              # CDOError hierarchy + Anthropic-format renderer
├── installer.py           # macOS installer: Claude-3p config, LaunchAgents,
│                          #   ollama launch lifecycle, --user-data-dir
├── media.py               # prepare_image (Pillow) + prepare_pdf (pypdfium2)
├── models_types.py        # Pydantic types: Anthropic + Ollama API surfaces
├── ollama_client.py       # async httpx wrapper for Ollama REST API
├── sanitizer.py           # streaming state machine: drop template tokens,
│                          #   extract thinking, handle Harmony channels
├── server.py              # FastAPI app factory (used by `cdo serve`)
├── routes/
│   ├── health.py          # GET /healthz
│   ├── models.py          # GET /v1/models — alias + raw Ollama tag listing
│   └── messages.py        # POST /v1/messages — orchestrator, streaming + non-stream
├── translate/
│   ├── request.py         # Anthropic.MessagesRequest → Ollama.ChatRequest (pure)
│   └── response.py        # Ollama stream → Anthropic SSE event dicts (pure)
└── web_mcp/
    ├── __init__.py        # cdo-web-mcp entry point
    ├── camofox_client.py  # async httpx wrapper for camofox REST
    ├── config.py          # CamofoxConfig from env (CAMOFOX_URL, etc.)
    ├── server.py          # FastMCP server; runs stdio OR SSE
    └── tools.py           # web_search, fetch_page, screenshot @mcp.tool()s
```

## Why three layered services, not one?

It would be tempting to put browser automation inside the cdo proxy. We didn't, for three reasons:

1. **Protocol purity.** The cdo proxy is an Anthropic↔Ollama translator. Browser tools live in MCP-land where the model controls what gets called. Mixing the two would make `POST /v1/messages` non-deterministic (tool side-effects between request and response).

2. **MCP is the canonical tool surface for Claude Desktop.** Claude has a built-in `mcpServers` config field; using it means Cowork sees our tools without us re-implementing tool-dispatch logic.

3. **Independent lifecycle.** If camofox crashes, web tools fail but chat keeps working. If the proxy crashes, the LaunchAgent respawns it without taking the MCP server down.

## Tier-B prompt injection (added v0.4.0a0)

The cdo proxy is a translator, not a transformer — but it has one important deviation: when a request comes in with any local MCP tool (`chrome_*`, `web_search`, `fetch_page`, `mac_*`) in its tools list, the proxy appends a **deployment-note system message** to the Ollama request before forwarding.

```python
# src/cdo/translate/request.py
_LOCAL_TOOL_GUIDANCE = """
DEPLOYMENT NOTE (cdo proxy injection):

This Claude Desktop is running in 3P mode against a local Ollama model.
The Anthropic Cloud "Claude in Chrome" / `tabs_context_mcp` / browser
extension tools are NOT installed — they will FAIL with "extension
isn't connected" errors. Do not call them.

For browser/page tasks, use the local MCP tools:
  - `chrome_navigate(url)` ...
  ...
""".strip()
```

This message gets prepended AFTER any Cowork-provided system prompt (so it has higher recency-weight in the model's tool-selection attention). Without it, local models trained on Anthropic-style prompts reach for `tabs_context_mcp` first, hit "extension isn't connected" twice, then fall back to local tools — wasting 1-2 turns per session.

This is the only place cdo modifies the message stream. Everything else is straight pass-through.

## Stateless design (with one exception)

Most services are stateless across requests:

- **cdo proxy** — Claude Desktop owns conversation history and resends it each turn. The proxy never persists session data. Tool-call IDs round-trip via a `toolu_` prefix instead of a server-side map.

- **cdo-web-mcp** — Each tool call is open-tab → action → close-tab. No shared state between calls (other than the cached `userId` for camofox session isolation, which is just a constant string).

- **cdo-mac-mcp** — Each subprocess invocation (osascript / pbcopy / open / say) is independent. No shared state.

The exception: **cdo-chrome-mcp tabs persist** across calls. `chrome_navigate(url)` opens a tab and leaves it open in the user's Chrome (`--user-data-dir=~/.chrome-cdp`). Subsequent calls to `chrome_evaluate(url, ...)` or `chrome_screenshot(url)` for the SAME URL reuse the existing tab via a `list_tabs` → URL match. This was a deliberate UX choice in v0.4.0a0 — users who say "open X in chrome" expect to see the tab stay open, not flash and disappear, and a typical multi-step interaction (navigate → extract via JS → screenshot) shouldn't open three tabs.

The reuse is best-effort and idempotent: if `list_tabs` fails or no URL matches, we fall back to `new_tab` and the tool still works. `chrome_open_tab` deliberately bypasses the reuse logic — it's the "I want a fresh tab regardless" tool.

This means crash-restart of cdo-chrome-mcp is safe: tabs live in Chrome itself, not in our process. Kill chrome-mcp, the LaunchAgent respawns, list_tabs sees the existing tabs, reuse continues to work.

## Key files Claude Desktop reads

```
~/Library/Application Support/Claude-3p/
├── configLibrary/
│   ├── _meta.json                        ◄── { "appliedId": "<UUID>" }
│   └── 00000000-0000-4000-8000-000000000114.json    ◄── gateway + managedMcpServers
├── claude_desktop_config.json            ◄── { "deploymentMode": "3p", ... }
├── Local State                           ◄── Electron state (proves bootstrapped)
├── Cookies                               ◄── ditto
└── Preferences                           ◄── ditto
```

The two `_meta.json` and `<UUID>.json` files are the contract between cdo and Claude Desktop. See [INTERNALS.md](INTERNALS.md) for the schema in full detail.
