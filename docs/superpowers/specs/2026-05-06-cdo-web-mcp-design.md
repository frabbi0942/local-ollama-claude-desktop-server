# Plan D: cdo-web-mcp — Camofox MCP Bridge — Design

**Date:** 2026-05-06
**Status:** Spec ready for implementation
**Codename:** `cdo-web-mcp`

---

## 1. Summary

Local Ollama models served through `cdo` have no native web access. Anthropic's server-side `web_search_20250305` tool can't be implemented in Ollama (it's executed by Anthropic's servers in cloud mode). After v0.1.2 we silently drop those tool definitions so chat doesn't 400, but the model genuinely can't search.

`cdo-web-mcp` is a small MCP server that wraps the [camofox-browser](https://github.com/jo-inc/camofox-browser) HTTP API as MCP tools. Claude Desktop loads it via its MCP config; tools appear to the local model as standard `function`-shaped tools; the model calls them; Claude Desktop dispatches via MCP; camofox does the actual browsing through a fingerprint-spoofed Firefox.

End-to-end result: "what's the weather in Elmont?" actually searches the web.

## 2. Architecture

```
Claude Desktop (3P mode, --user-data-dir=Claude-3p)
    │
    ├──MCP stdio──> cdo-web-mcp  (this project)
    │                    │
    │                    └──HTTP──> camofox-browser  http://localhost:9377
    │                                    │
    │                                    └──Firefox──> real internet
    │
    └──Anthropic API──> cdo proxy (port 4000)
                            │
                            └──Ollama API──> qwen3.6 / llama3.1 / etc.

Tool flow:
  1. Claude Desktop loads cdo-web-mcp via MCP config; reads tool defs.
  2. Claude Desktop sends those tool defs to cdo proxy as `function` tools.
  3. Local model in Ollama sees `web_search` / `fetch_page` tools.
  4. Model emits tool_call; cdo proxy returns it to Claude Desktop as
     standard Anthropic tool_use content block.
  5. Claude Desktop dispatches the tool call via MCP to cdo-web-mcp.
  6. cdo-web-mcp calls camofox HTTP API (open tab, navigate, snapshot).
  7. Result flows back via MCP → tool_result → Ollama → final text.
```

**Key architectural choice:** cdo-web-mcp is a separate executable, not part of the cdo proxy. This keeps the gateway protocol-pure (Anthropic ↔ Ollama only) and lets us reuse the MCP plumbing for any future tool surface (filesystem, calendar, etc.).

## 3. Goals & non-goals

### v1 goals

- Provide three core MCP tools backed by camofox:
  - `web_search(query, max_results)` — DuckDuckGo or Bing scrape via camofox
  - `fetch_page(url, mode)` — navigate, return accessibility snapshot or extracted text
  - `screenshot(url)` — for vision models
- Auto-detect camofox at `localhost:9377/health`; fail fast with a clear message if unreachable
- Optional: auto-start camofox if `CAMOFOX_REPO` env var points at the repo (`npm start` in background)
- Configurable via env vars or YAML — no hard-coded URL
- `cdo install --launch` registers cdo-web-mcp in Claude-3p's MCP config

### Non-goals

- Implementing the web search SERP parser ourselves (camofox has search macros)
- Cookie management, login flows (defer until needed)
- Multi-tab orchestration (one tab per call is fine for v1)
- Screenshot captioning (vision model handles it)
- Authentication (camofox runs locally, no shared instance)

## 4. Module layout

```
src/cdo/web_mcp/
  __init__.py               # `main()` entry point
  server.py                 # MCP server using @modelcontextprotocol/python-sdk
  camofox_client.py         # async httpx wrapper around camofox HTTP API
  tools.py                  # @tool-decorated MCP tools
  config.py                 # CamofoxConfig (URL, timeouts, autostart hint)
  errors.py                 # CamofoxUnreachable, etc.
tests/web_mcp/
  test_camofox_client.py
  test_tools.py             # respx-mocked camofox
  test_server.py            # MCP protocol smoke test
```

`pyproject.toml` adds:
```toml
[project.scripts]
cdo-web-mcp = "cdo.web_mcp:main"

[project.optional-dependencies]
web = ["mcp>=1.0", "httpx>=0.27"]   # already have httpx
```

## 5. MCP tool definitions

```python
@server.tool()
async def web_search(query: str, max_results: int = 5) -> list[SearchResult]:
    """Search the web. Returns titles + URLs + snippets."""
    # Open tab → navigate to https://duckduckgo.com/?q={query} via /navigate
    # → /snapshot to get accessibility tree → parse top N results

@server.tool()
async def fetch_page(url: str, mode: Literal["text", "snapshot"] = "text") -> str:
    """Fetch a URL. mode=text returns extracted readable text; snapshot
    returns the accessibility tree (better for clicking next)."""
    # /tabs/open with url → /tabs/{id}/extract or /tabs/{id}/snapshot

@server.tool()
async def screenshot(url: str) -> bytes:
    """Take a screenshot of a URL. Returns PNG bytes (base64 in MCP)."""
    # /tabs/open → /tabs/{id}/screenshot
```

Each tool gets a JSON schema auto-generated from type hints by the MCP SDK. No manual schema authoring.

## 6. camofox lifecycle

```python
class CamofoxClient:
    async def health() -> bool
    async def open_tab(url: str) -> tab_id
    async def snapshot(tab_id: str) -> dict
    async def extract(tab_id: str) -> str
    async def screenshot(tab_id: str) -> bytes
    async def close_tab(tab_id: str)
```

Each MCP tool call: open → action → close. No tab reuse across calls (simpler; camofox creates them fast).

If camofox is down, `health()` returns False and tools return a structured error: `{"error": "camofox not running. Start it with `cd /path/to/camofox-browser && npm start`"}`.

Optional: if `CAMOFOX_AUTOSTART_PATH` env var is set, attempt `subprocess.Popen(["npm", "start"], cwd=...)` in the background. Health-check loop until ready or timeout. Logs go to a temp file. Disabled by default (security: don't auto-spawn npm processes without explicit opt-in).

## 7. Claude Desktop MCP integration

Claude-3p's MCP config lives at:
```
~/Library/Application Support/Claude-3p/mcp.json
```
(actual path TBD — confirm during D2 implementation)

Format (per Anthropic MCP docs):
```json
{
  "mcpServers": {
    "cdo-web": {
      "command": "cdo-web-mcp",
      "env": {
        "CAMOFOX_URL": "http://localhost:9377"
      }
    }
  }
}
```

`cdo install --launch` gains a step that writes/merges this into the Claude-3p MCP config. Idempotent: detects existing entry, doesn't duplicate.

## 8. Tasks (estimate)

- **D1**: Bootstrap `src/cdo/web_mcp/` with empty MCP server scaffold. Ship a stub `cdo-web-mcp` binary that lists zero tools but registers correctly with Claude Desktop. **~1h**
- **D2**: `camofox_client.py` — async httpx wrapper around the 5–6 camofox endpoints we use. Tests via respx. **~1.5h**
- **D3**: `web_search` tool — open tab → DuckDuckGo HTML SERP → parse to structured results. The tricky part. **~2h**
- **D4**: `fetch_page` and `screenshot` tools. Smaller — camofox does the work. **~1h**
- **D5**: Wire into `cdo install --launch` to write Claude-3p MCP config. **~1h**
- **D6**: README, smoke-test cases (run camofox, ask Claude to search, verify), tag `v0.2.0a0`. **~1h**

**Total: ~8 hours of focused work.** Largely parallel-safe; could split D3 (parsing) from D4–D5 (transport).

## 9. Risks & open questions

- **R1: Claude Desktop's actual MCP config path.** Need to verify `~/Library/Application Support/Claude-3p/mcp.json` is right — Anthropic's docs reference different paths in different places. Solve in D5.
- **R2: Local model tool-call quality.** qwen3.6 may emit malformed tool calls when searching. The proxy already handles this (Ollama's `/api/show` capability check), but we should test against multiple model families during D6.
- **R3: DuckDuckGo HTML changes.** Search SERP scrapers always rot. Mitigate by parsing accessibility tree (more stable than CSS selectors) and adding a fallback.
- **R4: Performance.** Each tool call opens a new tab → ~500ms overhead. Acceptable for now; tab pooling is a v2 optimization.

## 10. Out of scope (deferred)

- Multi-step browsing flows (click → navigate → click)
- Cookie injection (login-required pages)
- Proxy rotation
- Headed (visible) browser mode for debugging
- Linux / Windows support — camofox is cross-platform but our `cdo install` integration is macOS-specific
- Caching of results

---

**End of Plan D spec.** Next step: when ready to implement, run `/superpowers:writing-plans` against this spec to produce the task-by-task implementation plan.
