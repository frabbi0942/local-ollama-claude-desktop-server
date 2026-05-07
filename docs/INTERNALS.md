# Internals: Claude Desktop's 3P Config Schema

This document captures schema discoveries from reverse-engineering Claude Desktop's `app.asar` bundle. None of this is in Anthropic's public docs at the time of writing (May 2026). It's the entire contract `cdo` depends on.

If Anthropic publishes an official enterprise-config spec, that supersedes this. Until then, this is the working knowledge.

## Method

Claude Desktop is an Electron app. Its JS source ships in `/Applications/Claude.app/Contents/Resources/app.asar`. The `asar` archive is a virtual filesystem; extract with:

```bash
npx --yes asar extract /Applications/Claude.app/Contents/Resources/app.asar /tmp/claude-app
```

The interesting code is the bundled main process at `/tmp/claude-app/.vite/build/index.js`. It's minified but readable when you grep for log strings or schema field names.

Key entry points used during this project's discovery:

| Search                                         | Found                                              |
|------------------------------------------------|---------------------------------------------------|
| `"Credentials loaded from enterprise config"`  | `CtA(e)` — config loader                          |
| `mcpServerCount`                               | `length` access on the loaded `mcpServers` field  |
| `"managedMcpServers"`                          | UI catalog (`managedMcpServers` → schema `gRt`)   |
| `gRt =`                                        | Array schema for managed MCP servers              |
| `cRt =`                                        | Per-MCP-server schema (name, url, transport, ...) |
| `function TWr(`                                | Reads `_meta.json` and the appliedId-named JSON   |
| `function CtA(`                                | Validates + caches the enterprise config          |
| `function SRt(`                                | Maps file fields to internal `provider`/`baseUrl` |
| `g6A = "-3p"`                                  | The magic suffix that triggers 3P resolution      |
| `appliedId`                                    | The actual `_meta.json` key (NOT `entries`)       |

Don't trust the names of helper functions (they're minifier-mangled like `LWr`, `BtA`, etc.). Trust the *string literals* — those are stable and uniquely greppable.

## File layout under `--user-data-dir`

When Claude Desktop is launched with `--user-data-dir=<dir>`, all enterprise-config reads happen relative to `<dir>`:

```
<userData>/
├── claude_desktop_config.json     # { "deploymentMode": "3p", "preferences": {...} }
├── configLibrary/
│   ├── _meta.json                 # { "appliedId": "<UUID>" }   ← KEY DETAIL
│   └── <UUID>.json                # the actual gateway config
├── Local State                    # Electron-managed; proves bootstrap happened
├── Cookies
└── Preferences
```

For our convention: `<UUID>` is `00000000-0000-4000-8000-000000000114` (matching what `ollama launch claude-desktop` writes; we keep the same UUID for compatibility).

## The `--user-data-dir` resolution quirk

```javascript
g6A = "-3p"
H5r = `Claude${g6A}`    // = "Claude-3p"

function d_t() {
  if (process.env.CLAUDE_USER_DATA_DIR) return CA.app.getPath("userData");
  if (process.platform === "win32" && process.env.LOCALAPPDATA)
    return path.join(process.env.LOCALAPPDATA, H5r);
  const e = CA.app.getPath("userData");
  return e.endsWith(g6A) ? e : `${e}${g6A}`;
}
```

On macOS, the resolver appends `-3p` to the userData path **unless it already ends in `-3p`**. So `--user-data-dir=Claude-3p` works as-is; `--user-data-dir=Claude` would get rewritten to `Claude-3p` (which would be wrong because `Claude-3p` would itself become `Claude-3p-3p`).

Implication: keep your alternate profile dir named `Claude-3p` exactly.

## `_meta.json` schema

```typescript
type Meta = {
  appliedId: string;   // UUID matching one of the *.json files in this dir
}
```

The validator is `B_t = /^[a-f0-9-]{36}$/`. Standard UUID format with hyphens.

**Common bug:** writing `{ "entries": [<uuid>] }` instead of `{ "appliedId": "<uuid>" }`. Claude silently returns `undefined` from `TWr()`, then `bWr()` gets an empty config, then `LWr()` reports `source.type = "none"`, then `[custom-3p] 3P mode active` is never logged, then Claude falls back to the default profile / Anthropic Cloud — **with no error message**. cdo had this bug in v0.1.0 through v0.2.0 and it was the root cause of "3P mode randomly stopped working" symptoms.

## Gateway enterprise-config schema (`<UUID>.json`)

The on-disk fields:

```typescript
type EnterpriseConfig = {
  // Required for 3P mode
  inferenceProvider: "gateway" | "vertex" | "bedrock" | "foundry";

  // Gateway-specific
  inferenceGatewayBaseUrl: string;       // must be valid URL
                                          //   https://... required UNLESS hostname
                                          //   ∈ {"127.0.0.1", "localhost", "[::1]"}
  inferenceGatewayApiKey?: string;       // OR set inferenceGatewayAuthScheme="sso"
                                          // OR set inferenceCredentialHelper
                                          // OR set bootstrapUrl
  inferenceGatewayAuthScheme?: "auto" | "x-api-key" | "bearer" | "sso";
  inferenceGatewayHeaders?: Record<string, string>;

  // Inference UX
  disableDeploymentModeChooser?: boolean;
  inferenceModels?: string[];   // optional explicit allowlist

  // MCP — the field name here is `managedMcpServers`, NOT `mcpServers`!
  managedMcpServers?: Array<ManagedMcpServer>;

  // ... many other fields (telemetry, egress, plugins) — out of scope for cdo
}

type ManagedMcpServer = {
  name: string;                  // unique within array
  url: string;                   // http (loopback only) or https
  transport?: "http" | "sse";    // probably required by validators in practice
  oauth?: boolean | OAuthConfig; // mutually exclusive with headers/headersHelper
  headers?: Record<string, string>;
  headersHelper?: string;
  headersHelperTtlSec?: number;
  toolPolicy?: "allow" | "ask" | "blocked";
  source?: "mdm" | "org-plugin" | "user";
}
```

## Why the schema names diverge

Claude Desktop normalizes the on-disk fields (`inferenceProvider`, `inferenceGatewayBaseUrl`, `managedMcpServers`) into a runtime-friendly object (`provider`, `baseUrl`, `mcpServers`). So when reading source code:

| Disk field                     | Runtime field          | Where used                          |
|--------------------------------|------------------------|--------------------------------------|
| `inferenceProvider`            | `provider`             | `SRt()` mapping                     |
| `inferenceGatewayBaseUrl`      | `baseUrl`              | `SRt()` mapping                     |
| `inferenceGatewayApiKey`       | `apiKey`               | `SRt()` mapping                     |
| `managedMcpServers`            | `mcpServers`           | **`SRt()` mapping — easy to miss**  |

**Don't** write `mcpServers` to the disk file — it gets ignored. **Do** write `managedMcpServers`.

## Local stdio MCP servers can't go in `<UUID>.json`

`managedMcpServers` is REMOTE MCP only. Each entry needs a URL with `http`/`sse` transport. There's no place in the enterprise config to register a stdio-based MCP server (one launched via `command: foo` over stdin/stdout).

There's a separate flag `isLocalDevMcpEnabled` (a boolean) that gates whether Claude Desktop's "Developer Settings" UI lets users configure local stdio MCP servers. That config is stored elsewhere (we never confirmed exactly where — likely workspace state).

**This is why cdo-web-mcp runs as an SSE HTTP server** instead of stdio: the enterprise config can register it.

## URL validator (`E_`)

```javascript
const E_ = aRt({allowLoopbackHttp: true});

// aRt is a Zod-like URL validator that:
//   - Requires https://...
//   - EXCEPT allows http://...  if hostname ∈ {"127.0.0.1", "localhost", "[::1]"}
//     (when allowLoopbackHttp: true is passed)
```

Implications:
- `http://127.0.0.1:4000` ✅ (loopback)
- `http://localhost:4000` ✅ (loopback)
- `http://[::1]:4000` ✅ (loopback)
- `http://10.0.0.5:4000` ❌ (private but not loopback — refused)
- `https://anything` ✅
- `http://anything-not-loopback` ❌

We use `127.0.0.1` exclusively for both the gateway URL and the cdo-web-mcp URL.

## Activation conditions for 3P mode

`function TF(e)` (= "deploymentModeIs3p"):

```javascript
function TF(e) {
  return SWr(e) && (_Rt(e) || are() !== "1p")
}

function SWr(e) {
  return e.inferenceProvider !== void 0
      || (QIA && e.bootstrapUrl !== void 0 && e.bootstrapEnabled !== false)
}

function _Rt(e) {
  return e.disableDeploymentModeChooser === true
}

function are() {
  // Reads `claude_desktop_config.json`'s `deploymentMode` field
  return JSON.parse(fs.readFileSync(<userData>/claude_desktop_config.json))
              .deploymentMode  // "3p" | "1p" | undefined
}
```

For 3P mode to activate:
- `inferenceProvider` must be set (or `bootstrapUrl` + `bootstrapEnabled !== false`)
- AND **either** `disableDeploymentModeChooser: true` **or** `claude_desktop_config.json.deploymentMode !== "1p"`

`ollama launch claude-desktop` sets `claude_desktop_config.json.deploymentMode = "3p"` for us. We also set `disableDeploymentModeChooser: true` in `<UUID>.json` as a belt-and-suspenders.

## Auth scheme detection

```javascript
case "gateway":
  return e.inferenceGatewayAuthScheme === "sso"
      || e.inferenceGatewayApiKey?.trim()
      || e.inferenceCredentialHelper
      || e.bootstrapUrl
    ? null  // OK
    : "one of inferenceGatewayApiKey, inferenceCredentialHelper, bootstrapUrl, "
    + "or inferenceGatewayAuthScheme: 'sso' must be set";
```

So at least one of:
- `inferenceGatewayApiKey` (any non-empty string)
- `inferenceGatewayAuthScheme: "sso"`
- `inferenceCredentialHelper`
- `bootstrapUrl`

Must be set for the gateway provider. cdo uses `inferenceGatewayApiKey: "cdo"` (the literal string `"cdo"` — Claude doesn't actually validate it, it just forwards as a Bearer/x-api-key header to our local proxy, which ignores it).

## Schema-validation catch (silent failures)

```javascript
gRt = Array(cRt.nullable().catch(null))
        .transform(e => e.filter(A => A !== null))
        .refine(e => new Set(e.map(A => A.name)).size === e.length,
                {message: "MCP server names must be unique"})
```

Each MCP entry that fails its individual schema is `catch(null)` → becomes `null` → filtered out of the final array. This means a malformed entry **does not throw** — it's silently dropped.

So if `mcpServerCount: 0` shows up despite `managedMcpServers` being non-empty in your file, one of your entries is failing validation. The way to debug: try entries one at a time, check `mcpServerCount`, narrow the field that's wrong.

## Debug log identifiers

Useful grep patterns for `~/Library/Logs/Claude/main.log` (or `Claude-3p/main.log` — depends on launch path):

| Grep                                | Tells you                                      |
|--------------------------------------|------------------------------------------------|
| `[custom-3p] Credentials loaded`     | 3P config was loaded; check `mcpServerCount`   |
| `[custom-3p] 3P mode active`         | Inference is going through your gateway       |
| `[custom-3p] Model discovery: N found; picker = N` | Your /v1/models response was accepted     |
| `[custom-3p] Gateway /v1/models returned 0 usable models { rawCount: N }` | Your /v1/models returned N entries but Claude rejected all — usually wrong shape |
| `Invalid custom3p enterprise config` | safeParse threw; field listed will tell you which |
| `[oauth] using cached token for ... api.anthropic.com` | Inference is going to ANTHROPIC, not your gateway — 3P mode probably failed to activate |

## Anthropic server-side tool types we drop

Claude Desktop sends these to the gateway as part of `tools[]`. They're tools Anthropic's cloud executes, not the model. cdo silently drops them at `translate/request.py` because Ollama has no equivalent.

| Tool type                         | What it does                              |
|-----------------------------------|-------------------------------------------|
| `web_search_20250305`             | Anthropic-cloud web search                |
| `bash_20250124`                   | Anthropic-cloud bash sandbox              |
| `text_editor_20250429`            | Anthropic-cloud text editor               |
| `computer_use_20250124` / variants| Anthropic-cloud screenshot+input          |

These have a `type` field but **no `input_schema`** field. cdo's `AnthToolDefinition` was originally strict (required `input_schema`), causing 400s. v0.1.2 added `extra="allow"` and a filter that forwards only function-shape tools to Ollama.

## Stable invariants (so far)

After ~12 hours of investigation across this project's lifetime, these have held across multiple Claude.app versions:

- `app.asar` is the source location
- `[custom-3p]` is the log prefix for 3P-mode events
- Field names: `inferenceProvider`, `inferenceGatewayBaseUrl`, `inferenceGatewayApiKey`, `disableDeploymentModeChooser`, `managedMcpServers`, `appliedId`, `deploymentMode`
- Loopback-HTTP exception list: `127.0.0.1`, `localhost`, `[::1]`
- `--user-data-dir` flag works for opening the alternate profile

If any of these change, look in `app.asar` for the new spelling and update both the installer and this doc.
