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
    """Tool definition as sent by Claude Desktop.

    Two flavors:

    1. **Function tools** (the standard) — have `input_schema`, model can call:
           {"name": "get_weather", "input_schema": {...}}
       These are forwarded to Ollama as standard function tools.

    2. **Server-side tools** (Anthropic-implemented) — have a `type` like
       `web_search_20250305`, `bash_20250124`, `text_editor_20250429` and
       NO input_schema. Anthropic's API executes these server-side. Local
       Ollama has no equivalent, so we accept them at validation time but
       drop them at translation time (`translate.request.to_ollama_request`).

    To support both, `input_schema` is optional and unknown fields like
    `type`, `max_uses`, `cache_control` are tolerated via `extra="allow"`.
    """

    model_config = ConfigDict(extra="allow")

    name: str
    description: str | None = None
    input_schema: dict[str, Any] | None = None
    type: str | None = None  # set on server-side tools, absent on function tools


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
