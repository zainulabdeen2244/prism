"""Several AI providers behind one client: model names, request shape, routing, errors."""

import json

import pytest

import config
from llm import openai_compat as oc
from llm import providers
from llm.base import LLMError
from llm.providers import PROVIDERS
from llm.router import ProviderRouter


def test_model_names_carry_their_provider():
    assert providers.split("gemini:gemini-flash-latest") == ("gemini", "gemini-flash-latest")
    assert providers.split("glm-4.5-flash") == ("glm", "glm-4.5-flash")  # older saved settings
    assert providers.split("openrouter:meta/llama-3:free") == ("openrouter", "meta/llama-3:free")
    assert providers.full_id("glm-4.5-flash") == "glm:glm-4.5-flash"


def test_model_lists_come_from_env(monkeypatch):
    monkeypatch.setenv("OPENAI_MODELS", "gpt-a, openai:gpt-b")
    assert providers.models_for(PROVIDERS["openai"]) == ["openai:gpt-a", "openai:gpt-b"]
    monkeypatch.delenv("GEMINI_MODELS", raising=False)
    assert providers.models_for(PROVIDERS["gemini"])[0].startswith("gemini:")


def client(pid):
    p = PROVIDERS[pid]
    return oc.OpenAICompatProvider(p, "key", "http://x", "m")


def test_each_provider_gets_its_own_request_shape():
    tools = [{"type": "function", "function": {"name": "t", "parameters": {}}}]
    glm = client("glm").payload([], tools, "m", "low")
    assert glm["reasoning_effort"] == "low" and glm["tool_stream"] is True
    openai = client("openai").payload([], tools, "m", "high")
    assert openai["reasoning_effort"] == "high" and openai["stream_options"] == {"include_usage": True}
    assert "tool_stream" not in openai
    assert "reasoning_effort" not in client("deepseek").payload([], [], "m", "low")
    assert client("openrouter").payload([], [], "m", "low")["reasoning"] == {"effort": "low"}
    assert "tool_stream" not in client("glm").payload([], [], "m", "")  # no tools: nothing to stream


class FakeStream:
    def __init__(self, status, body=""):
        self.status_code, self.text, self.headers = status, body, {}

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def read(self):
        return self.text

    def iter_lines(self):
        yield 'data: {"choices": [{"index": 0, "delta": {"content": "hi"}, "finish_reason": "stop"}]}'
        yield "data: [DONE]"


def test_a_refused_optional_field_is_dropped_and_sent_again(monkeypatch):
    sent = []
    replies = [FakeStream(400, json.dumps({"error": {"message": "Unsupported parameter: 'reasoning_effort'"}})),
               FakeStream(200)]

    def stream(method, url, json=None, **kw):
        sent.append(dict(json))
        return replies.pop(0)
    monkeypatch.setattr(oc.httpx, "stream", stream)
    reply = client("openai").chat([], [], reasoning_effort="low")
    assert reply["content"] == "hi"
    assert "reasoning_effort" in sent[0] and "reasoning_effort" not in sent[1]


@pytest.mark.parametrize("pid,status,body,words", [
    ("openai", 429, {"error": {"code": "insufficient_quota", "message": "quota"}}, "no credit"),
    ("deepseek", 402, {"error": {"message": "Insufficient Balance"}}, "no credit"),
    ("gemini", 400, [{"error": {"code": 400, "message": "API key not valid", "status": "INVALID_ARGUMENT"}}], "Gemini API error 400"),
    ("openrouter", 401, {"error": {"message": "No auth"}}, "OPENROUTER_API_KEY"),
    ("openai", 404, {"error": {"message": "model not found"}}, "does not know the model"),
])
def test_errors_in_plain_words_without_pointless_retries(monkeypatch, pid, status, body, words):
    calls = []
    monkeypatch.setattr(oc.httpx, "stream", lambda *a, **k: calls.append(1) or FakeStream(status, json.dumps(body)))
    with pytest.raises(LLMError) as e:
        client(pid).chat([], [])
    assert words in str(e.value)
    assert len(calls) == 1


def test_router_sends_each_model_to_its_provider(monkeypatch):
    router = ProviderRouter("glm-4.5-flash")
    seen = []
    for pid, c in router.clients.items():
        monkeypatch.setattr(c, "chat", lambda m, t, pid=pid, **kw: seen.append((pid, kw["model"])) or {})
    router.chat([], [], model="gemini:gemini-flash-latest")
    router.chat([], [])
    assert seen == [("gemini", "gemini-flash-latest"), ("glm", "glm-4.5-flash")]


def test_missing_key_names_the_env_line():
    c = oc.OpenAICompatProvider(PROVIDERS["gemini"], "", "http://x", "m")
    with pytest.raises(LLMError) as e:
        c.chat([], [])
    assert "GEMINI_API_KEY" in str(e.value)


def test_dotenv_ignores_trailing_comments(tmp_path, monkeypatch):
    env = tmp_path / ".env"
    env.write_text('A_KEY=            # get one at https://x\nB_KEY=abc  # note\nC_KEY="v # kept"\n', encoding="utf-8")
    for k in ("A_KEY", "B_KEY", "C_KEY"):
        monkeypatch.delenv(k, raising=False)
    config._load_dotenv(env)
    import os
    assert os.environ["A_KEY"] == "" and os.environ["B_KEY"] == "abc" and os.environ["C_KEY"] == "v # kept"
