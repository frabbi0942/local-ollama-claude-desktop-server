# Claude Desktop ↔ Ollama Bridge — Design

**Date:** 2026-05-06
**Status:** Design approved; ready for implementation plan
**Project codename:** `cdo` (claude-desktop-ollama)

---

## 1. Summary

`cdo` is an open-source local-first replacement for Ollama's gated cloud-only `ollama launch claude-desktop` feature. It lets Claude Desktop run entirely on local Ollama models with full feature parity for chat, streaming, thinking blocks, native tool calling, vision input, and PDF documents.

It exposes Anthropic's Messages API on `http://127.0.0.1:4000` and translates to Ollama's `/api/chat` on `http://127.0.0.1:11434`. A single Python package replaces the current LiteLLM-plus-config-patching workflow with two commands: `cdo install --launch` to enter local mode, `cdo restore` to leave it.

## 2. Goals & non-goals

### v1 goals

- Drop-in replacement for the LiteLLM-based setup currently documented in `claude-local-ollama-setup.md`.
- Streaming chat that renders cleanly in Claude Desktop (no leaked template tokens or raw thinking blocks).
- Native tool calling end-to-end: Claude Desktop's MCP tool definitions reach the model, the model's tool calls return as Anthropic `tool_use` blocks, tool results flow back as another turn.
- Thinking-model support: `<think>...</think>` and gpt-oss Harmony `<|channel|>analysis<|message|>` blocks render in Claude Desktop's collapsible thinking UI.
- Vision: Anthropic `image` content blocks (base64 and URL sources) pass through to vision-capable models.
- PDF: Anthropic `document` content blocks render to images + extracted text and pass through to vision-capable models.
- Auto-discovery of installed Ollama models, mapped to the model names Claude Desktop's UI knows about.
- macOS install/uninstall flow that mirrors `ollama launch claude-desktop` but works correctly on the first try.

### Non-goals (v1)

- Linux and Windows installer support. The proxy itself is portable, but the installer is macOS-specific.
- Web dashboard, TUI, prompt-caching equivalents, OCR fallback, lazy PDF rendering.
- Reverse-engineering Claude Desktop's profile-discovery mechanism. v1 leans on `ollama launch claude-desktop --config` to point Claude.app at the alternate user-data directory.
- Spreadsheets, DOCX, video, or other content types Anthropic does not natively support.
- Per-request overrides for media-processing limits (Anthropic's API has no equivalent).

## 3. Architecture

### 3.1 Topology

```
Claude Desktop
    │  POST /v1/messages          (Anthropic Messages API, SSE)
    │  GET  /v1/models
    │  POST /v1/messages/count_tokens
    │  GET  /healthz
    ▼
[cdo proxy]  http://127.0.0.1:4000
    │  POST /api/chat   (streaming)
    │  GET  /api/tags   (model discovery)
    │  GET  /api/show   (capabilities check)
    ▼
Ollama  http://127.0.0.1:11434
    ▼
Local model
```

The proxy is **stateless**. Claude Desktop owns conversation history and resends the full transcript each turn. The proxy never persists session data, which makes every code path testable and lets the server crash-restart without losing user state.

### 3.2 Module layout

```
claude-desktop-ollama/
├── pyproject.toml
├── src/cdo/
│   ├── cli.py                  # cdo serve | install | restore | doctor | launch | models
│   ├── config.py               # YAML loader, alias map, env overrides, defaults
│   ├── server.py               # FastAPI app factory, lifespan, exception handlers
│   ├── routes/
│   │   ├── messages.py         # POST /v1/messages — orchestrator
│   │   ├── models.py           # GET /v1/models
│   │   └── health.py
│   ├── translate/
│   │   ├── request.py          # Anthropic.MessagesRequest → Ollama.ChatRequest
│   │   └── response.py         # Ollama stream → Anthropic SSE event stream
│   ├── sanitizer.py            # streaming text cleaner + thinking-block extractor
│   ├── media.py                # image processing + PDF rendering
│   ├── ollama_client.py        # async httpx wrapper for Ollama HTTP API
│   ├── installer.py            # macOS install/restore: Claude-3p config, LaunchAgent
│   ├── models_types.py         # Pydantic types: ours, Anthropic's, Ollama's
│   └── errors.py               # exception classes + Anthropic-format error responses
├── tests/
│   ├── test_translate_request.py
│   ├── test_translate_response.py
│   ├── test_sanitizer.py
│   ├── test_media.py
│   ├── test_streaming_e2e.py   # respx-mocked Ollama
│   ├── test_installer.py
│   └── fixtures/
└── README.md
```

### 3.3 Module boundaries

- `translate/*` is pure functions. No I/O. Anthropic types in, Ollama types out (or vice versa). Fixture-driven testing.
- `sanitizer.py` is the only nontrivial state machine. Section 6 covers it.
- `ollama_client.py` is the only file that talks HTTP outbound. One-line mock in tests via `respx`.
- `media.py` is pure-ish: it fetches image URLs over HTTP through the same `httpx` client but otherwise transforms in-memory.
- `routes/messages.py` orchestrates: validate → translate → stream → sanitize → translate → emit. ~80 LOC.
- `installer.py` contains the macOS-specific bits (config files, LaunchAgent, Claude.app lifecycle) so the rest of the codebase stays portable.
- `errors.py` centralizes Anthropic-format error responses to prevent drift.

## 4. CLI surface

### 4.1 Commands

```
cdo install                # write Claude-3p config + LaunchAgent
cdo install --launch       # ...and open Claude.app in 3P mode after
cdo install --no-autostart # skip LaunchAgent
cdo restore                # remove Claude-3p config, stop autostart, reopen Claude normally
cdo serve                  # run proxy on 127.0.0.1:4000 (foreground)
cdo doctor                 # diagnose: Ollama up? config valid? models present? port free?
cdo launch                 # (re)open Claude in 3P mode without rewriting config
cdo models                 # list configured aliases and the Ollama tags they map to
cdo models set <alias> <ollama-tag>   # remap an alias
cdo logs                   # tail the proxy log (~/Library/Logs/cdo/cdo.log)
cdo logs -f                # follow mode
cdo update                 # self-update via the install method (pipx upgrade / uv tool upgrade)
cdo config edit            # open ~/.config/cdo/config.yaml in $EDITOR; validate on save
cdo config show            # print the merged effective config (defaults + user overrides)
cdo version                # print version + build info; included for `cdo doctor` parity
```

### 4.2 What `cdo install` does

1. Quit Claude.app via `osascript -e 'tell application "Claude" to quit'`, falling back to `pkill -f Claude.app` on timeout.
2. Ensure `~/Library/Application Support/Claude-3p/configLibrary/` exists.
3. Write `00000000-0000-4000-8000-000000000114.json` with `inferenceGatewayBaseUrl: http://127.0.0.1:4000` on the first try. (Ollama's installer writes the wrong URL and requires a second-step patch; ours doesn't.)
4. Write `configLibrary/_meta.json` listing the entry.
5. Install a LaunchAgent at `~/Library/LaunchAgents/com.cdo.proxy.plist` so `cdo serve` starts at login. Skippable with `--no-autostart`.
6. If `--launch`, run `ollama launch claude-desktop --config` (configures the alternate profile without rewriting our URL), then `open -a Claude`.

### 4.3 What `cdo restore` does

1. Quit Claude.
2. Run `ollama launch claude-desktop --restore` if Ollama is installed, otherwise delete `~/Library/Application Support/Claude-3p/` directly.
3. Stop and unload the LaunchAgent.
4. `open -a Claude` so the user lands back in normal Anthropic-cloud mode.

### 4.4 What `cdo doctor` checks

```
✓ Ollama reachable at http://127.0.0.1:11434
✓ At least one model installed (found: qwen3:32b, gpt-oss:20b, gemma3:12b)
✓ Proxy server running on 127.0.0.1:4000
✓ Claude-3p config exists and gateway URL is http://127.0.0.1:4000
✓ All configured aliases resolve to installed Ollama models
✗ Alias `claude-opus-4-7` → `qwen3:32b` does not support tools
  → run `cdo models set claude-opus-4-7 <tool-capable-model>`
```

Each failure includes the exact remediation command.

### 4.5 The user-visible install story

Replaces the current 5-step manual workflow:

```bash
brew install ollama && ollama pull qwen3:32b
uv tool install claude-desktop-ollama
cdo install --launch
```

## 5. Data flow

### 5.1 Streaming chat (text only)

**Inbound:** `POST /v1/messages` with the standard Anthropic body (`model`, `messages`, `system`, `stream`, `max_tokens`, etc.).

**Pipeline:**

```
routes/messages.py
  ├─→ config.resolve_alias("claude-opus-4-7") → "qwen3:32b"
  ├─→ translate.request.to_ollama(req, model="qwen3:32b")
  ├─→ ollama_client.stream_chat(payload) → yields Ollama line-JSON chunks
  └─→ translate.response.from_ollama(stream)
         ├─→ chunk.message.content → sanitizer.feed(token) → events
         ├─→ chunk.message.tool_calls → emit tool_use blocks
         └─→ chunk.done → emit message_delta + message_stop
```

**Outbound SSE event sequence (text only):**

```
message_start
content_block_start    index=0  type=text
content_block_delta    index=0  text_delta
...
content_block_stop     index=0
message_delta          stop_reason=end_turn
message_stop
```

**With thinking:**

```
content_block_start    index=0  type=thinking
content_block_delta    index=0  thinking_delta
content_block_stop     index=0
content_block_start    index=1  type=text
content_block_delta    index=1  text_delta
content_block_stop     index=1
message_delta + message_stop
```

The Sanitizer detects `<think>` and emits a `ThinkingEnter` event; the response translator closes any open text block, opens a `thinking` block, streams `thinking_delta` events, closes it, then opens a fresh text block at the next index.

### 5.2 Tool-calling round trip

**Turn 1 — request includes tool definitions:**

`translate.request` converts Anthropic's `tools[]` to Ollama's OpenAI-flavored `tools[]`:

```json
{"type": "function",
 "function": {"name": "get_weather",
              "parameters": { ...JSON Schema... }}}
```

**Turn 1 — Ollama responds with structured `tool_calls`:**

```json
{"message": {"role": "assistant", "content": "",
             "tool_calls": [{"id": "call_abc123",
                             "function": {"name": "get_weather",
                                          "arguments": {"city": "Tokyo"}}}]},
 "done": true}
```

**Turn 1 — emitted as Anthropic `tool_use`:**

```
content_block_start  index=0  content_block={"type":"tool_use",
                                             "id":"toolu_call_abc123",
                                             "name":"get_weather","input":{}}
content_block_delta  index=0  input_json_delta partial_json="{\"city\":"
content_block_delta  index=0  input_json_delta partial_json="\"Tokyo\"}"
content_block_stop   index=0
message_delta        stop_reason=tool_use
message_stop
```

**ID round-tripping:** the proxy is stateless, so it cannot maintain a server-side ID map. Instead, it prefixes Ollama's `call_abc123` with `toolu_` on the way out and strips the prefix on the way back in. Pure function, no registry.

**Turn 2 — Claude Desktop sends back the tool result:**

```json
{"messages": [
   {"role": "user", "content": "What's the weather in Tokyo?"},
   {"role": "assistant", "content": [
       {"type": "tool_use", "id": "toolu_call_abc123",
        "name": "get_weather", "input": {"city": "Tokyo"}}]},
   {"role": "user", "content": [
       {"type": "tool_result", "tool_use_id": "toolu_call_abc123",
        "content": "Sunny, 22°C"}]}]}
```

**Turn 2 — translated to Ollama:**

```json
{"messages": [
   {"role": "user", "content": "What's the weather in Tokyo?"},
   {"role": "assistant", "content": "",
    "tool_calls": [{"id": "call_abc123",
                    "function": {"name": "get_weather",
                                 "arguments": {"city": "Tokyo"}}}]},
   {"role": "tool", "tool_call_id": "call_abc123",
    "content": "Sunny, 22°C"}]}
```

### 5.3 Anthropic content-block translation reference

| Anthropic block         | Becomes in Ollama                                          |
|-------------------------|------------------------------------------------------------|
| `text`                  | concatenated into message's `content` string               |
| `image` (base64)        | processed by `media.prepare_image`, appended to `images[]` |
| `image` (url)           | fetched, processed, appended to `images[]`                 |
| `document` (PDF)        | `media.prepare_pdf` renders pages → `images[]`; text → `content` |
| `document` (text/csv/html) | inlined as text into `content`                          |
| `tool_use` (assistant)  | message's `tool_calls[]` entry                             |
| `tool_result` (user)    | converted to a separate `{"role":"tool",...}` message      |
| `thinking` (assistant)  | dropped from history — historical thinking is not re-sent  |

`system` (top-level Anthropic field) becomes the first `{"role":"system"}` message in Ollama's array.

### 5.4 Cancellation

Client disconnect mid-stream raises `ClientDisconnect` in FastAPI. The handler closes the `httpx` streaming context manager, sending Ollama a TCP RST so generation stops. No tokens wasted, no zombie jobs.

### 5.5 Mid-stream errors

Once the SSE response has begun, errors emit `message_delta` with `stop_reason: "error"` followed by `message_stop`, then the connection closes. Claude Desktop renders this as a clean stop — the least-bad option since SSE has no good "actually, error" mechanism mid-stream.

## 6. Sanitizer

### 6.1 Purpose

Strip raw chat-template tokens from the model's output stream and transform thinking-block markers into structured events that the response translator turns into Anthropic `thinking` content blocks.

### 6.2 State diagram

```
                ┌─────────────────────────────────────────────┐
                │            (open thinking marker)           │
                ▼                                             │
   ┌──────────────────┐                              ┌──────────────────┐
   │       TEXT       │                              │     THINKING     │
   │  emit text_delta │                              │ emit thinking_   │
   │                  │                              │     delta        │
   └──────────────────┘                              └──────────────────┘
       │      ▲                                          │       ▲
       │      │ (close thinking marker)                  │       │
       │      └──────────────────────────────────────────┘       │
       │                                                          │
       │  (drop tokens are dropped from either state)             │
       └──────────────────────────────────────────────────────────┘
```

A bounded buffer is orthogonal to state: while disambiguating a `<...>` sequence, characters are held instead of emitted.

### 6.3 Tag tables

```python
DROP_TOKENS = {
    "<|im_start|>", "<|im_end|>",
    "<|endoftext|>", "<|begin_of_text|>", "<|eot_id|>",
    "<|start_header_id|>", "<|end_header_id|>",
    "<|start|>", "<|return|>", "<|constrain|>",
    "<|tool_call|>", "<|tool_response|>",
}

THINKING_OPEN = {
    "<think>", "<thinking>",
    "<|channel|>analysis<|message|>",   # gpt-oss Harmony
}

THINKING_CLOSE = {
    "</think>", "</thinking>",
    "<|end|>",                          # only meaningful in THINKING
    "<|channel|>final<|message|>",      # gpt-oss switch to final answer
}

MAX_TAG_LEN = max(len(t) for t in (DROP_TOKENS | THINKING_OPEN | THINKING_CLOSE)) + 1
```

### 6.4 Algorithm

```
For each character `c` arriving from Ollama:
  1. If buffer empty and c != '<':
       emit c via current state's emitter; continue.
  2. Append c to buffer.
  3. Check, in this order:
       a. exact match in DROP_TOKENS         → discard buffer
       b. exact match in THINKING_OPEN       → emit ThinkingEnter; clear; state = THINKING
       c. exact match in THINKING_CLOSE
          AND state == THINKING              → emit ThinkingExit; clear; state = TEXT
       d. exact match in THINKING_CLOSE
          AND state == TEXT                  → discard buffer (stray close)
  4. No exact match yet — is buffer still a prefix of any known tag?
       Yes → keep buffering.
       No  → false alarm: emit buffer via current emitter; clear.
  5. If buffer length > MAX_TAG_LEN: stuck. Emit as text; clear.

On stream end: flush remaining buffer as text via current emitter.
```

### 6.5 Worked examples

| Sequence of chunks                                | Output events                                     |
|---------------------------------------------------|---------------------------------------------------|
| `"Hello "`, `"world"`                             | `Text("Hello ")`, `Text("world")`                 |
| `"<thi"`, `"nk>let me think</think>ans"`          | `ThinkingEnter`, `Thinking("let me think")`, `ThinkingExit`, `Text("ans")` |
| `"<x>not a tag"`                                  | `Text("<x>not a tag")` after disambiguation       |
| `"<|im_"`, `"start|>actual"`                      | `Text("actual")` (token dropped silently)         |
| `"<th"`, `"in"`, `"king>foo</thi"`, `"nking>"`    | `ThinkingEnter`, `Thinking("foo")`, `ThinkingExit` |
| `"<"` then EOF                                    | `Text("<")` (flushed on stream end)               |

### 6.6 Public interface

```python
from cdo.sanitizer import Sanitizer

s = Sanitizer()
async for chunk in ollama_stream:
    for event in s.feed(chunk.message.content):
        ...
for event in s.flush():
    ...
```

### 6.7 Out of scope

- Nested thinking blocks. First `</think>` closes; a subsequent `<think>` while in THINKING state is treated as content.
- Tool-call detection from text content. Ollama returns structured `tool_calls`; the Sanitizer does not parse `<tool_call>` XML out of text streams.
- Markdown awareness. Operates on characters; markdown passes through untouched.

## 7. Media (vision + PDF)

### 7.1 Module: `media.py`

```
prepare_image(block: AnthropicImageBlock) -> str (base64)
    Decodes Anthropic's source (base64 inline OR fetches URL).
    Converts WebP/GIF → PNG via Pillow if needed.
    Resizes if longest edge > config.media.max_image_dimension (default 1568px).
    Returns base64 string ready for Ollama's `images` array.

prepare_pdf(block: AnthropicDocumentBlock) -> tuple[list[str], str]
    Renders each page via pypdfium2 at config.media.pdf_render_dpi (default 150).
    Caps at config.media.max_pdf_pages (default 20); raises InvalidRequest if exceeded.
    Optionally extracts text per page (config.media.pdf_extract_text: true).
    Returns (list_of_page_image_b64, extracted_text).
```

### 7.2 Resulting Ollama payload shape

```json
{
  "role": "user",
  "content": "[PDF: report.pdf — 3 pages]\nExtracted text:\n... \n\nWhat's the conclusion?",
  "images": ["<page1_b64>", "<page2_b64>", "<page3_b64>", "<user_uploaded_jpeg_b64>"]
}
```

### 7.3 Vision capability detection

`ollama_client.get_model_info(tag)` calls `GET /api/show` once per model and caches the response per process. The interesting field is `capabilities` (Ollama 0.4+) which lists `"vision"` for vision-capable models.

Fallback for older Ollama: family-name heuristic — `gemma3`, `llava`, `llama3.2-vision`, `qwen2.5-vl`, `qwen3-vl`, `minicpm-v`, `moondream`, `granite3.2-vision`.

If a request includes images or PDFs but the resolved model is not vision-capable:

```json
{
  "type": "error",
  "error": {
    "type": "invalid_request_error",
    "message": "Model 'qwen3:32b' (alias 'claude-opus-4-7') does not support images. Map the alias to a vision-capable model: cdo models set claude-opus-4-7 qwen3-vl:32b"
  }
}
```

### 7.4 Dependencies

- **Pillow ≥ 10.0** — image resize/convert. Apache-style license, ~3MB, ubiquitous.
- **pypdfium2 ≥ 4.30** — PDF rendering via PDFium (Chrome's engine). Apache 2.0, ~10MB pre-built wheels for macOS arm64/x86_64 + Linux + Windows. Chosen over PyMuPDF (AGPL-only) and pdf2image (requires system Poppler).

### 7.5 Out of scope (v1)

- Streaming/lazy PDF rendering. We render the whole PDF up front; with the 20-page cap and 150 DPI the time-to-first-token cost is ~0.5–1s on M-series Macs.
- OCR for scanned PDFs. Vision models can read rendered images directly, less accurately. Tesseract is a 50MB+ dep we are not adding.
- XLSX, DOCX, video.
- Per-request overrides for media limits (Anthropic's API has no equivalent).

## 8. Configuration

`~/.config/cdo/config.yaml` — optional; sensible defaults are baked into `config.py`.

```yaml
server:
  host: 127.0.0.1
  port: 4000
  log_level: info        # debug | info | warning | error

ollama:
  base_url: http://127.0.0.1:11434
  request_timeout: 600
  keep_alive: "30m"

# aliases are populated by `cdo install` from the user's actual `ollama list`
# output. No tags are baked into defaults — the installer reads what's
# present and assigns largest → opus aliases, mid → sonnet, smallest → haiku.
# Users can edit afterwards with `cdo models set <alias> <tag>` or by hand.
# Example of what `cdo install` might write:
#
# aliases:
#   claude-opus-4-7:   <largest installed model>
#   claude-sonnet-4-6: <mid-sized installed model>
#   claude-haiku-4-5:  <smallest installed model>
#   claude-opus-4-5:   <largest installed model>
#   claude-sonnet-4-5: <mid-sized installed model>

# default_model is also derived from `ollama list` — typically the mid-sized model.
# Used when Claude Desktop requests an alias not in the map above.

sanitizer:
  drop_template_tokens: true
  thinking_handling: extract        # extract | drop | passthrough
  max_tag_length: 64

tools:
  enabled: true
  # warn — log warning, forward request anyway (model will likely emit garbled text)
  # error — return invalid_request_error to Claude Desktop
  # silent_fallback — strip tools[] from the Ollama request and inject a
  #     human-readable list of available tools into the system prompt;
  #     the model can describe what it would do but cannot actually call tools
  unsupported_model_behavior: warn  # warn | error | silent_fallback

media:
  max_image_dimension: 1568
  max_pdf_pages: 20
  pdf_render_dpi: 150
  pdf_extract_text: true
  fetch_url_timeout: 30
  max_image_bytes: 20971520
```

`cdo install` always writes alias mappings derived from the user's actual `ollama list` output — no tags are hardcoded into defaults. The mapping rule: largest installed model → opus aliases, mid → sonnet, smallest → haiku. If the user has fewer than three models installed, `cdo install` reuses the available ones and emits a `cdo doctor` warning recommending they pull more variety.

If `ollama list` returns zero models, `cdo install` exits with a non-zero status and the message: `No Ollama models installed. Run \`ollama pull <model>\` first; suggested: ollama pull qwen3:32b`.

## 9. Errors

`errors.py` defines the exception hierarchy:

```python
class CDOError(Exception):
    anthropic_type: str    # api_error | not_found_error | invalid_request_error | overloaded_error
    http_status: int
    message: str

class OllamaUnreachable(CDOError):           # 502 / api_error
class ModelNotInstalled(CDOError):           # 404 / not_found_error
class ModelDoesNotSupportTools(CDOError):    # 400 / invalid_request_error
class ModelDoesNotSupportVision(CDOError):   # 400 / invalid_request_error
class InvalidRequest(CDOError):              # 400 / invalid_request_error
class OllamaContextOverflow(CDOError):       # 400 / invalid_request_error
```

A single FastAPI exception handler converts any `CDOError` into:

```json
{"type": "error",
 "error": {"type": "<anthropic_type>",
           "message": "<actionable message>"}}
```

Mid-stream errors follow Section 5.5: clean stop via `message_delta` + `message_stop`, no error JSON in the SSE body.

## 10. Logging

- Structured JSON logs via Python's `logging` (no extra dep).
- One log line per request: `request_id`, `model`, `alias`, `tools_count`, `tokens_in`, `tokens_out`, `duration_ms`, `outcome`.
- `--log-level debug` adds: request body, sanitizer state transitions, every Ollama chunk.
- Logs to `~/Library/Logs/cdo/cdo.log` under LaunchAgent, stderr otherwise.

## 11. Testing

| Layer            | What's tested                                            | How                                |
|------------------|----------------------------------------------------------|------------------------------------|
| `sanitizer.py`   | Every tag, every chunk-boundary split, fuzz invariant    | Pure-Python, no I/O; ~80 cases     |
| `translate/*.py` | Anthropic↔Ollama JSON shape conversions                  | Golden-file fixtures (in/out JSON) |
| `media.py`       | Image resize, format convert, URL fetch, PDF render, page caps | Pillow + pypdfium2 + respx mocks |
| `routes/messages.py` | End-to-end pipeline with mocked Ollama               | `respx` to mock `httpx`            |
| `installer.py`   | Config file write, restore round-trip                    | tmp dir; assert files exist/absent |
| Manual smoke     | Real Claude Desktop → real Ollama → real model           | `cdo install --launch`; chat       |

### 11.1 Sanitizer test surface

- Each tag in each table → opens, closes, or drops correctly.
- Each tag split across every possible chunk boundary (parameterize `split_at`).
- Mixed text + tag in one chunk (`"foo<think>bar"`).
- Stuck-buffer test (lone `<` then EOF).
- 70-character run starting with `<` that never matches anything.
- Random fuzz: 1000 random strings, assert every input character ends up in `text + thinking + dropped`.

### 11.2 Media test surface

- Base64 image passthrough with no resize triggered.
- 4000×3000 image → resized to longest-edge 1568.
- WebP input → PNG output.
- URL source → respx-mocked fetch → base64.
- 3-page PDF fixture → 3 images + extracted text.
- 50-page PDF + cap=20 → `InvalidRequest`.
- Image + non-vision model → `ModelDoesNotSupportVision`.
- `/api/show` called once per model, cached.

Fixture corpus in `tests/fixtures/media/`: tiny PNG, tiny WebP, 3-page synthetic PDF (~30KB total, generated once and committed).

CI on GitHub Actions runs everything except the manual smoke test. Target test-suite runtime: < 5s.

## 12. Packaging

```toml
[project]
name = "claude-desktop-ollama"
version = "0.1.0"
requires-python = ">=3.11"
dependencies = [
  "fastapi>=0.110",
  "httpx>=0.27",
  "uvicorn[standard]>=0.27",
  "pydantic>=2.6",
  "click>=8.1",
  "pyyaml>=6.0",
  "Pillow>=10.0",
  "pypdfium2>=4.30",
]

[project.scripts]
cdo = "cdo.cli:main"
```

Distribution targets:

1. **`uv tool install` / `pipx install`** — primary install path.
2. **Homebrew tap** (`brew install cdo-tools/cdo/cdo`) — once stable.
3. **Standalone PyInstaller binary** — stretch goal for v0.3.

Not published to the Mac App Store: the installer mutates `~/Library/Application Support/Claude-3p` which is sandboxed-out.

## 13. Migration from current setup

The existing `~/Desktop/claude-local-ollama-setup.md` workflow collapses from 5+ steps into:

```bash
brew install ollama && ollama pull qwen3:32b
uv tool install claude-desktop-ollama
cdo install --launch
```

`cdo restore` cleanly reverses everything. The user's existing `~/.litellm_config.yaml` and the manual Python config-patch step both become obsolete.

## 14. Deferred to v2

- Linux + Windows installer (the proxy is portable; only the Claude.app integration is macOS-specific).
- Web dashboard at `http://127.0.0.1:4000/` showing recent requests, token counts, active model.
- `cdo tui` — terminal UI for live request tail.
- Prompt-caching equivalent via Ollama `keep_alive` reuse heuristics.
- Reverse-engineering Claude Desktop's profile-discovery env var so install needs zero Ollama dependency.
- Lazy/streaming PDF rendering.
- OCR fallback for scanned PDFs.
- Pre-built standalone binary via PyInstaller.
- XLSX / DOCX document support.
- Vision-content tool calls (if Anthropic adds them).
