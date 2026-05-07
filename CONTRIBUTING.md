# Contributing to cdo

Thanks for your interest. cdo is a small project with strong opinions about how it's built — please read this before you submit a PR.

## Getting set up

```bash
git clone https://github.com/<your-handle>/cdo.git
cd cdo
uv venv && source .venv/bin/activate
uv pip install -e ".[dev]"
pytest -q          # 178+ tests; should be green and finish in ~15s
```

If `pytest` is red on a clean checkout, please open an issue with your platform and `python -V` before going further.

## Project shape

- **TDD throughout.** Every feature has tests written first. See [docs/superpowers/plans/](docs/superpowers/plans/) for the original implementation plans — they show the test-first cadence.
- **Pure functions where possible.** `translate/request.py`, `translate/response.py`, `sanitizer.py`, `media.py` have zero I/O. Anything else is fixture-mocked via `respx` for HTTP.
- **One responsibility per file.** Modules are small. If a file grows past ~250 lines, it's probably doing too much.
- **No emoji in source files.** Logs and CLI output OK; code itself, no.

## Where to make changes

| What you're working on              | Where it lives                                          |
|--------------------------------------|---------------------------------------------------------|
| Anthropic ↔ Ollama protocol bug      | `src/cdo/translate/request.py` or `response.py`         |
| Streaming-token / template-stripping | `src/cdo/sanitizer.py` (state machine)                  |
| Image / PDF processing               | `src/cdo/media.py`                                      |
| Claude.app or LaunchAgent lifecycle  | `src/cdo/installer.py`                                  |
| CLI commands or flags                | `src/cdo/cli.py` / `src/cdo/cli_doctor.py`              |
| MCP web tools (web_search etc.)      | `src/cdo/web_mcp/tools.py`                              |
| camofox HTTP client                  | `src/cdo/web_mcp/camofox_client.py`                     |
| Ollama HTTP client                   | `src/cdo/ollama_client.py`                              |

## Adding a new MCP tool to cdo-web-mcp

1. Add the function to `src/cdo/web_mcp/tools.py` with a `@mcp.tool()` decorator.
2. Make it use `client` (the module-level `CamofoxClient` instance).
3. Wrap in `try/finally` for tab cleanup. **Don't let `close_tab` raise** — it's called from `finally:` and would mask the original error.
4. Test in `tests/web_mcp/test_tools.py` with `AsyncMock`'d `client` (see `test_web_search_*` for the pattern).

## Adding a new model family to capability heuristics

Edit `src/cdo/ollama_client.py`:

```python
BUILTIN_VISION_FAMILIES = frozenset({
    ..., "your-new-vision-family",
})
BUILTIN_TOOL_FAMILIES = frozenset({
    ..., "your-new-tool-family",
})
```

Add a test case to `tests/test_ollama_client.py` showing the new family is recognized.

User-extensible alternative: users can add families to their `~/.config/cdo/config.yaml` without code changes. The built-ins are for "anyone who installs cdo gets this for free."

## Discovering new Claude Desktop schema

If you find Claude Desktop reading a config field cdo doesn't know about, **document it in [docs/INTERNALS.md](docs/INTERNALS.md)** with:

1. The grep pattern that found it (a stable string literal — not minifier-mangled identifiers)
2. The schema (TypeScript-style annotation)
3. A worked example showing what cdo writes for that field
4. Any gotchas (silent failure modes, schema validation traps, etc.)

The reverse-engineering process is documented at the top of INTERNALS.md.

## Commit style

- **Conventional commits** for the prefix: `feat(scope):`, `fix(scope):`, `docs(scope):`, `test(scope):`, `chore(scope):`, `refactor(scope):`.
- **Why before what** in the body. Logs, schema documents, or external behavior (Claude.app version, Ollama version) that prompted the change should be quoted in the body.
- **One commit per logical change.** Squash WIP commits before opening a PR.
- **Reference the relevant `app.asar` source** if the commit involves schema discoveries.

## Pull-request process

1. Fork, branch, commit, push.
2. Open a PR with a description that includes:
    - What changed
    - Why (link to issue if applicable)
    - How to test (include any new `cdo doctor` output, log snippets, or screenshots if UX changed)
3. Make sure `pytest -q` is green.
4. CI runs the full test suite. Manual smoke tests are documented in [docs/SMOKE_TEST.md](docs/SMOKE_TEST.md).

## Things we're unlikely to merge

- **New runtime dependencies** unless they replace something larger or solve a real problem. Each dep is a maintenance burden.
- **Refactors with no behavior change** unless the file size or coupling has become a real problem.
- **Features that require Anthropic Cloud** to function. cdo is local-first; Cowork's Cloud-only features (Chrome connector, native web_search, etc.) are explicitly out of scope. Use MCP for tool extensions instead.
- **Cross-platform installer code** that breaks the macOS path. Linux/Windows installer support is welcome as **separate** code paths, not a rewrite of `installer.py`.

## Getting unstuck

- Read [docs/INTERNALS.md](docs/INTERNALS.md) — most "why is Claude doing X?" questions have answers there.
- Read the [docs/superpowers/plans/](docs/superpowers/plans/) directory — these are the original test-first implementation plans, so any code you're touching has a documented intent.
- [Open an issue](https://github.com/<your-handle>/cdo/issues) with the question. Even if it turns out to be a doc gap, that's worth knowing.

## License

By submitting a PR, you agree your contributions are licensed under [Apache 2.0](LICENSE).
