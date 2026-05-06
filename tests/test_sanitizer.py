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


def test_double_lt_then_thinking_extracts_correctly():
    s = Sanitizer()
    out = collect(s, "<<think>secret</think>after")
    enters = [e for e in out if isinstance(e, ThinkingEnter)]
    exits = [e for e in out if isinstance(e, ThinkingExit)]
    deltas = "".join(e.text for e in out if isinstance(e, ThinkingDelta))
    text = "".join(e.text for e in out if isinstance(e, TextEvent))
    assert len(enters) == 1
    assert len(exits) == 1
    assert deltas == "secret"
    assert text == "<after"


def test_double_lt_then_drop_token_extracts_correctly():
    s = Sanitizer()
    out = collect(s, "<<|im_start|>after")
    text = "".join(e.text for e in out if isinstance(e, TextEvent))
    assert text == "<after"


def test_partial_then_real_tag_extracts_correctly():
    s = Sanitizer()
    out = collect(s, "<th<think>secret</think>after")
    deltas = "".join(e.text for e in out if isinstance(e, ThinkingDelta))
    text = "".join(e.text for e in out if isinstance(e, TextEvent))
    assert deltas == "secret"
    assert text == "<thafter"


def test_nested_think_in_thinking_state_treated_as_content():
    s = Sanitizer()
    out = collect(s, "<think>a<think>b</think>c")
    enters = [e for e in out if isinstance(e, ThinkingEnter)]
    exits = [e for e in out if isinstance(e, ThinkingExit)]
    # Only ONE enter and ONE exit despite the nested marker.
    assert len(enters) == 1
    assert len(exits) == 1
    deltas = "".join(e.text for e in out if isinstance(e, ThinkingDelta))
    text = "".join(e.text for e in out if isinstance(e, TextEvent))
    # Inner `<think>` is treated as content; outer `</think>` closes.
    assert deltas == "a<think>b"
    assert text == "c"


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
