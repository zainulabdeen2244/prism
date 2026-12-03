"""GLM stream parsing and the response cache (no network)."""

import json

import pytest

from llm.base import LLMCancelled, LLMProvider
from llm.cache import CachedLLM
from llm.glm import _StreamReader


class FakeResponse:
    def __init__(self, chunks):
        self.lines = [f"data: {json.dumps(c)}" for c in chunks] + ["data: [DONE]"]

    def iter_lines(self):
        yield from self.lines


def delta(**d):
    return {"choices": [{"index": 0, "delta": d}]}


def test_stream_assembles_text_reasoning_and_tool_calls():
    seen = []
    reader = _StreamReader(lambda kind, data: seen.append((kind, data)), None)
    reply = reader.read(FakeResponse([
        delta(reasoning_content="Let me "),
        delta(reasoning_content="think."),
        delta(content="Building "),
        delta(content="it."),
        delta(tool_calls=[{"index": 0, "id": "call_a", "function": {"name": "write_file", "arguments": '{"path": "'}}]),
        delta(tool_calls=[{"index": 0, "function": {"arguments": 'index.html"}'}}]),
        {"choices": [{"index": 0, "finish_reason": "tool_calls", "delta": {}}],
         "usage": {"prompt_tokens": 100, "completion_tokens": 20, "prompt_tokens_details": {"cached_tokens": 64}}},
    ]))
    assert reply["content"] == "Building it."
    assert reply["reasoning_content"] == "Let me think."
    assert reply["tool_calls"] == [{"id": "call_a", "type": "function",
                                    "function": {"name": "write_file", "arguments": '{"path": "index.html"}'}}]
    assert reply["finish_reason"] == "tool_calls"
    assert reply["usage"]["prompt_tokens_details"]["cached_tokens"] == 64
    assert [k for k, _ in seen] == ["reasoning", "reasoning", "text", "text", "tool_start", "tool_args", "tool_args"]
    assert seen[4] == ("tool_start", {"id": "call_a", "name": "write_file"})


def test_stream_stops_when_asked():
    reader = _StreamReader(None, lambda: True)
    with pytest.raises(LLMCancelled):
        reader.read(FakeResponse([delta(content="x")]))


class CountingLLM(LLMProvider):
    model = "fake"

    def __init__(self, reply):
        self.reply = reply
        self.calls = 0

    def chat(self, messages, tools, on_delta=None, should_stop=None, reasoning_effort=None, model=None):
        self.calls += 1
        return self.reply


def test_cache_answers_identical_request_and_replays_events(tmp_path):
    reply = {"role": "assistant", "content": "", "finish_reason": "tool_calls", "usage": {"prompt_tokens": 9},
             "tool_calls": [{"id": "c1", "type": "function", "function": {"name": "list_files", "arguments": "{}"}}]}
    inner = CountingLLM(reply)
    llm = CachedLLM(inner, tmp_path / "cache.db")
    msgs = [{"role": "user", "content": "hi"}]

    first = llm.chat(msgs, [])
    seen = []
    second = llm.chat(msgs, [], on_delta=lambda k, d: seen.append(k))
    assert inner.calls == 1
    assert second["tool_calls"] == first["tool_calls"]
    assert second["usage"]["from_cache"] is True
    assert seen == ["tool_start", "tool_args"]

    llm.chat([{"role": "user", "content": "something else"}], [])
    assert inner.calls == 2


def test_cache_skips_incomplete_replies(tmp_path):
    inner = CountingLLM({"role": "assistant", "content": "cut off", "finish_reason": "length"})
    llm = CachedLLM(inner, tmp_path / "cache.db")
    llm.chat([], [])
    llm.chat([], [])
    assert inner.calls == 2


def test_stream_batches_merge_consecutive_deltas():
    from core.events import merge_deltas
    evs = [{"type": "text_delta", "text": "Hel"}, {"type": "text_delta", "text": "lo"},
           {"type": "tool_args_delta", "id": "a", "delta": "{\"p"}, {"type": "tool_args_delta", "id": "a", "delta": "\":1}"},
           {"type": "tool_args_delta", "id": "b", "delta": "{}"}, {"type": "llm_done", "usage": {}}]
    assert merge_deltas(evs) == [{"type": "text_delta", "text": "Hello"},
                                 {"type": "tool_args_delta", "id": "a", "delta": "{\"p\":1}"},
                                 {"type": "tool_args_delta", "id": "b", "delta": "{}"}, {"type": "llm_done", "usage": {}}]
