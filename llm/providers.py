"""The AI providers PRISM can use. All of them speak the OpenAI Chat Completions format,
so one client (llm/openai_compat.py) serves every one; this table holds what differs.

A model is named "provider:model", e.g. "gemini:gemini-flash-latest". A bare name without a
provider ("glm-4.5-flash") means GLM, so settings saved before providers existed keep working.

Model lists are only starting points: providers rename models often. Override any list in
prism/.env (e.g. OPENAI_MODELS=gpt-5.6-sol,gpt-5.6-luna) with the ids your account offers.
"""

import os
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Provider:
    id: str
    name: str                     # shown in Settings
    base_url: str
    key_env: str                  # the .env line that holds the key
    models: tuple[str, ...]       # default menu entries (override with <ID>_MODELS in .env)
    signup: str                   # where to get a key (README, error messages)
    # How "Thinking: Low / High" is sent: "reasoning_effort" (top-level field),
    # "openrouter" ({"reasoning": {"effort": ...}}) or "" (not sent; the model decides).
    effort_style: str = "reasoning_effort"
    extra: dict = field(default_factory=dict)  # fields added to every request


PROVIDERS: dict[str, Provider] = {p.id: p for p in [
    Provider(
        "glm", "GLM (Z.ai)", "https://api.z.ai/api/paas/v4", "GLM_API_KEY",
        ("glm-4.5-flash", "glm-4.7-flash", "glm-5.3-flash", "glm-5.3", "glm-4.5-air"),
        "https://z.ai/manage-apikey/apikey-list",
        extra={"tool_stream": True},  # streams tool-call arguments as they are written
    ),
    Provider(
        "openai", "OpenAI (ChatGPT)", "https://api.openai.com/v1", "OPENAI_API_KEY",
        ("gpt-5.6-sol", "gpt-5.6-luna"),
        "https://platform.openai.com/api-keys",
        extra={"stream_options": {"include_usage": True}},
    ),
    Provider(
        "gemini", "Google Gemini", "https://generativelanguage.googleapis.com/v1beta/openai", "GEMINI_API_KEY",
        ("gemini-flash-latest", "gemini-pro-latest"),
        "https://aistudio.google.com/apikey",
        extra={"stream_options": {"include_usage": True}},
    ),
    Provider(
        "deepseek", "DeepSeek", "https://api.deepseek.com", "DEEPSEEK_API_KEY",
        ("deepseek-v4-flash", "deepseek-v4-pro"),
        "https://platform.deepseek.com/api_keys",
        effort_style="",
        extra={"stream_options": {"include_usage": True}},
    ),
    Provider(
        "openrouter", "OpenRouter", "https://openrouter.ai/api/v1", "OPENROUTER_API_KEY",
        # The ":free" models cost nothing (checked 2026-12-03: this one calls tools well).
        ("nvidia/nemotron-3.5-super-vl:free", "google/gemma-4-31b-it:free", "openrouter/auto"),
        "https://openrouter.ai/keys",
        effort_style="openrouter",
        extra={"stream_options": {"include_usage": True}},
    ),
]}
DEFAULT_PROVIDER = "glm"


def split(model: str) -> tuple[str, str]:
    """"gemini:gemini-flash-latest" -> ("gemini", "gemini-flash-latest"); "glm-4.5-flash" -> ("glm", ...).
    OpenRouter ids contain "/" (e.g. "openrouter:meta-llama/llama-4:free"), never ":" before the provider."""
    head, sep, rest = model.partition(":")
    if sep and head in PROVIDERS:
        return head, rest
    return DEFAULT_PROVIDER, model


def full_id(model: str) -> str:
    provider, name = split(model)
    return f"{provider}:{name}"


def api_key(provider: Provider) -> str:
    return os.environ.get(provider.key_env, "").strip()


def base_url(provider: Provider) -> str:
    # PRISM_BASE_URL was GLM's override before providers existed; <ID>_BASE_URL works for all.
    legacy = os.environ.get("PRISM_BASE_URL", "") if provider.id == "glm" else ""
    return (os.environ.get(f"{provider.id.upper()}_BASE_URL", "") or legacy or provider.base_url).strip().rstrip("/")


def models_for(provider: Provider) -> list[str]:
    raw = os.environ.get(f"{provider.id.upper()}_MODELS", "")
    if not raw and provider.id == "glm":
        raw = os.environ.get("PRISM_MODELS", "")  # the older name of GLM_MODELS
    names = [m.strip() for m in raw.split(",") if m.strip()] or list(provider.models)
    return [f"{provider.id}:{split(m)[1]}" for m in names]


def available() -> list[Provider]:
    """Providers with a key in .env, in table order."""
    return [p for p in PROVIDERS.values() if api_key(p)]
