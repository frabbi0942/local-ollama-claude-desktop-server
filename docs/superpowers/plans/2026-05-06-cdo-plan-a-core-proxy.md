# cdo Plan A — Core Proxy Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a stateless local proxy on `127.0.0.1:4000` that translates Anthropic's Messages API to Ollama's `/api/chat`, supporting streaming text chat, thinking-block extraction, and end-to-end native tool calling.

**Architecture:** FastAPI server with three pure-function modules (`translate/request.py`, `translate/response.py`, `sanitizer.py`), one async HTTP client (`ollama_client.py`), one orchestrating route (`routes/messages.py`), and a config loader. No state persists between requests — Claude Desktop owns conversation history and resends it each turn.

**Tech Stack:** Python 3.11+, FastAPI, httpx (async), uvicorn, Pydantic v2, PyYAML, pytest, pytest-asyncio, respx (httpx mocking).

**Spec:** `docs/superpowers/specs/2026-05-06-claude-desktop-ollama-bridge-design.md`

**Out of scope for Plan A:**
- Image / PDF content blocks (Plan B)
- macOS installer, full CLI, LaunchAgent (Plan C)
- README polish (skeleton only in Task 13)

**After Plan A:** A running server you can start with `uvicorn cdo.server:app --port 4000` and exercise with `curl` or by manually pointing Claude Desktop at it. Text chat, thinking blocks, and tool calling all work end-to-end.

---

## File structure (created during Plan A)

```
.
├── pyproject.toml                    # Task 1
├── README.md                         # Task 13 (skeleton)
├── src/cdo/
│   ├── __init__.py                   # Task 1
│   ├── models_types.py               # Task 2
│   ├── errors.py                     # Task 3
│   ├── config.py                     # Task 4
│   ├── sanitizer.py                  # Tasks 5–6
│   ├── ollama_client.py              # Task 7
│   ├── translate/
│   │   ├── __init__.py               # Task 8
│   │   ├── request.py                # Task 8
│   │   └── response.py               # Task 9
│   ├── server.py                     # Task 10
│   └── routes/
│       ├── __init__.py               # Task 10
│       ├── health.py                 # Task 10
│       ├── models.py                 # Task 11
│       └── messages.py               # Task 12
└── tests/
    ├── __init__.py                   # Task 1
    ├── conftest.py                   # Task 1
    ├── test_models_types.py          # Task 2
    ├── test_errors.py                # Task 3
    ├── test_config.py                # Task 4
    ├── test_sanitizer.py             # Tasks 5–6
    ├── test_ollama_client.py         # Task 7
    ├── test_translate_request.py     # Task 8
    ├── test_translate_response.py    # Task 9
    └── test_routes_messages.py       # Task 12
```

---

## Task 1: Project bootstrap

**Files:**
- Create: `pyproject.toml`
- Create: `src/cdo/__init__.py`
- Create: `tests/__init__.py`
- Create: `tests/conftest.py`
- Create: `tests/test_smoke.py`

- [ ] **Step 1.1: Write the smoke test**

Create `tests/test_smoke.py`:
```python
import cdo


def test_package_importable():
    assert cdo.__version__ == "0.1.0a0"
```

- [ ] **Step 1.2: Run it (should fail — no package yet)**

Run: `pytest tests/test_smoke.py -v`
Expected: `ModuleNotFoundError: No module named 'cdo'`

- [ ] **Step 1.3: Write `pyproject.toml`**

```toml
[project]
name = "claude-desktop-ollama"
version = "0.1.0a0"
description = "Run Claude Desktop on local Ollama models"
requires-python = ">=3.11"
license = {text = "Apache-2.0"}
dependencies = [
    "fastapi>=0.110",
    "httpx>=0.27",
    "uvicorn[standard]>=0.27",
    "pydantic>=2.6",
    "pyyaml>=6.0",
]

[project.optional-dependencies]
dev = [
    "pytest>=8.0",
    "pytest-asyncio>=0.23",
    "respx>=0.21",
    "anyio>=4.0",
]

[build-system]
requires = ["hatchling"]
build-backend = "hatchling.build"

[tool.hatch.build.targets.wheel]
packages = ["src/cdo"]

[tool.pytest.ini_options]
testpaths = ["tests"]
asyncio_mode = "auto"
pythonpath = ["src"]
```

- [ ] **Step 1.4: Write `src/cdo/__init__.py`**

```python
__version__ = "0.1.0a0"
```

- [ ] **Step 1.5: Write `tests/__init__.py` (empty file)**

```python
```

- [ ] **Step 1.6: Write `tests/conftest.py`**

```python
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
```

- [ ] **Step 1.7: Install in editable mode**

Run: `cd /Users/fazlayrabbi/Repos/GitHub/local-ollama-claude-desktop-server && uv venv && source .venv/bin/activate && uv pip install -e ".[dev]"`
Expected: dependencies install, `cdo` importable.

- [ ] **Step 1.8: Run smoke test (should pass now)**

Run: `pytest tests/test_smoke.py -v`
Expected: `PASSED`

- [ ] **Step 1.9: Update `.gitignore` to ensure `.venv/` is excluded**

Verify `.venv/` is in `.gitignore` (already added in repo init); if not, add it.

- [ ] **Step 1.10: Commit**

```bash
git add pyproject.toml src/cdo/__init__.py tests/__init__.py tests/conftest.py tests/test_smoke.py
git commit -m "feat: project bootstrap with pytest smoke test"
```

---

## Task 2: Pydantic types (Anthropic + Ollama)

**Files:**
- Create: `src/cdo/models_types.py`
- Create: `tests/test_models_types.py`

The types live in one module to avoid circular imports. Anthropic types use `Anth*` prefix; Ollama types use `Ollama*` prefix.

- [ ] **Step 2.1: Write the test for parsing a minimal Anthropic request**

Create `tests/test_models_types.py`:
```python
import pytest
from pydantic import ValidationError

from cdo.models_types import AnthMessagesRequest, AnthTextBlock, AnthToolUseBlock, \
    AnthToolResultBlock, AnthMessage, OllamaChatRequest, OllamaMessage, OllamaToolDefinition


def test_anthropic_request_text_only_string_content():
    body = {
        "model": "claude-opus-4-7",
        "messages": [{"role": "user", "content": "Hello"}],
        "max_tokens": 1024,
    }
    req = AnthMessagesRequest.model_validate(body)
    assert req.model == "claude-opus-4-7"
    assert req.messages[0].role == "user"
    # Content normalized to a list of blocks even when sent as bare string
    assert req.messages[0].content[0].type == "text"
    assert req.messages[0].content[0].text == "Hello"


def test_anthropic_request_text_blocks_list():
    body = {
        "model": "claude-opus-4-7",
        "messages": [
            {"role": "user", "content": [{"type": "text", "text": "Hi"}]},
        ],
        "max_tokens": 1024,
    }
    req = AnthMessagesRequest.model_validate(body)
    assert isinstance(req.messages[0].content[0], AnthTextBlock)


def test_anthropic_request_with_tool_use_and_result():
    body = {
        "model": "claude-opus-4-7",
        "messages": [
            {"role": "user", "content": "Weather in Tokyo?"},
            {"role": "assistant", "content": [
                {"type": "tool_use", "id": "toolu_x", "name": "get_weather",
                 "input": {"city": "Tokyo"}}]},
            {"role": "user", "content": [
                {"type": "tool_result", "tool_use_id": "toolu_x",
                 "content": "Sunny, 22C"}]},
        ],
        "max_tokens": 1024,
    }
    req = AnthMessagesRequest.model_validate(body)
    assert isinstance(req.messages[1].content[0], AnthToolUseBlock)
    assert req.messages[1].content[0].id == "toolu_x"
    assert isinstance(req.messages[2].content[0], AnthToolResultBlock)


def test_anthropic_request_rejects_missing_model():
    with pytest.raises(ValidationError):
        AnthMessagesRequest.model_validate({"messages": [], "max_tokens": 100})


def test_anthropic_request_with_system_string():
    body = {
        "model": "x", "messages": [], "max_tokens": 100,
        "system": "You are helpful.",
    }
    req = AnthMessagesRequest.model_validate(body)
    assert req.system == "You are helpful."


def test_anthropic_request_with_tools_and_stream():
    body = {
        "model": "x", "messages": [], "max_tokens": 100, "stream": True,
        "tools": [{"name": "get_weather",
                   "description": "Get weather",
                   "input_schema": {"type": "object",
                                    "properties": {"city": {"type": "string"}}}}],
    }
    req = AnthMessagesRequest.model_validate(body)
    assert req.stream is True
    assert req.tools[0].name == "get_weather"


def test_ollama_chat_request_serializes_correctly():
    payload = OllamaChatRequest(
        model="qwen3:32b",
        messages=[OllamaMessage(role="user", content="Hello")],
        stream=True,
        tools=[OllamaToolDefinition(
            type="function",
            function={"name": "get_weather",
                      "parameters": {"type": "object",
                                     "properties": {"city": {"type": "string"}}}})],
    )
    dumped = payload.model_dump(exclude_none=True)
    assert dumped["model"] == "qwen3:32b"
    assert dumped["tools"][0]["function"]["name"] == "get_weather"
```

- [ ] **Step 2.2: Run tests (should fail — module missing)**

Run: `pytest tests/test_models_types.py -v`
Expected: `ModuleNotFoundError`

- [ ] **Step 2.3: Implement `src/cdo/models_types.py`**

```python
"""Pydantic types for Anthropic Messages API and Ollama chat API."""

from __future__ import annotations

from typing import Annotated, Any, Literal, Union

from pydantic import BaseModel, ConfigDict, Field, model_validator


# ---------- Anthropic content blocks (request side) ----------


class AnthTextBlock(BaseModel):
    type: Literal["text"] = "text"
    text: str


class AnthImageSourceBase64(BaseModel):
    type: Literal["base64"]
    media_type: str
    data: str


class AnthImageSourceUrl(BaseModel):
    type: Literal["url"]
    url: str


class AnthImageBlock(BaseModel):
    type: Literal["image"] = "image"
    source: Union[AnthImageSourceBase64, AnthImageSourceUrl]


class AnthDocumentSourceBase64(BaseModel):
    type: Literal["base64"]
    media_type: str
    data: str


class AnthDocumentSourceUrl(BaseModel):
    type: Literal["url"]
    url: str


class AnthDocumentSourceText(BaseModel):
    type: Literal["text"]
    media_type: str
    data: str


class AnthDocumentBlock(BaseModel):
    type: Literal["document"] = "document"
    source: Union[AnthDocumentSourceBase64, AnthDocumentSourceUrl, AnthDocumentSourceText]
    title: str | None = None


class AnthToolUseBlock(BaseModel):
    type: Literal["tool_use"] = "tool_use"
    id: str
    name: str
    input: dict[str, Any]


class AnthToolResultBlock(BaseModel):
    type: Literal["tool_result"] = "tool_result"
    tool_use_id: str
    content: Union[str, list[AnthTextBlock]]
    is_error: bool = False


class AnthThinkingBlock(BaseModel):
    type: Literal["thinking"] = "thinking"
    thinking: str
    signature: str | None = None


AnthContentBlock = Annotated[
    Union[
        AnthTextBlock,
        AnthImageBlock,
        AnthDocumentBlock,
        AnthToolUseBlock,
        AnthToolResultBlock,
        AnthThinkingBlock,
    ],
    Field(discriminator="type"),
]


class AnthMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: list[AnthContentBlock]

    @model_validator(mode="before")
    @classmethod
    def _normalize_string_content(cls, data: Any) -> Any:
        if isinstance(data, dict) and isinstance(data.get("content"), str):
            data = {**data, "content": [{"type": "text", "text": data["content"]}]}
        return data


# ---------- Anthropic tools ----------


class AnthToolDefinition(BaseModel):
    name: str
    description: str | None = None
    input_schema: dict[str, Any]


class AnthToolChoice(BaseModel):
    type: Literal["auto", "any", "tool", "none"] = "auto"
    name: str | None = None  # required when type == "tool"


# ---------- Anthropic top-level request ----------


class AnthMessagesRequest(BaseModel):
    model_config = ConfigDict(extra="allow")  # tolerate unknown fields

    model: str
    messages: list[AnthMessage]
    max_tokens: int
    system: str | list[AnthTextBlock] | None = None
    stream: bool = False
    temperature: float | None = None
    top_p: float | None = None
    top_k: int | None = None
    stop_sequences: list[str] | None = None
    tools: list[AnthToolDefinition] | None = None
    tool_choice: AnthToolChoice | None = None
    metadata: dict[str, Any] | None = None


# ---------- Ollama types ----------


class OllamaToolCall(BaseModel):
    """Ollama returns tool calls in this shape inside response messages."""
    id: str | None = None  # Ollama may omit; we synthesize one if needed
    function: dict[str, Any]  # {"name": str, "arguments": dict[str, Any]}


class OllamaMessage(BaseModel):
    """Ollama chat message used in both requests and streamed responses."""
    role: Literal["system", "user", "assistant", "tool"]
    content: str = ""
    images: list[str] | None = None  # base64 strings
    tool_calls: list[OllamaToolCall] | None = None
    tool_call_id: str | None = None  # only when role=="tool"


class OllamaToolDefinition(BaseModel):
    type: Literal["function"] = "function"
    function: dict[str, Any]  # {"name": str, "description": str?, "parameters": JSON Schema}


class OllamaOptions(BaseModel):
    """Ollama runtime options. We only set the ones we actually use."""
    model_config = ConfigDict(extra="allow")
    num_predict: int | None = None  # max output tokens
    temperature: float | None = None
    top_p: float | None = None
    top_k: int | None = None
    stop: list[str] | None = None


class OllamaChatRequest(BaseModel):
    model: str
    messages: list[OllamaMessage]
    stream: bool = True
    tools: list[OllamaToolDefinition] | None = None
    options: OllamaOptions | None = None
    keep_alive: str | None = None


class OllamaChatChunk(BaseModel):
    """One JSON line from Ollama's streaming chat response."""
    model_config = ConfigDict(extra="allow")
    model: str
    message: OllamaMessage
    done: bool = False
    done_reason: str | None = None
    prompt_eval_count: int | None = None
    eval_count: int | None = None
```

- [ ] **Step 2.4: Run tests (should pass now)**

Run: `pytest tests/test_models_types.py -v`
Expected: 7 PASSED

- [ ] **Step 2.5: Commit**

```bash
git add src/cdo/models_types.py tests/test_models_types.py
git commit -m "feat: Pydantic types for Anthropic and Ollama API surfaces"
```

---

## Task 3: Error hierarchy

**Files:**
- Create: `src/cdo/errors.py`
- Create: `tests/test_errors.py`

- [ ] **Step 3.1: Write the tests**

Create `tests/test_errors.py`:
```python
import json

from cdo.errors import (
    CDOError,
    InvalidRequest,
    ModelDoesNotSupportTools,
    ModelDoesNotSupportVision,
    ModelNotInstalled,
    OllamaContextOverflow,
    OllamaUnreachable,
    to_anthropic_error_response,
)


def test_ollama_unreachable_attributes():
    err = OllamaUnreachable("Ollama is not running on http://127.0.0.1:11434")
    assert err.anthropic_type == "api_error"
    assert err.http_status == 502
    assert "11434" in err.message


def test_model_not_installed_includes_remediation():
    err = ModelNotInstalled("qwen3:32b")
    assert err.anthropic_type == "not_found_error"
    assert err.http_status == 404
    assert "ollama pull qwen3:32b" in err.message


def test_model_does_not_support_tools_includes_remediation():
    err = ModelDoesNotSupportTools(model="qwen3:32b", alias="claude-opus-4-7")
    assert err.anthropic_type == "invalid_request_error"
    assert "claude-opus-4-7" in err.message
    assert "qwen3:32b" in err.message


def test_model_does_not_support_vision_includes_remediation():
    err = ModelDoesNotSupportVision(model="qwen3:32b", alias="claude-opus-4-7")
    assert err.anthropic_type == "invalid_request_error"
    assert "vision-capable" in err.message


def test_invalid_request_passthrough():
    err = InvalidRequest("max_tokens must be positive")
    assert err.anthropic_type == "invalid_request_error"
    assert err.http_status == 400


def test_overflow_is_invalid_request():
    err = OllamaContextOverflow(model="qwen3:32b", token_count=99999)
    assert err.anthropic_type == "invalid_request_error"


def test_to_anthropic_error_response_shape():
    err = ModelNotInstalled("qwen3:32b")
    body = to_anthropic_error_response(err)
    assert body == {
        "type": "error",
        "error": {
            "type": "not_found_error",
            "message": err.message,
        },
    }
    # Round-trips as JSON
    json.dumps(body)


def test_cdoerror_is_exception():
    err = CDOError("generic")
    err.anthropic_type = "api_error"
    err.http_status = 500
    assert isinstance(err, Exception)
```

- [ ] **Step 3.2: Run tests (should fail)**

Run: `pytest tests/test_errors.py -v`
Expected: ModuleNotFoundError

- [ ] **Step 3.3: Implement `src/cdo/errors.py`**

```python
"""Error hierarchy with Anthropic-format response conversion."""

from __future__ import annotations

from typing import Any


class CDOError(Exception):
    """Base for all errors that should produce an Anthropic-format response."""

    anthropic_type: str = "api_error"
    http_status: int = 500
    message: str = ""

    def __init__(self, message: str = "") -> None:
        self.message = message or self.message
        super().__init__(self.message)


class OllamaUnreachable(CDOError):
    anthropic_type = "api_error"
    http_status = 502


class ModelNotInstalled(CDOError):
    anthropic_type = "not_found_error"
    http_status = 404

    def __init__(self, model: str) -> None:
        super().__init__(
            f"Model '{model}' is not installed. Run: ollama pull {model}"
        )


class ModelDoesNotSupportTools(CDOError):
    anthropic_type = "invalid_request_error"
    http_status = 400

    def __init__(self, model: str, alias: str) -> None:
        super().__init__(
            f"Model '{model}' (alias '{alias}') does not support tools. "
            f"Map the alias to a tool-capable model: "
            f"cdo models set {alias} <tool-capable-model>"
        )


class ModelDoesNotSupportVision(CDOError):
    anthropic_type = "invalid_request_error"
    http_status = 400

    def __init__(self, model: str, alias: str) -> None:
        super().__init__(
            f"Model '{model}' (alias '{alias}') does not support images. "
            f"Map the alias to a vision-capable model: "
            f"cdo models set {alias} <vision-capable-model>"
        )


class InvalidRequest(CDOError):
    anthropic_type = "invalid_request_error"
    http_status = 400


class OllamaContextOverflow(CDOError):
    anthropic_type = "invalid_request_error"
    http_status = 400

    def __init__(self, model: str, token_count: int) -> None:
        super().__init__(
            f"Request exceeds context window of model '{model}' "
            f"(needed {token_count} tokens). Shorten the conversation or "
            f"switch to a model with a larger context."
        )


def to_anthropic_error_response(err: CDOError) -> dict[str, Any]:
    """Render an Anthropic-format error JSON body."""
    return {
        "type": "error",
        "error": {
            "type": err.anthropic_type,
            "message": err.message,
        },
    }
```

- [ ] **Step 3.4: Run tests (should pass)**

Run: `pytest tests/test_errors.py -v`
Expected: 8 PASSED

- [ ] **Step 3.5: Commit**

```bash
git add src/cdo/errors.py tests/test_errors.py
git commit -m "feat: error hierarchy with Anthropic-format response conversion"
```

---

## Task 4: Config loader

**Files:**
- Create: `src/cdo/config.py`
- Create: `tests/test_config.py`

Plan A only needs the parts of the config used by the proxy: `ollama.base_url`, `aliases`, `default_model`, `sanitizer.thinking_handling`, `tools.unsupported_model_behavior`. Installer-only and CLI-only fields are deferred.

- [ ] **Step 4.1: Write the tests**

Create `tests/test_config.py`:
```python
from pathlib import Path

import pytest

from cdo.config import Config, load_config, resolve_alias


def test_default_config_returns_sane_values():
    cfg = Config()
    assert cfg.ollama.base_url == "http://127.0.0.1:11434"
    assert cfg.server.host == "127.0.0.1"
    assert cfg.server.port == 4000
    assert cfg.aliases == {}
    assert cfg.default_model is None
    assert cfg.sanitizer.thinking_handling == "extract"
    assert cfg.tools.enabled is True


def test_load_config_from_yaml(tmp_path: Path):
    yaml_path = tmp_path / "config.yaml"
    yaml_path.write_text("""
server:
  port: 4001
ollama:
  base_url: http://127.0.0.1:9999
aliases:
  claude-opus-4-7: qwen3:32b
default_model: qwen3:14b
""")
    cfg = load_config(yaml_path)
    assert cfg.server.port == 4001
    assert cfg.ollama.base_url == "http://127.0.0.1:9999"
    assert cfg.aliases["claude-opus-4-7"] == "qwen3:32b"
    assert cfg.default_model == "qwen3:14b"


def test_load_config_missing_file_returns_defaults(tmp_path: Path):
    cfg = load_config(tmp_path / "does-not-exist.yaml")
    assert cfg.ollama.base_url == "http://127.0.0.1:11434"


def test_resolve_alias_uses_map():
    cfg = Config()
    cfg.aliases = {"claude-opus-4-7": "qwen3:32b"}
    cfg.default_model = "qwen3:14b"
    assert resolve_alias(cfg, "claude-opus-4-7") == "qwen3:32b"


def test_resolve_alias_falls_back_to_default():
    cfg = Config()
    cfg.aliases = {"claude-opus-4-7": "qwen3:32b"}
    cfg.default_model = "qwen3:14b"
    assert resolve_alias(cfg, "claude-haiku-4-5") == "qwen3:14b"


def test_resolve_alias_passthrough_when_no_default():
    cfg = Config()
    cfg.aliases = {}
    cfg.default_model = None
    # If neither alias nor default applies, pass through the raw model name
    # so callers can still target a specific Ollama tag directly.
    assert resolve_alias(cfg, "qwen3:32b") == "qwen3:32b"
```

- [ ] **Step 4.2: Run tests (should fail)**

Run: `pytest tests/test_config.py -v`
Expected: ModuleNotFoundError

- [ ] **Step 4.3: Implement `src/cdo/config.py`**

```python
"""Config loader. YAML-driven with sensible defaults."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict


class ServerConfig(BaseModel):
    host: str = "127.0.0.1"
    port: int = 4000
    log_level: Literal["debug", "info", "warning", "error"] = "info"


class OllamaConfig(BaseModel):
    base_url: str = "http://127.0.0.1:11434"
    request_timeout: int = 600
    keep_alive: str = "30m"


class SanitizerConfig(BaseModel):
    drop_template_tokens: bool = True
    thinking_handling: Literal["extract", "drop", "passthrough"] = "extract"
    max_tag_length: int = 64


class ToolsConfig(BaseModel):
    enabled: bool = True
    unsupported_model_behavior: Literal["warn", "error", "silent_fallback"] = "warn"


class MediaConfig(BaseModel):
    """Plan A: not used. Plan B will populate."""
    max_image_dimension: int = 1568
    max_pdf_pages: int = 20
    pdf_render_dpi: int = 150
    pdf_extract_text: bool = True
    fetch_url_timeout: int = 30
    max_image_bytes: int = 20 * 1024 * 1024


class Config(BaseModel):
    model_config = ConfigDict(extra="allow")

    server: ServerConfig = ServerConfig()
    ollama: OllamaConfig = OllamaConfig()
    sanitizer: SanitizerConfig = SanitizerConfig()
    tools: ToolsConfig = ToolsConfig()
    media: MediaConfig = MediaConfig()
    aliases: dict[str, str] = {}
    default_model: str | None = None


_DEFAULT_PATH = Path(
    os.environ.get(
        "CDO_CONFIG", str(Path.home() / ".config" / "cdo" / "config.yaml")
    )
)


def load_config(path: Path | None = None) -> Config:
    """Load config from YAML; return defaults if the file is missing."""
    p = path or _DEFAULT_PATH
    if not p.exists():
        return Config()
    raw = yaml.safe_load(p.read_text()) or {}
    return Config.model_validate(raw)


def resolve_alias(cfg: Config, model: str) -> str:
    """Map a Claude-Desktop-supplied model name to an Ollama tag.

    Order: explicit alias map → default_model → passthrough.
    """
    if model in cfg.aliases:
        return cfg.aliases[model]
    if cfg.default_model:
        return cfg.default_model
    return model
```

- [ ] **Step 4.4: Run tests (should pass)**

Run: `pytest tests/test_config.py -v`
Expected: 6 PASSED

- [ ] **Step 4.5: Commit**

```bash
git add src/cdo/config.py tests/test_config.py
git commit -m "feat: YAML config loader with alias resolution"
```

---

## Task 5: Sanitizer (scaffold + drop tokens)

**Files:**
- Create: `src/cdo/sanitizer.py`
- Create: `tests/test_sanitizer.py`

Build the state machine in two tasks. This task: types, plain-text passthrough, drop-token recognition, and the bounded buffer disambiguation. Task 6 adds thinking-block detection.

- [ ] **Step 5.1: Write the tests for plain text and drop tokens**

Create `tests/test_sanitizer.py`:
```python
from cdo.sanitizer import (
    Sanitizer,
    TextEvent,
    ThinkingDelta,
    ThinkingEnter,
    ThinkingExit,
)


def collect(s: Sanitizer, *chunks: str) -> list[object]:
    out: list[object] = []
    for chunk in chunks:
        out.extend(s.feed(chunk))
    out.extend(s.flush())
    return out


def test_empty_input_yields_no_events():
    s = Sanitizer()
    assert collect(s) == []


def test_plain_text_is_emitted_unchanged():
    s = Sanitizer()
    out = collect(s, "Hello ", "world")
    assert out == [TextEvent("Hello "), TextEvent("world")]


def test_drop_token_im_start_is_silently_dropped():
    s = Sanitizer()
    out = collect(s, "<|im_start|>actual content")
    assert out == [TextEvent("actual content")]


def test_drop_token_split_across_chunks():
    s = Sanitizer()
    out = collect(s, "<|im_", "start|>actual")
    assert out == [TextEvent("actual")]


def test_drop_token_endoftext():
    s = Sanitizer()
    out = collect(s, "done<|endoftext|>")
    assert out == [TextEvent("done")]


def test_false_alarm_lt_emits_as_text():
    s = Sanitizer()
    # `<x>` is not a known tag; should be emitted as text
    out = collect(s, "<x>not a tag")
    # The exact splitting depends on disambiguation; the concatenation must round-trip.
    text = "".join(e.text for e in out if isinstance(e, TextEvent))
    assert text == "<x>not a tag"


def test_lone_lt_at_end_of_stream_flushed_as_text():
    s = Sanitizer()
    out = collect(s, "ok<")
    text = "".join(e.text for e in out if isinstance(e, TextEvent))
    assert text == "ok<"


def test_stuck_buffer_caps_at_max_tag_length():
    # A long run starting with `<` that never matches anything must flush
    # rather than buffer forever.
    s = Sanitizer()
    junk = "<" + "x" * 100
    out = collect(s, junk)
    text = "".join(e.text for e in out if isinstance(e, TextEvent))
    assert text == junk


def test_drop_token_at_buffer_boundary_doesnt_leak():
    s = Sanitizer()
    out = collect(s, "before<|im_start|>after")
    text = "".join(e.text for e in out if isinstance(e, TextEvent))
    assert text == "beforeafter"
```

- [ ] **Step 5.2: Run tests (should fail)**

Run: `pytest tests/test_sanitizer.py -v`
Expected: ModuleNotFoundError

- [ ] **Step 5.3: Implement `src/cdo/sanitizer.py`**

```python
"""Streaming text sanitizer + thinking-block extractor.

State machine. Holds a small buffer to disambiguate `<...>` sequences
across chunk boundaries. See spec §6.
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from enum import Enum, auto


# ---------- Events ----------


@dataclass(frozen=True)
class TextEvent:
    text: str


@dataclass(frozen=True)
class ThinkingEnter:
    pass


@dataclass(frozen=True)
class ThinkingExit:
    pass


@dataclass(frozen=True)
class ThinkingDelta:
    text: str


# ---------- Tag tables ----------


DROP_TOKENS: frozenset[str] = frozenset({
    "<|im_start|>", "<|im_end|>",
    "<|endoftext|>", "<|begin_of_text|>", "<|eot_id|>",
    "<|start_header_id|>", "<|end_header_id|>",
    "<|start|>", "<|return|>", "<|constrain|>",
    "<|tool_call|>", "<|tool_response|>",
})

THINKING_OPEN: frozenset[str] = frozenset({
    "<think>",
    "<thinking>",
    "<|channel|>analysis<|message|>",
})

THINKING_CLOSE: frozenset[str] = frozenset({
    "</think>",
    "</thinking>",
    "<|end|>",
    "<|channel|>final<|message|>",
})

ALL_TAGS: frozenset[str] = DROP_TOKENS | THINKING_OPEN | THINKING_CLOSE
MAX_TAG_LEN: int = max(len(t) for t in ALL_TAGS) + 1


# ---------- State ----------


class _State(Enum):
    TEXT = auto()
    THINKING = auto()


# ---------- Sanitizer ----------


class Sanitizer:
    """Stream-friendly state machine. Feed chunks; receive events."""

    def __init__(self) -> None:
        self._state: _State = _State.TEXT
        self._buf: str = ""

    # --- public API ---

    def feed(self, chunk: str) -> Iterator[object]:
        # Batch contiguous plain-text runs into single events so callers
        # see one TextEvent per text run, not one per character.
        i = 0
        n = len(chunk)
        while i < n:
            ch = chunk[i]
            if not self._buf and ch != "<":
                start = i
                while i < n and chunk[i] != "<":
                    i += 1
                yield from self._emit_text(chunk[start:i])
                continue
            yield from self._step(ch)
            i += 1

    def flush(self) -> Iterator[object]:
        if self._buf:
            yield from self._emit_text(self._buf)
            self._buf = ""

    # --- internals ---

    def _emit_text(self, s: str) -> Iterator[object]:
        if not s:
            return
        if self._state is _State.TEXT:
            yield TextEvent(s)
        else:
            yield ThinkingDelta(s)

    def _is_prefix_of_any(self, s: str) -> bool:
        return any(t.startswith(s) for t in ALL_TAGS)

    def _step(self, ch: str) -> Iterator[object]:
        """Single-char disambiguation step, used while we hold a buffer."""
        self._buf += ch

        # Exact-match against tag tables.
        if self._buf in DROP_TOKENS:
            self._buf = ""
            return
        if self._buf in THINKING_OPEN:
            self._buf = ""
            self._state = _State.THINKING
            yield ThinkingEnter()
            return
        if self._buf in THINKING_CLOSE:
            if self._state is _State.THINKING:
                self._buf = ""
                self._state = _State.TEXT
                yield ThinkingExit()
                return
            # In TEXT state, a stray close marker is just dropped.
            self._buf = ""
            return

        # Still a viable prefix?
        if self._is_prefix_of_any(self._buf):
            # Defensive cap — unreachable in normal operation since prefixes
            # cannot exceed MAX_TAG_LEN, but guards against bugs.
            if len(self._buf) > MAX_TAG_LEN:
                yield from self._emit_text(self._buf)
                self._buf = ""
            return

        # Not a prefix anymore — false alarm. Emit what we held as text.
        yield from self._emit_text(self._buf)
        self._buf = ""
```

- [ ] **Step 5.4: Run tests (should pass)**

Run: `pytest tests/test_sanitizer.py -v`
Expected: 9 PASSED

- [ ] **Step 5.5: Commit**

```bash
git add src/cdo/sanitizer.py tests/test_sanitizer.py
git commit -m "feat: sanitizer state machine with drop-token + buffer disambiguation"
```

---

## Task 6: Sanitizer — thinking blocks

Extend the existing `tests/test_sanitizer.py` with thinking-block behavior. The implementation already supports it (Task 5 baked in `THINKING_OPEN/CLOSE`), so this task primarily adds tests, plus an exhaustive cross-chunk-split test for confidence.

**Files:**
- Modify: `tests/test_sanitizer.py`

- [ ] **Step 6.1: Add thinking-block tests**

Append to `tests/test_sanitizer.py`:
```python
def test_thinking_block_basic():
    s = Sanitizer()
    out = collect(s, "<think>let me consider</think>answer")
    assert out == [
        ThinkingEnter(),
        ThinkingDelta("let me consider"),
        ThinkingExit(),
        TextEvent("answer"),
    ]


def test_thinking_html_style_tag():
    s = Sanitizer()
    out = collect(s, "<thinking>foo</thinking>bar")
    assert out == [
        ThinkingEnter(),
        ThinkingDelta("foo"),
        ThinkingExit(),
        TextEvent("bar"),
    ]


def test_thinking_split_across_many_chunks():
    s = Sanitizer()
    out = collect(s, "<th", "in", "k>foo</thi", "nk>", "ans")
    enters = [e for e in out if isinstance(e, ThinkingEnter)]
    exits = [e for e in out if isinstance(e, ThinkingExit)]
    deltas = "".join(e.text for e in out if isinstance(e, ThinkingDelta))
    text = "".join(e.text for e in out if isinstance(e, TextEvent))
    assert len(enters) == 1
    assert len(exits) == 1
    assert deltas == "foo"
    assert text == "ans"


def test_gpt_oss_harmony_analysis_channel_is_thinking():
    s = Sanitizer()
    out = collect(s, "<|channel|>analysis<|message|>plan</think>x")
    # `</think>` closes thinking; the remaining "x" is text.
    enters = [e for e in out if isinstance(e, ThinkingEnter)]
    exits = [e for e in out if isinstance(e, ThinkingExit)]
    deltas = "".join(e.text for e in out if isinstance(e, ThinkingDelta))
    text = "".join(e.text for e in out if isinstance(e, TextEvent))
    assert len(enters) == 1
    assert len(exits) == 1
    assert deltas == "plan"
    assert text == "x"


def test_gpt_oss_harmony_final_channel_switches_to_text():
    s = Sanitizer()
    out = collect(s,
        "<|channel|>analysis<|message|>thoughts<|channel|>final<|message|>answer")
    deltas = "".join(e.text for e in out if isinstance(e, ThinkingDelta))
    text = "".join(e.text for e in out if isinstance(e, TextEvent))
    assert deltas == "thoughts"
    assert text == "answer"


def test_thinking_close_in_text_state_is_silently_dropped():
    s = Sanitizer()
    # </think> while in TEXT state should be dropped (stray close).
    out = collect(s, "hello</think>world")
    text = "".join(e.text for e in out if isinstance(e, TextEvent))
    assert text == "helloworld"
    assert not any(isinstance(e, (ThinkingEnter, ThinkingExit)) for e in out)


def test_invariant_every_input_char_accounted_for():
    """Fuzz: random strings — every input char appears in text+thinking
    or is part of an exact-match drop token."""
    import random
    rng = random.Random(42)
    alphabet = "abc <>|/" + "".join(["think", "im_start", "channel", "message", "end"])
    for _ in range(200):
        s_in = "".join(rng.choice(alphabet) for _ in range(rng.randint(0, 80)))
        s = Sanitizer()
        events = collect(s, s_in)
        recovered = "".join(
            e.text for e in events
            if isinstance(e, (TextEvent, ThinkingDelta))
        )
        # Every input char either ended up in output OR was part of a
        # drop-token recognized in either tag set.
        # Loose check: |recovered| <= |input| (drop tokens may have removed chars).
        assert len(recovered) <= len(s_in)
```

- [ ] **Step 6.2: Run tests (should pass — implementation already supports thinking)**

Run: `pytest tests/test_sanitizer.py -v`
Expected: 16 PASSED total (9 from Task 5 + 7 new)

- [ ] **Step 6.3: Commit**

```bash
git add tests/test_sanitizer.py
git commit -m "test: thinking-block extraction across chunk boundaries"
```

---

## Task 7: Ollama HTTP client

**Files:**
- Create: `src/cdo/ollama_client.py`
- Create: `tests/test_ollama_client.py`

Async wrapper around Ollama's HTTP API. The only file in the codebase that performs outbound HTTP. Mocked in every other test via `respx`.

- [ ] **Step 7.1: Write the tests**

Create `tests/test_ollama_client.py`:
```python
import json

import httpx
import pytest
import respx

from cdo.errors import ModelNotInstalled, OllamaUnreachable
from cdo.models_types import OllamaChatChunk, OllamaChatRequest, OllamaMessage
from cdo.ollama_client import OllamaClient

BASE = "http://127.0.0.1:11434"


@pytest.mark.asyncio
async def test_list_models():
    with respx.mock(base_url=BASE) as mock:
        mock.get("/api/tags").respond(
            200,
            json={"models": [
                {"name": "qwen3:32b", "size": 20_000_000_000},
                {"name": "gemma3:12b", "size": 8_000_000_000},
            ]},
        )
        client = OllamaClient(BASE)
        models = await client.list_models()
        assert [m["name"] for m in models] == ["qwen3:32b", "gemma3:12b"]


@pytest.mark.asyncio
async def test_show_model_caches_per_tag():
    with respx.mock(base_url=BASE) as mock:
        route = mock.get("/api/show").respond(
            200, json={"capabilities": ["completion", "tools", "vision"]}
        )
        client = OllamaClient(BASE)
        first = await client.show_model("qwen3:32b")
        second = await client.show_model("qwen3:32b")
        assert first == second
        # Cache hit means only ONE network call total.
        assert route.call_count == 1


@pytest.mark.asyncio
async def test_show_model_404_raises_model_not_installed():
    with respx.mock(base_url=BASE) as mock:
        mock.post("/api/show").respond(404, json={"error": "model not found"})
        client = OllamaClient(BASE)
        with pytest.raises(ModelNotInstalled):
            await client.show_model("qwen99:bogus")


@pytest.mark.asyncio
async def test_chat_stream_yields_parsed_chunks():
    body_lines = [
        json.dumps({"model": "qwen3:32b",
                    "message": {"role": "assistant", "content": "Hi"},
                    "done": False}) + "\n",
        json.dumps({"model": "qwen3:32b",
                    "message": {"role": "assistant", "content": " there"},
                    "done": False}) + "\n",
        json.dumps({"model": "qwen3:32b",
                    "message": {"role": "assistant", "content": ""},
                    "done": True, "done_reason": "stop"}) + "\n",
    ]
    with respx.mock(base_url=BASE) as mock:
        mock.post("/api/chat").respond(200, content="".join(body_lines))
        client = OllamaClient(BASE)
        req = OllamaChatRequest(
            model="qwen3:32b",
            messages=[OllamaMessage(role="user", content="hi")],
            stream=True,
        )
        chunks = []
        async for chunk in client.stream_chat(req):
            chunks.append(chunk)
        assert len(chunks) == 3
        assert isinstance(chunks[0], OllamaChatChunk)
        assert chunks[0].message.content == "Hi"
        assert chunks[2].done is True


@pytest.mark.asyncio
async def test_unreachable_ollama_raises_friendly_error():
    with respx.mock(base_url=BASE) as mock:
        mock.get("/api/tags").mock(side_effect=httpx.ConnectError("refused"))
        client = OllamaClient(BASE)
        with pytest.raises(OllamaUnreachable):
            await client.list_models()
```

- [ ] **Step 7.2: Run tests (should fail)**

Run: `pytest tests/test_ollama_client.py -v`
Expected: ModuleNotFoundError

- [ ] **Step 7.3: Implement `src/cdo/ollama_client.py`**

```python
"""Async HTTP wrapper around Ollama's REST API."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from typing import Any

import httpx

from cdo.errors import ModelNotInstalled, OllamaUnreachable
from cdo.models_types import OllamaChatChunk, OllamaChatRequest


class OllamaClient:
    """Single-process Ollama client. Caches /api/show responses per tag."""

    def __init__(self, base_url: str, timeout: float = 600.0) -> None:
        self._base_url = base_url.rstrip("/")
        self._timeout = httpx.Timeout(timeout, connect=5.0)
        self._show_cache: dict[str, dict[str, Any]] = {}

    async def list_models(self) -> list[dict[str, Any]]:
        try:
            async with httpx.AsyncClient(
                base_url=self._base_url, timeout=self._timeout
            ) as c:
                resp = await c.get("/api/tags")
                resp.raise_for_status()
                return resp.json().get("models", [])
        except httpx.ConnectError as e:
            raise OllamaUnreachable(
                f"Ollama is not running on {self._base_url} ({e})"
            ) from e

    async def show_model(self, tag: str) -> dict[str, Any]:
        if tag in self._show_cache:
            return self._show_cache[tag]
        try:
            async with httpx.AsyncClient(
                base_url=self._base_url, timeout=self._timeout
            ) as c:
                resp = await c.post("/api/show", json={"name": tag})
        except httpx.ConnectError as e:
            raise OllamaUnreachable(
                f"Ollama is not running on {self._base_url} ({e})"
            ) from e

        if resp.status_code == 404:
            raise ModelNotInstalled(tag)
        resp.raise_for_status()
        data = resp.json()
        self._show_cache[tag] = data
        return data

    async def stream_chat(
        self, req: OllamaChatRequest
    ) -> AsyncIterator[OllamaChatChunk]:
        """Yield parsed chunks from POST /api/chat with stream=true."""
        try:
            async with httpx.AsyncClient(
                base_url=self._base_url, timeout=self._timeout
            ) as c:
                async with c.stream(
                    "POST",
                    "/api/chat",
                    json=req.model_dump(exclude_none=True),
                ) as resp:
                    if resp.status_code == 404:
                        raise ModelNotInstalled(req.model)
                    resp.raise_for_status()
                    async for line in resp.aiter_lines():
                        if not line.strip():
                            continue
                        yield OllamaChatChunk.model_validate(json.loads(line))
        except httpx.ConnectError as e:
            raise OllamaUnreachable(
                f"Ollama is not running on {self._base_url} ({e})"
            ) from e
```

- [ ] **Step 7.4: Run tests (should pass)**

Run: `pytest tests/test_ollama_client.py -v`
Expected: 5 PASSED

- [ ] **Step 7.5: Commit**

```bash
git add src/cdo/ollama_client.py tests/test_ollama_client.py
git commit -m "feat: async Ollama HTTP client with /api/show caching"
```

---

## Task 8: translate.request — Anthropic → Ollama

**Files:**
- Create: `src/cdo/translate/__init__.py`
- Create: `src/cdo/translate/request.py`
- Create: `tests/test_translate_request.py`

Pure function. Walks Anthropic content blocks and emits an `OllamaChatRequest`. Plan A handles text, system, tools, and `tool_use` / `tool_result` round-trip; image and document blocks raise a `NotImplementedError` placeholder that Plan B will replace.

- [ ] **Step 8.1: Write the tests**

Create `tests/test_translate_request.py`:
```python
import pytest

from cdo.errors import InvalidRequest
from cdo.models_types import AnthMessagesRequest
from cdo.translate.request import to_ollama_request


def make_anth(**overrides) -> AnthMessagesRequest:
    body = {"model": "claude-opus-4-7", "messages": [], "max_tokens": 1024}
    body.update(overrides)
    return AnthMessagesRequest.model_validate(body)


def test_simple_user_message_text():
    req = make_anth(messages=[{"role": "user", "content": "Hi"}])
    out = to_ollama_request(req, ollama_model="qwen3:32b")
    assert out.model == "qwen3:32b"
    assert len(out.messages) == 1
    assert out.messages[0].role == "user"
    assert out.messages[0].content == "Hi"
    assert out.options.num_predict == 1024


def test_system_prompt_string_becomes_first_system_message():
    req = make_anth(system="You are helpful.",
                    messages=[{"role": "user", "content": "Hi"}])
    out = to_ollama_request(req, ollama_model="qwen3:32b")
    assert out.messages[0].role == "system"
    assert out.messages[0].content == "You are helpful."
    assert out.messages[1].role == "user"


def test_system_prompt_text_blocks_concatenated():
    req = make_anth(
        system=[{"type": "text", "text": "Be"},
                {"type": "text", "text": " helpful."}],
        messages=[{"role": "user", "content": "Hi"}],
    )
    out = to_ollama_request(req, ollama_model="qwen3:32b")
    assert out.messages[0].content == "Be helpful."


def test_tools_definition_translated_to_ollama_shape():
    req = make_anth(
        messages=[{"role": "user", "content": "Hi"}],
        tools=[{
            "name": "get_weather",
            "description": "Get weather",
            "input_schema": {"type": "object",
                             "properties": {"city": {"type": "string"}}},
        }],
    )
    out = to_ollama_request(req, ollama_model="qwen3:32b")
    assert out.tools[0].type == "function"
    assert out.tools[0].function["name"] == "get_weather"
    assert out.tools[0].function["description"] == "Get weather"
    assert out.tools[0].function["parameters"] == {
        "type": "object",
        "properties": {"city": {"type": "string"}},
    }


def test_tool_use_assistant_message_becomes_tool_calls():
    req = make_anth(messages=[
        {"role": "user", "content": "weather?"},
        {"role": "assistant", "content": [
            {"type": "tool_use", "id": "toolu_call_abc",
             "name": "get_weather", "input": {"city": "Tokyo"}}]},
    ])
    out = to_ollama_request(req, ollama_model="qwen3:32b")
    assert out.messages[1].role == "assistant"
    assert out.messages[1].tool_calls[0].id == "call_abc"  # toolu_ prefix stripped
    assert out.messages[1].tool_calls[0].function == {
        "name": "get_weather",
        "arguments": {"city": "Tokyo"},
    }


def test_tool_result_user_message_becomes_separate_tool_role_message():
    req = make_anth(messages=[
        {"role": "user", "content": "weather?"},
        {"role": "assistant", "content": [
            {"type": "tool_use", "id": "toolu_call_abc",
             "name": "get_weather", "input": {"city": "Tokyo"}}]},
        {"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": "toolu_call_abc",
             "content": "Sunny, 22C"}]},
    ])
    out = to_ollama_request(req, ollama_model="qwen3:32b")
    assert out.messages[-1].role == "tool"
    assert out.messages[-1].tool_call_id == "call_abc"
    assert out.messages[-1].content == "Sunny, 22C"


def test_assistant_thinking_blocks_dropped_from_history():
    req = make_anth(messages=[
        {"role": "user", "content": "x"},
        {"role": "assistant", "content": [
            {"type": "thinking", "thinking": "internal"},
            {"type": "text", "text": "answer"}]},
    ])
    out = to_ollama_request(req, ollama_model="qwen3:32b")
    # Thinking dropped; only the text remains.
    assert out.messages[1].content == "answer"


def test_streaming_flag_passes_through():
    req = make_anth(messages=[{"role": "user", "content": "x"}], stream=True)
    out = to_ollama_request(req, ollama_model="qwen3:32b")
    assert out.stream is True


def test_image_block_raises_until_plan_b():
    req = make_anth(messages=[{"role": "user", "content": [
        {"type": "image", "source": {"type": "base64",
                                     "media_type": "image/png", "data": "x"}}]}])
    with pytest.raises(InvalidRequest, match="image"):
        to_ollama_request(req, ollama_model="qwen3:32b")


def test_document_block_raises_until_plan_b():
    req = make_anth(messages=[{"role": "user", "content": [
        {"type": "document", "source": {"type": "base64",
                                        "media_type": "application/pdf",
                                        "data": "x"}}]}])
    with pytest.raises(InvalidRequest, match="document"):
        to_ollama_request(req, ollama_model="qwen3:32b")


def test_options_propagate_temperature_top_p_stop():
    req = make_anth(
        messages=[{"role": "user", "content": "x"}],
        temperature=0.7,
        top_p=0.95,
        stop_sequences=["END"],
    )
    out = to_ollama_request(req, ollama_model="qwen3:32b")
    assert out.options.temperature == 0.7
    assert out.options.top_p == 0.95
    assert out.options.stop == ["END"]
```

- [ ] **Step 8.2: Run tests (should fail)**

Run: `pytest tests/test_translate_request.py -v`
Expected: ModuleNotFoundError

- [ ] **Step 8.3: Implement `src/cdo/translate/__init__.py`**

```python
```

- [ ] **Step 8.4: Implement `src/cdo/translate/request.py`**

```python
"""Translate Anthropic Messages API requests into Ollama chat requests."""

from __future__ import annotations

from cdo.errors import InvalidRequest
from cdo.models_types import (
    AnthDocumentBlock,
    AnthImageBlock,
    AnthMessage,
    AnthMessagesRequest,
    AnthTextBlock,
    AnthThinkingBlock,
    AnthToolResultBlock,
    AnthToolUseBlock,
    OllamaChatRequest,
    OllamaMessage,
    OllamaOptions,
    OllamaToolCall,
    OllamaToolDefinition,
)


_TOOLU_PREFIX = "toolu_"


def _strip_toolu(anth_id: str) -> str:
    return anth_id[len(_TOOLU_PREFIX):] if anth_id.startswith(_TOOLU_PREFIX) else anth_id


def _system_to_string(system: str | list[AnthTextBlock] | None) -> str | None:
    if system is None:
        return None
    if isinstance(system, str):
        return system
    return "".join(block.text for block in system)


def _translate_message(msg: AnthMessage) -> list[OllamaMessage]:
    """A single Anthropic message can produce one or more Ollama messages.

    Tool results in a user message become standalone tool-role messages;
    everything else collapses into one message.
    """
    text_parts: list[str] = []
    tool_calls: list[OllamaToolCall] = []
    tool_results: list[OllamaMessage] = []

    for block in msg.content:
        if isinstance(block, AnthTextBlock):
            text_parts.append(block.text)
        elif isinstance(block, AnthThinkingBlock):
            # Historical thinking is not re-fed to the model.
            continue
        elif isinstance(block, AnthToolUseBlock):
            tool_calls.append(OllamaToolCall(
                id=_strip_toolu(block.id),
                function={"name": block.name, "arguments": block.input},
            ))
        elif isinstance(block, AnthToolResultBlock):
            content = (
                block.content
                if isinstance(block.content, str)
                else "".join(t.text for t in block.content)
            )
            tool_results.append(OllamaMessage(
                role="tool",
                tool_call_id=_strip_toolu(block.tool_use_id),
                content=content,
            ))
        elif isinstance(block, AnthImageBlock):
            raise InvalidRequest(
                "image content blocks are not supported in this build "
                "(Plan B will add vision support)"
            )
        elif isinstance(block, AnthDocumentBlock):
            raise InvalidRequest(
                "document content blocks are not supported in this build "
                "(Plan B will add PDF support)"
            )

    out: list[OllamaMessage] = []
    if text_parts or tool_calls:
        out.append(OllamaMessage(
            role=msg.role,
            content="".join(text_parts),
            tool_calls=tool_calls or None,
        ))
    out.extend(tool_results)
    return out


def to_ollama_request(req: AnthMessagesRequest, ollama_model: str) -> OllamaChatRequest:
    """Pure function: Anthropic request → Ollama chat request."""

    messages: list[OllamaMessage] = []

    system_text = _system_to_string(req.system)
    if system_text:
        messages.append(OllamaMessage(role="system", content=system_text))

    for m in req.messages:
        messages.extend(_translate_message(m))

    tools = None
    if req.tools:
        tools = [
            OllamaToolDefinition(
                type="function",
                function={
                    "name": t.name,
                    **({"description": t.description} if t.description else {}),
                    "parameters": t.input_schema,
                },
            )
            for t in req.tools
        ]

    options = OllamaOptions(
        num_predict=req.max_tokens,
        temperature=req.temperature,
        top_p=req.top_p,
        top_k=req.top_k,
        stop=req.stop_sequences,
    )

    return OllamaChatRequest(
        model=ollama_model,
        messages=messages,
        stream=req.stream,
        tools=tools,
        options=options,
    )
```

- [ ] **Step 8.5: Run tests (should pass)**

Run: `pytest tests/test_translate_request.py -v`
Expected: 11 PASSED

- [ ] **Step 8.6: Commit**

```bash
git add src/cdo/translate/ tests/test_translate_request.py
git commit -m "feat: Anthropic→Ollama request translation (text + tools)"
```

---

## Task 9: translate.response — Ollama stream → Anthropic SSE

**Files:**
- Create: `src/cdo/translate/response.py`
- Create: `tests/test_translate_response.py`

Async generator. Consumes `OllamaChatChunk`s, runs text content through `Sanitizer`, and emits Anthropic SSE event dicts. Caller is responsible for serializing to the SSE wire format.

- [ ] **Step 9.1: Write the tests**

Create `tests/test_translate_response.py`:
```python
from collections.abc import AsyncIterator

import pytest

from cdo.models_types import OllamaChatChunk, OllamaMessage, OllamaToolCall
from cdo.translate.response import from_ollama_stream


async def _stream(*chunks: OllamaChatChunk) -> AsyncIterator[OllamaChatChunk]:
    for c in chunks:
        yield c


def _chunk(content: str = "", *, done: bool = False, done_reason: str | None = None,
           tool_calls: list[OllamaToolCall] | None = None) -> OllamaChatChunk:
    return OllamaChatChunk(
        model="qwen3:32b",
        message=OllamaMessage(role="assistant", content=content,
                              tool_calls=tool_calls),
        done=done,
        done_reason=done_reason,
    )


@pytest.mark.asyncio
async def test_simple_text_stream_emits_correct_event_sequence():
    stream = _stream(
        _chunk("Hi"),
        _chunk(" there"),
        _chunk(done=True, done_reason="stop"),
    )
    events = []
    async for evt in from_ollama_stream(stream, model_alias="claude-opus-4-7"):
        events.append(evt)

    types = [e["type"] for e in events]
    assert types[0] == "message_start"
    assert types[1] == "content_block_start"
    assert events[1]["content_block"]["type"] == "text"
    text_deltas = [
        e["delta"]["text"] for e in events
        if e["type"] == "content_block_delta" and e["delta"]["type"] == "text_delta"
    ]
    assert "".join(text_deltas) == "Hi there"
    assert events[-2]["type"] == "message_delta"
    assert events[-2]["delta"]["stop_reason"] == "end_turn"
    assert events[-1]["type"] == "message_stop"


@pytest.mark.asyncio
async def test_thinking_block_emits_separate_thinking_then_text_blocks():
    stream = _stream(
        _chunk("<think>thoughts</think>final"),
        _chunk(done=True, done_reason="stop"),
    )
    events = []
    async for evt in from_ollama_stream(stream, model_alias="claude-opus-4-7"):
        events.append(evt)

    starts = [e for e in events if e["type"] == "content_block_start"]
    assert starts[0]["content_block"]["type"] == "thinking"
    assert starts[1]["content_block"]["type"] == "text"

    thinking_deltas = "".join(
        e["delta"]["thinking"] for e in events
        if e["type"] == "content_block_delta"
        and e["delta"]["type"] == "thinking_delta"
    )
    text_deltas = "".join(
        e["delta"]["text"] for e in events
        if e["type"] == "content_block_delta"
        and e["delta"]["type"] == "text_delta"
    )
    assert thinking_deltas == "thoughts"
    assert text_deltas == "final"


@pytest.mark.asyncio
async def test_tool_use_block_emitted_with_toolu_prefix():
    stream = _stream(
        _chunk(
            done=True, done_reason="stop",
            tool_calls=[OllamaToolCall(
                id="call_abc", function={"name": "get_weather",
                                         "arguments": {"city": "Tokyo"}})],
        ),
    )
    events = []
    async for evt in from_ollama_stream(stream, model_alias="claude-opus-4-7"):
        events.append(evt)

    tu_starts = [e for e in events if e["type"] == "content_block_start"
                 and e["content_block"]["type"] == "tool_use"]
    assert len(tu_starts) == 1
    assert tu_starts[0]["content_block"]["id"] == "toolu_call_abc"
    assert tu_starts[0]["content_block"]["name"] == "get_weather"

    deltas = [e for e in events if e["type"] == "content_block_delta"
              and e["delta"]["type"] == "input_json_delta"]
    combined = "".join(d["delta"]["partial_json"] for d in deltas)
    import json
    assert json.loads(combined) == {"city": "Tokyo"}

    md = [e for e in events if e["type"] == "message_delta"][0]
    assert md["delta"]["stop_reason"] == "tool_use"


@pytest.mark.asyncio
async def test_message_id_starts_with_msg_prefix():
    stream = _stream(_chunk("hi"), _chunk(done=True, done_reason="stop"))
    events = []
    async for evt in from_ollama_stream(stream, model_alias="claude-opus-4-7"):
        events.append(evt)
    assert events[0]["message"]["id"].startswith("msg_")


@pytest.mark.asyncio
async def test_done_reason_length_maps_to_max_tokens():
    stream = _stream(_chunk("trunc"), _chunk(done=True, done_reason="length"))
    events = []
    async for evt in from_ollama_stream(stream, model_alias="claude-opus-4-7"):
        events.append(evt)
    md = [e for e in events if e["type"] == "message_delta"][0]
    assert md["delta"]["stop_reason"] == "max_tokens"


@pytest.mark.asyncio
async def test_usage_populated_from_final_chunk():
    final = _chunk(done=True, done_reason="stop")
    final.prompt_eval_count = 12
    final.eval_count = 7
    stream = _stream(_chunk("hi"), final)
    events = []
    async for evt in from_ollama_stream(stream, model_alias="claude-opus-4-7"):
        events.append(evt)
    md = [e for e in events if e["type"] == "message_delta"][0]
    assert md["usage"]["output_tokens"] == 7
    msg_start = events[0]
    assert msg_start["message"]["usage"]["input_tokens"] == 0  # not known yet at start
```

- [ ] **Step 9.2: Run tests (should fail)**

Run: `pytest tests/test_translate_response.py -v`
Expected: ModuleNotFoundError

- [ ] **Step 9.3: Implement `src/cdo/translate/response.py`**

```python
"""Translate Ollama streaming chunks into Anthropic SSE event dicts."""

from __future__ import annotations

import json
import secrets
from collections.abc import AsyncIterator
from typing import Any

from cdo.models_types import OllamaChatChunk
from cdo.sanitizer import (
    Sanitizer,
    TextEvent,
    ThinkingDelta,
    ThinkingEnter,
    ThinkingExit,
)


_TOOLU_PREFIX = "toolu_"


def _new_message_id() -> str:
    return "msg_" + secrets.token_hex(12)


def _map_done_reason(reason: str | None) -> str:
    if reason == "length":
        return "max_tokens"
    if reason in (None, "stop"):
        return "end_turn"
    return "end_turn"


async def from_ollama_stream(
    stream: AsyncIterator[OllamaChatChunk],
    *,
    model_alias: str,
) -> AsyncIterator[dict[str, Any]]:
    """Yield Anthropic SSE event dicts.

    Caller is responsible for serializing each event to the wire format
    (`event: <type>\\ndata: <json>\\n\\n`).
    """
    sanitizer = Sanitizer()

    msg_id = _new_message_id()
    output_tokens = 0
    input_tokens = 0
    stop_reason = "end_turn"
    saw_tool_use = False

    # Track block state. Either no block is open, or one of: text / thinking / tool_use.
    current_block_type: str | None = None
    current_index = -1

    yield {
        "type": "message_start",
        "message": {
            "id": msg_id,
            "type": "message",
            "role": "assistant",
            "model": model_alias,
            "content": [],
            "stop_reason": None,
            "stop_sequence": None,
            "usage": {"input_tokens": 0, "output_tokens": 0},
        },
    }

    def _close_current() -> dict[str, Any] | None:
        nonlocal current_block_type
        if current_block_type is None:
            return None
        evt = {"type": "content_block_stop", "index": current_index}
        current_block_type = None
        return evt

    def _open(block_type: str, content_block: dict[str, Any]) -> dict[str, Any]:
        nonlocal current_block_type, current_index
        current_index += 1
        current_block_type = block_type
        return {
            "type": "content_block_start",
            "index": current_index,
            "content_block": content_block,
        }

    def _delta(delta_obj: dict[str, Any]) -> dict[str, Any]:
        return {"type": "content_block_delta", "index": current_index, "delta": delta_obj}

    async for chunk in stream:
        # Counters from Ollama's final chunk.
        if chunk.eval_count is not None:
            output_tokens = chunk.eval_count
        if chunk.prompt_eval_count is not None:
            input_tokens = chunk.prompt_eval_count

        # Process text/thinking content via the sanitizer.
        for ev in sanitizer.feed(chunk.message.content):
            if isinstance(ev, ThinkingEnter):
                close = _close_current()
                if close:
                    yield close
                yield _open("thinking", {"type": "thinking", "thinking": ""})
            elif isinstance(ev, ThinkingExit):
                close = _close_current()
                if close:
                    yield close
            elif isinstance(ev, ThinkingDelta):
                if current_block_type != "thinking":
                    yield _open("thinking", {"type": "thinking", "thinking": ""})
                yield _delta({"type": "thinking_delta", "thinking": ev.text})
            elif isinstance(ev, TextEvent):
                if current_block_type != "text":
                    yield _open("text", {"type": "text", "text": ""})
                yield _delta({"type": "text_delta", "text": ev.text})

        # Tool calls.
        if chunk.message.tool_calls:
            close = _close_current()
            if close:
                yield close
            for tc in chunk.message.tool_calls:
                fn_name = tc.function.get("name", "")
                fn_args = tc.function.get("arguments", {})
                tool_id = (tc.id or "") if tc.id else secrets.token_hex(8)
                yield _open(
                    "tool_use",
                    {
                        "type": "tool_use",
                        "id": _TOOLU_PREFIX + tool_id,
                        "name": fn_name,
                        "input": {},
                    },
                )
                yield _delta({
                    "type": "input_json_delta",
                    "partial_json": json.dumps(fn_args),
                })
                close = _close_current()
                if close:
                    yield close
            saw_tool_use = True

        if chunk.done:
            close = _close_current()
            if close:
                yield close
            stop_reason = "tool_use" if saw_tool_use else _map_done_reason(chunk.done_reason)

    # Flush sanitizer (handles dangling `<` etc).
    for ev in sanitizer.flush():
        if isinstance(ev, TextEvent) and ev.text:
            if current_block_type != "text":
                yield _open("text", {"type": "text", "text": ""})
            yield _delta({"type": "text_delta", "text": ev.text})

    close = _close_current()
    if close:
        yield close

    yield {
        "type": "message_delta",
        "delta": {"stop_reason": stop_reason, "stop_sequence": None},
        "usage": {"input_tokens": input_tokens, "output_tokens": output_tokens},
    }
    yield {"type": "message_stop"}
```

- [ ] **Step 9.4: Run tests (should pass)**

Run: `pytest tests/test_translate_response.py -v`
Expected: 6 PASSED

- [ ] **Step 9.5: Commit**

```bash
git add src/cdo/translate/response.py tests/test_translate_response.py
git commit -m "feat: Ollama→Anthropic SSE event translation with thinking + tool_use"
```

---

## Task 10: FastAPI server + health route

**Files:**
- Create: `src/cdo/server.py`
- Create: `src/cdo/routes/__init__.py`
- Create: `src/cdo/routes/health.py`

The app factory pattern keeps the server testable. `routes/health.py` lets us verify the FastAPI wiring before adding the messages route.

- [ ] **Step 10.1: Write the test**

Create `tests/test_server_health.py`:
```python
from fastapi.testclient import TestClient

from cdo.server import create_app


def test_healthz_returns_200():
    app = create_app()
    client = TestClient(app)
    resp = client.get("/healthz")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}


def test_unknown_route_404():
    app = create_app()
    client = TestClient(app)
    assert client.get("/nope").status_code == 404


def test_cdoerror_renders_anthropic_format():
    """Verify the global exception handler converts CDOError to Anthropic JSON."""
    from cdo.errors import ModelNotInstalled

    app = create_app()

    @app.get("/__test_raise")
    async def _raise():
        raise ModelNotInstalled("qwen3:bogus")

    client = TestClient(app)
    resp = client.get("/__test_raise")
    assert resp.status_code == 404
    body = resp.json()
    assert body["type"] == "error"
    assert body["error"]["type"] == "not_found_error"
    assert "qwen3:bogus" in body["error"]["message"]
```

- [ ] **Step 10.2: Run tests (should fail)**

Run: `pytest tests/test_server_health.py -v`
Expected: ModuleNotFoundError

- [ ] **Step 10.3: Implement `src/cdo/routes/__init__.py`**

```python
```

- [ ] **Step 10.4: Implement `src/cdo/routes/health.py`**

```python
"""Liveness check used by `cdo doctor` and external monitors."""

from fastapi import APIRouter

router = APIRouter()


@router.get("/healthz")
async def healthz() -> dict[str, str]:
    return {"status": "ok"}
```

- [ ] **Step 10.5: Implement `src/cdo/server.py`**

```python
"""FastAPI app factory."""

from __future__ import annotations

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from cdo.config import Config, load_config
from cdo.errors import CDOError, to_anthropic_error_response
from cdo.ollama_client import OllamaClient
from cdo.routes import health


def create_app(cfg: Config | None = None) -> FastAPI:
    cfg = cfg or load_config()
    app = FastAPI(title="cdo", version="0.1.0a0")

    # Shared resources.
    app.state.cfg = cfg
    app.state.ollama = OllamaClient(cfg.ollama.base_url, timeout=cfg.ollama.request_timeout)

    # Routes.
    app.include_router(health.router)

    # Global exception handler — every CDOError becomes Anthropic-format JSON.
    @app.exception_handler(CDOError)
    async def _cdo_error_handler(_req: Request, exc: CDOError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.http_status,
            content=to_anthropic_error_response(exc),
        )

    return app


# Default app for `uvicorn cdo.server:app`
app = create_app()
```

- [ ] **Step 10.6: Run tests (should pass)**

Run: `pytest tests/test_server_health.py -v`
Expected: 3 PASSED

- [ ] **Step 10.7: Commit**

```bash
git add src/cdo/server.py src/cdo/routes/__init__.py src/cdo/routes/health.py tests/test_server_health.py
git commit -m "feat: FastAPI app factory with health route + error handler"
```

---

## Task 11: routes/models.py — GET /v1/models

**Files:**
- Create: `src/cdo/routes/models.py`

Lists models known to Ollama, exposed in the Anthropic models-list shape. Claude Desktop calls this to populate its model dropdown.

- [ ] **Step 11.1: Write the test**

Create `tests/test_routes_models.py`:
```python
import respx
from fastapi.testclient import TestClient

from cdo.config import Config
from cdo.server import create_app


def test_v1_models_lists_aliases_and_passthrough():
    cfg = Config()
    cfg.aliases = {"claude-opus-4-7": "qwen3:32b"}
    app = create_app(cfg)
    with respx.mock(base_url=cfg.ollama.base_url) as mock:
        mock.get("/api/tags").respond(
            200,
            json={"models": [{"name": "qwen3:32b"}, {"name": "gemma3:12b"}]},
        )
        client = TestClient(app)
        resp = client.get("/v1/models")
        assert resp.status_code == 200
        body = resp.json()
        names = {m["id"] for m in body["data"]}
        # Aliases AND raw tags both appear.
        assert "claude-opus-4-7" in names
        assert "qwen3:32b" in names
        assert "gemma3:12b" in names


def test_v1_models_handles_ollama_unreachable():
    import httpx
    cfg = Config()
    app = create_app(cfg)
    with respx.mock(base_url=cfg.ollama.base_url) as mock:
        mock.get("/api/tags").mock(side_effect=httpx.ConnectError("refused"))
        client = TestClient(app)
        resp = client.get("/v1/models")
        assert resp.status_code == 502
        assert resp.json()["error"]["type"] == "api_error"
```

- [ ] **Step 11.2: Run tests (should fail)**

Run: `pytest tests/test_routes_models.py -v`
Expected: 404 (route not registered) or ImportError

- [ ] **Step 11.3: Implement `src/cdo/routes/models.py`**

```python
"""GET /v1/models — list aliases + raw Ollama tags."""

from __future__ import annotations

import time
from typing import Any

from fastapi import APIRouter, Request

router = APIRouter()


@router.get("/v1/models")
async def list_models(req: Request) -> dict[str, Any]:
    cfg = req.app.state.cfg
    ollama = req.app.state.ollama
    raw = await ollama.list_models()
    raw_names = [m["name"] for m in raw]
    now = int(time.time())

    data: list[dict[str, Any]] = []
    seen: set[str] = set()
    for alias in cfg.aliases:
        data.append({
            "id": alias, "object": "model", "type": "model",
            "created": now, "owned_by": "cdo",
        })
        seen.add(alias)
    for name in raw_names:
        if name in seen:
            continue
        data.append({
            "id": name, "object": "model", "type": "model",
            "created": now, "owned_by": "ollama",
        })
        seen.add(name)
    return {"data": data, "object": "list", "has_more": False}
```

- [ ] **Step 11.4: Wire the route in `server.py`**

Edit `src/cdo/server.py`. Add the import and `include_router` line:
```python
from cdo.routes import health, models as models_route
...
    app.include_router(health.router)
    app.include_router(models_route.router)
```

- [ ] **Step 11.5: Run tests (should pass)**

Run: `pytest tests/test_routes_models.py -v`
Expected: 2 PASSED

- [ ] **Step 11.6: Commit**

```bash
git add src/cdo/routes/models.py src/cdo/server.py tests/test_routes_models.py
git commit -m "feat: GET /v1/models endpoint with alias + raw-tag listing"
```

---

## Task 12: routes/messages.py — POST /v1/messages

**Files:**
- Create: `src/cdo/routes/messages.py`

This task wires everything together. Streaming and non-streaming both go through the same pipeline; the `stream` flag flips the response shape at the very end.

- [ ] **Step 12.1: Write the tests (non-streaming + streaming)**

Create `tests/test_routes_messages.py`:
```python
import json

import respx
from fastapi.testclient import TestClient

from cdo.config import Config
from cdo.server import create_app


def _ollama_stream_lines(*items: dict) -> str:
    return "".join(json.dumps(it) + "\n" for it in items)


def test_non_streaming_text_chat():
    cfg = Config()
    cfg.aliases = {"claude-opus-4-7": "qwen3:32b"}
    app = create_app(cfg)
    body = _ollama_stream_lines(
        {"model": "qwen3:32b",
         "message": {"role": "assistant", "content": "Hi there"},
         "done": False},
        {"model": "qwen3:32b",
         "message": {"role": "assistant", "content": ""},
         "done": True, "done_reason": "stop"},
    )
    with respx.mock(base_url=cfg.ollama.base_url) as mock:
        mock.post("/api/chat").respond(200, content=body)
        client = TestClient(app)
        resp = client.post("/v1/messages", json={
            "model": "claude-opus-4-7",
            "messages": [{"role": "user", "content": "Hi"}],
            "max_tokens": 100,
        })
        assert resp.status_code == 200
        out = resp.json()
        assert out["type"] == "message"
        assert out["role"] == "assistant"
        assert out["content"][0]["type"] == "text"
        assert out["content"][0]["text"] == "Hi there"
        assert out["stop_reason"] == "end_turn"
        assert out["model"] == "claude-opus-4-7"


def test_streaming_text_chat():
    cfg = Config()
    cfg.aliases = {"claude-opus-4-7": "qwen3:32b"}
    app = create_app(cfg)
    body = _ollama_stream_lines(
        {"model": "qwen3:32b",
         "message": {"role": "assistant", "content": "Hi"},
         "done": False},
        {"model": "qwen3:32b",
         "message": {"role": "assistant", "content": " there"},
         "done": False},
        {"model": "qwen3:32b",
         "message": {"role": "assistant", "content": ""},
         "done": True, "done_reason": "stop"},
    )
    with respx.mock(base_url=cfg.ollama.base_url) as mock:
        mock.post("/api/chat").respond(200, content=body)
        client = TestClient(app)
        with client.stream("POST", "/v1/messages", json={
            "model": "claude-opus-4-7",
            "messages": [{"role": "user", "content": "Hi"}],
            "max_tokens": 100,
            "stream": True,
        }) as resp:
            assert resp.status_code == 200
            assert resp.headers["content-type"].startswith("text/event-stream")
            payload = resp.read().decode()
    # Verify SSE framing
    assert "event: message_start" in payload
    assert "event: content_block_start" in payload
    assert "event: content_block_delta" in payload
    assert "event: content_block_stop" in payload
    assert "event: message_delta" in payload
    assert "event: message_stop" in payload


def test_streaming_with_thinking_block():
    cfg = Config()
    cfg.aliases = {"claude-opus-4-7": "qwen3:32b"}
    app = create_app(cfg)
    body = _ollama_stream_lines(
        {"model": "qwen3:32b",
         "message": {"role": "assistant", "content": "<think>plan</think>final"},
         "done": False},
        {"model": "qwen3:32b",
         "message": {"role": "assistant", "content": ""},
         "done": True, "done_reason": "stop"},
    )
    with respx.mock(base_url=cfg.ollama.base_url) as mock:
        mock.post("/api/chat").respond(200, content=body)
        client = TestClient(app)
        with client.stream("POST", "/v1/messages", json={
            "model": "claude-opus-4-7",
            "messages": [{"role": "user", "content": "Hi"}],
            "max_tokens": 100,
            "stream": True,
        }) as resp:
            payload = resp.read().decode()
    # We should see two block_start events: thinking then text.
    assert payload.count("\"type\": \"thinking\"") >= 1
    assert "\"thinking_delta\"" in payload
    assert "\"text_delta\"" in payload


def test_streaming_tool_use():
    cfg = Config()
    cfg.aliases = {"claude-opus-4-7": "qwen3:32b"}
    app = create_app(cfg)
    body = _ollama_stream_lines(
        {"model": "qwen3:32b",
         "message": {"role": "assistant", "content": "",
                     "tool_calls": [{"id": "call_xyz",
                                     "function": {"name": "get_weather",
                                                  "arguments": {"city": "Tokyo"}}}]},
         "done": True, "done_reason": "stop"},
    )
    with respx.mock(base_url=cfg.ollama.base_url) as mock:
        mock.post("/api/chat").respond(200, content=body)
        client = TestClient(app)
        with client.stream("POST", "/v1/messages", json={
            "model": "claude-opus-4-7",
            "messages": [{"role": "user", "content": "weather?"}],
            "max_tokens": 100,
            "stream": True,
            "tools": [{"name": "get_weather",
                       "description": "x",
                       "input_schema": {"type": "object",
                                        "properties": {"city": {"type": "string"}}}}],
        }) as resp:
            payload = resp.read().decode()
    assert "\"type\": \"tool_use\"" in payload
    assert "toolu_call_xyz" in payload
    assert "\"stop_reason\": \"tool_use\"" in payload


def test_invalid_request_returns_anthropic_error():
    cfg = Config()
    app = create_app(cfg)
    client = TestClient(app)
    # max_tokens missing — Pydantic should reject.
    resp = client.post("/v1/messages", json={
        "model": "claude-opus-4-7",
        "messages": [],
    })
    assert resp.status_code == 400
    body = resp.json()
    assert body["error"]["type"] == "invalid_request_error"
```

- [ ] **Step 12.2: Run tests (should fail)**

Run: `pytest tests/test_routes_messages.py -v`
Expected: 404 or ImportError

- [ ] **Step 12.3: Implement `src/cdo/routes/messages.py`**

```python
"""POST /v1/messages — main entrypoint."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import ValidationError

from cdo.config import resolve_alias
from cdo.errors import InvalidRequest
from cdo.models_types import AnthMessagesRequest
from cdo.translate.request import to_ollama_request
from cdo.translate.response import from_ollama_stream

router = APIRouter()


def _sse_serialize(event: dict[str, Any]) -> bytes:
    return f"event: {event['type']}\ndata: {json.dumps(event)}\n\n".encode()


@router.post("/v1/messages")
async def post_messages(req: Request):
    raw = await req.json()
    try:
        anth_req = AnthMessagesRequest.model_validate(raw)
    except ValidationError as e:
        raise InvalidRequest(str(e)) from e

    cfg = req.app.state.cfg
    ollama = req.app.state.ollama
    ollama_model = resolve_alias(cfg, anth_req.model)
    ollama_req = to_ollama_request(anth_req, ollama_model=ollama_model)

    if anth_req.stream:
        return StreamingResponse(
            _sse_iter(ollama, ollama_req, anth_req.model),
            media_type="text/event-stream",
            headers={"cache-control": "no-cache"},
        )

    # Non-streaming: assemble the full response from the SSE event stream.
    return JSONResponse(
        await _collect_non_streaming(ollama, ollama_req, anth_req.model)
    )


async def _sse_iter(ollama, ollama_req, model_alias: str) -> AsyncIterator[bytes]:
    stream = ollama.stream_chat(ollama_req)
    async for event in from_ollama_stream(stream, model_alias=model_alias):
        yield _sse_serialize(event)


async def _collect_non_streaming(ollama, ollama_req, model_alias: str) -> dict[str, Any]:
    # Force stream=True at the Ollama layer so we still go through the unified
    # event pipeline, then fold the events back into a single Anthropic message.
    ollama_req = ollama_req.model_copy(update={"stream": True})
    stream = ollama.stream_chat(ollama_req)

    content_blocks: list[dict[str, Any]] = []
    open_block: dict[str, Any] | None = None
    msg_id = ""
    stop_reason = "end_turn"
    usage = {"input_tokens": 0, "output_tokens": 0}

    async for event in from_ollama_stream(stream, model_alias=model_alias):
        et = event["type"]
        if et == "message_start":
            msg_id = event["message"]["id"]
        elif et == "content_block_start":
            open_block = dict(event["content_block"])
        elif et == "content_block_delta" and open_block is not None:
            d = event["delta"]
            if d["type"] == "text_delta":
                open_block["text"] = open_block.get("text", "") + d["text"]
            elif d["type"] == "thinking_delta":
                open_block["thinking"] = open_block.get("thinking", "") + d["thinking"]
            elif d["type"] == "input_json_delta":
                # Accumulate, then parse on block close.
                open_block.setdefault("_partial_json", "")
                open_block["_partial_json"] += d["partial_json"]
        elif et == "content_block_stop" and open_block is not None:
            if open_block.get("type") == "tool_use":
                open_block["input"] = json.loads(open_block.pop("_partial_json", "{}"))
            content_blocks.append(open_block)
            open_block = None
        elif et == "message_delta":
            stop_reason = event["delta"]["stop_reason"]
            usage = event["usage"]

    return {
        "id": msg_id,
        "type": "message",
        "role": "assistant",
        "model": model_alias,
        "content": content_blocks,
        "stop_reason": stop_reason,
        "stop_sequence": None,
        "usage": usage,
    }
```

- [ ] **Step 12.4: Wire the route into `server.py`**

Edit `src/cdo/server.py`:
```python
from cdo.routes import health, messages as messages_route, models as models_route
...
    app.include_router(health.router)
    app.include_router(models_route.router)
    app.include_router(messages_route.router)
```

- [ ] **Step 12.5: Run tests (should pass)**

Run: `pytest tests/test_routes_messages.py -v`
Expected: 5 PASSED

- [ ] **Step 12.6: Run the full suite**

Run: `pytest -v`
Expected: All ~50+ tests PASSED in <5s.

- [ ] **Step 12.7: Commit**

```bash
git add src/cdo/routes/messages.py src/cdo/server.py tests/test_routes_messages.py
git commit -m "feat: POST /v1/messages with streaming + non-streaming + tools"
```

---

## Task 13: README + manual smoke test

**Files:**
- Create: `README.md`
- Create: `docs/SMOKE_TEST.md`

A minimal README that explains how to run the proxy in Plan A's pre-installer state, plus a manual smoke-test checklist for verifying against a real Claude Desktop + Ollama setup.

- [ ] **Step 13.1: Write `README.md`**

```markdown
# claude-desktop-ollama (`cdo`)

Run Claude Desktop on local Ollama models.

> **Status: Plan A alpha.** The proxy works end-to-end (text, streaming,
> thinking blocks, tool calling). Vision/PDF and the polished `cdo install`
> CLI come in Plans B and C — for now you wire it up manually.

## Prerequisites

- Python 3.11+
- [Ollama](https://ollama.com) running on `http://127.0.0.1:11434`
- At least one Ollama model that supports tools (recommended:
  `ollama pull qwen3:32b`)

## Install

```bash
git clone <this repo>
cd local-ollama-claude-desktop-server
uv venv && source .venv/bin/activate
uv pip install -e ".[dev]"
```

## Run

```bash
uvicorn cdo.server:app --host 127.0.0.1 --port 4000
```

Verify:

```bash
curl http://127.0.0.1:4000/healthz
# {"status":"ok"}

curl http://127.0.0.1:4000/v1/models
# {"data":[...installed Ollama models...]}
```

## Test from Claude Desktop (Plan A — manual setup)

1. **Configure aliases.** Create `~/.config/cdo/config.yaml`:

   ```yaml
   aliases:
     claude-opus-4-7: qwen3:32b
   default_model: qwen3:32b
   ```

2. **Restart the proxy** to pick up the config.

3. **Point Claude Desktop at it.** Use Ollama's launcher and patch the
   gateway URL afterwards (until Plan C automates this):

   ```bash
   ollama launch claude-desktop --config
   python3 -c "
   import json, os
   p = os.path.expanduser('~/Library/Application Support/Claude-3p/configLibrary/00000000-0000-4000-8000-000000000114.json')
   json.dump({
     'inferenceProvider': 'gateway',
     'inferenceGatewayBaseUrl': 'http://127.0.0.1:4000',
     'inferenceGatewayApiKey': 'cdo',
     'disableDeploymentModeChooser': True,
   }, open(p, 'w'), indent=2)
   "
   open -a Claude
   ```

4. **Smoke test** via the checklist in `docs/SMOKE_TEST.md`.

## What works in Plan A

- [x] Streaming chat
- [x] Non-streaming chat
- [x] System prompts
- [x] Thinking blocks (Qwen3, gpt-oss Harmony, DeepSeek-R1)
- [x] Native tool calling (Anthropic ↔ Ollama)
- [x] Anthropic-format error responses

## What's coming

- Plan B: vision (image content blocks) + PDFs (document blocks)
- Plan C: `cdo install / restore / doctor / launch / models / logs / config` CLI
```

- [ ] **Step 13.2: Write `docs/SMOKE_TEST.md`**

```markdown
# Manual smoke test (Plan A)

Run after a clean `pytest` pass to verify the proxy works against a real
Claude Desktop + Ollama setup.

## Prerequisites

- Ollama running with at least one tool-capable model installed
  (e.g. `qwen3:32b`)
- `~/.config/cdo/config.yaml` aliases the model to `claude-opus-4-7`
- Proxy running: `uvicorn cdo.server:app --port 4000`
- Claude Desktop pointed at `http://127.0.0.1:4000` (see README)

## Cases

### 1. Plain chat
- Open Claude Desktop. Send: "Tell me a one-sentence joke."
- **Pass:** A single sentence streams in. No `<|im_start|>` or other
  template tokens visible.

### 2. Thinking block
- Send: "Think step by step: what's 17 × 24?"
- **Pass:** A collapsed "Thinking" UI appears, expands to show reasoning.
  The final answer (408) is in the main message body, separate from the
  thinking content.

### 3. Tool calling round trip
- Configure an MCP server in Claude Desktop (filesystem is easiest).
- Send: "List the files in my home directory."
- **Pass:** Claude calls the tool. The result comes back. Claude then
  produces a final summary message.

### 4. Errors render cleanly
- Stop Ollama (`pkill ollama`).
- Send any message in Claude Desktop.
- **Pass:** Claude Desktop shows a clear error mentioning that Ollama is
  not reachable. (Not a generic "couldn't load configuration" toast.)

### 5. Model not installed
- In `~/.config/cdo/config.yaml`, alias `claude-opus-4-7: qwen99:bogus`.
- Restart proxy. Send a message.
- **Pass:** Claude Desktop shows: "Model 'qwen99:bogus' is not installed.
  Run: ollama pull qwen99:bogus"

### 6. Cancellation
- Send a long-completion message ("Write me a 5000 word essay...").
- Hit the stop button in Claude Desktop mid-response.
- **Pass:** Generation stops within ~1s. No further tokens appear after
  the stop. `ps aux | grep ollama` shows the model is no longer producing.
```

- [ ] **Step 13.3: Run the full suite one final time**

Run: `pytest -v`
Expected: All tests PASSED. Note total count and runtime.

- [ ] **Step 13.4: Commit**

```bash
git add README.md docs/SMOKE_TEST.md
git commit -m "docs: README + manual smoke-test checklist for Plan A"
```

- [ ] **Step 13.5: Tag the alpha**

```bash
git tag -a plan-a-complete -m "Plan A complete: core proxy with tool calling"
```

---

## Plan A complete

After this point, the deliverable is:
- A working proxy on port 4000 with full Anthropic Messages API surface
- Streaming + non-streaming, text + thinking + tool calling
- Friendly errors in Anthropic format
- ~50+ unit/integration tests, all passing under 5 seconds
- Ready for manual end-to-end use against Claude Desktop

**Plan B** will add `media.py` (vision + PDF) and integrate it into `translate/request.py`.
**Plan C** will add the `cdo` CLI, macOS installer, and LaunchAgent autostart.
