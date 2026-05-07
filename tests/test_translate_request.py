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


def test_image_block_passthrough():
    import base64
    from pathlib import Path
    fixture = Path(__file__).parent / "fixtures" / "media" / "tiny.png"
    img_b64 = base64.standard_b64encode(fixture.read_bytes()).decode()
    req = make_anth(messages=[{"role": "user", "content": [
        {"type": "text", "text": "what's this?"},
        {"type": "image", "source": {"type": "base64",
                                     "media_type": "image/png",
                                     "data": img_b64}}]}])
    out = to_ollama_request(req, ollama_model="gemma3:12b")
    msg = out.messages[0]
    assert msg.content == "what's this?"
    assert msg.images is not None
    assert len(msg.images) == 1


def test_document_pdf_renders_to_images():
    import base64
    from pathlib import Path
    fixture = Path(__file__).parent / "fixtures" / "media" / "three_pages.pdf"
    pdf_b64 = base64.standard_b64encode(fixture.read_bytes()).decode()
    req = make_anth(messages=[{"role": "user", "content": [
        {"type": "document", "source": {"type": "base64",
                                        "media_type": "application/pdf",
                                        "data": pdf_b64}}]}])
    out = to_ollama_request(req, ollama_model="gemma3:12b")
    msg = out.messages[0]
    assert msg.images is not None
    assert len(msg.images) == 3
    assert "PDF" in msg.content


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


def test_server_side_tools_validate_without_input_schema():
    """Anthropic server-side tools (web_search, bash, text_editor) have no
    `input_schema` field — they're executed by Anthropic's servers, not the
    model. Validation must accept them so the request doesn't 400."""
    req = make_anth(
        messages=[{"role": "user", "content": "weather?"}],
        tools=[
            {"type": "web_search_20250305", "name": "web_search", "max_uses": 8},
            {"type": "bash_20250124", "name": "bash"},
        ],
    )
    # Should not raise during validation.
    assert len(req.tools) == 2
    assert req.tools[0].type == "web_search_20250305"
    assert req.tools[0].input_schema is None


def test_server_side_tools_dropped_from_ollama_payload():
    """Server-side tools must not be forwarded to Ollama (no equivalent)."""
    req = make_anth(
        messages=[{"role": "user", "content": "x"}],
        tools=[
            {"type": "web_search_20250305", "name": "web_search", "max_uses": 8},
            # Mix in a real function tool to verify it survives.
            {"name": "get_weather", "description": "x",
             "input_schema": {"type": "object",
                              "properties": {"city": {"type": "string"}}}},
        ],
    )
    out = to_ollama_request(req, ollama_model="qwen3:32b")
    assert out.tools is not None
    assert len(out.tools) == 1
    assert out.tools[0].function["name"] == "get_weather"


def test_only_server_side_tools_means_no_tools_in_payload():
    """If ALL tools are server-side, Ollama gets no tools field — not an
    empty array, which some Ollama versions reject."""
    req = make_anth(
        messages=[{"role": "user", "content": "x"}],
        tools=[
            {"type": "web_search_20250305", "name": "web_search", "max_uses": 8},
        ],
    )
    out = to_ollama_request(req, ollama_model="qwen3:32b")
    assert out.tools is None


def test_local_tool_guidance_injected_when_chrome_tool_present():
    """When a chrome tool is in the tool list (with Claude Desktop's
    `mcp__<server>__` prefix), the proxy should append a system message
    redirecting the model to local MCP tools."""
    req = make_anth(
        system="You are Cowork.",
        messages=[{"role": "user", "content": "open espn.com"}],
        tools=[{
            # Claude Desktop applies this prefix to managedMcpServers tools.
            "name": "mcp__cdo-chrome__chrome_navigate",
            "description": "Open URL",
            "input_schema": {"type": "object",
                             "properties": {"url": {"type": "string"}}},
        }],
    )
    out = to_ollama_request(req, ollama_model="qwen3:32b")
    system_msgs = [m for m in out.messages if m.role == "system"]
    # Cowork's prompt + our injection = 2 system messages
    assert len(system_msgs) == 2
    assert system_msgs[0].content == "You are Cowork."
    assert "tabs_context_mcp" in system_msgs[1].content
    assert "chrome_navigate" in system_msgs[1].content
    # User message must come AFTER both system messages
    user_idx = next(i for i, m in enumerate(out.messages)
                    if m.role == "user")
    assert user_idx > 1


def test_local_tool_guidance_injected_when_only_web_or_mac_tools():
    """Injection triggers on ANY local MCP tool, not just chrome_*.
    Also uses the prefixed-name form."""
    req = make_anth(
        messages=[{"role": "user", "content": "search"}],
        tools=[{
            "name": "mcp__cdo-web__web_search",
            "description": "Search",
            "input_schema": {"type": "object",
                             "properties": {"query": {"type": "string"}}},
        }],
    )
    out = to_ollama_request(req, ollama_model="qwen3:32b")
    system_msgs = [m for m in out.messages if m.role == "system"]
    assert len(system_msgs) == 1
    assert "tabs_context_mcp" in system_msgs[0].content


def test_local_tool_guidance_NOT_injected_when_no_local_tools():
    """Non-Cowork clients shouldn't get the injection — pointless when
    there are no local MCP tools to redirect to."""
    req = make_anth(
        system="You are helpful.",
        messages=[{"role": "user", "content": "hi"}],
        tools=[{
            "name": "get_weather",
            "description": "Weather lookup",
            "input_schema": {"type": "object", "properties": {}},
        }],
    )
    out = to_ollama_request(req, ollama_model="qwen3:32b")
    system_msgs = [m for m in out.messages if m.role == "system"]
    # Just the original Cowork prompt, no injection
    assert len(system_msgs) == 1
    assert "tabs_context_mcp" not in system_msgs[0].content


def test_local_tool_guidance_NOT_injected_when_no_tools_at_all():
    req = make_anth(messages=[{"role": "user", "content": "hi"}])
    out = to_ollama_request(req, ollama_model="qwen3:32b")
    system_msgs = [m for m in out.messages if m.role == "system"]
    assert len(system_msgs) == 0


def test_local_tool_guidance_matches_bare_names_too():
    """Bare names (no `mcp__<server>__` prefix) also trigger injection.
    Some MCP transports / Claude Desktop versions may not apply the
    prefix; we want to handle both."""
    req = make_anth(
        messages=[{"role": "user", "content": "x"}],
        tools=[{
            "name": "chrome_navigate",
            "description": "open URL",
            "input_schema": {"type": "object",
                             "properties": {"url": {"type": "string"}}},
        }],
    )
    out = to_ollama_request(req, ollama_model="qwen3:32b")
    system_msgs = [m for m in out.messages if m.role == "system"]
    assert len(system_msgs) == 1
    assert "DEPLOYMENT NOTE" in system_msgs[0].content


def test_local_tool_guidance_injection_mentions_prefixed_names():
    """The injection text itself should reference the prefixed full
    names (mcp__cdo-chrome__chrome_navigate) so the model can pick the
    right entry from its tools list."""
    req = make_anth(
        messages=[{"role": "user", "content": "x"}],
        tools=[{
            "name": "mcp__cdo-chrome__chrome_navigate",
            "description": "x",
            "input_schema": {"type": "object",
                             "properties": {"url": {"type": "string"}}},
        }],
    )
    out = to_ollama_request(req, ollama_model="qwen3:32b")
    sys_content = next(m.content for m in out.messages if m.role == "system")
    assert "mcp__cdo-chrome__chrome_navigate" in sys_content
    assert "mcp__cdo-web__" in sys_content
    assert "mcp__cdo-mac__" in sys_content
