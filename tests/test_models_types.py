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
