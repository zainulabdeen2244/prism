"""Sends each request to the provider its model belongs to ("gemini:gemini-flash-latest" -> Gemini)."""

from .base import DeltaCallback, LLMProvider
from .openai_compat import OpenAICompatProvider
from .providers import PROVIDERS, api_key, base_url, full_id, split


class ProviderRouter(LLMProvider):
    def __init__(self, default_model: str, timeout: float = 180, reasoning_effort: str = ""):
        self.model = full_id(default_model)
        self.clients = {
            pid: OpenAICompatProvider(p, api_key(p), base_url(p), "", timeout, reasoning_effort)
            for pid, p in PROVIDERS.items()
        }

    def chat(self, messages, tools, on_delta: DeltaCallback | None = None, should_stop=None,
             reasoning_effort: str | None = None, model: str | None = None) -> dict:
        provider, name = split(model or self.model)
        return self.clients[provider].chat(messages, tools, on_delta=on_delta, should_stop=should_stop,
                                           reasoning_effort=reasoning_effort, model=name)
