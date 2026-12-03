"""Kept for older imports: GLM is now one provider of llm/openai_compat.py."""

from .openai_compat import (  # noqa: F401
    MAX_RETRIES, OpenAICompatProvider, _StreamReader, _error_code, friendly_error,
)
from .providers import PROVIDERS


class GLMProvider(OpenAICompatProvider):
    def __init__(self, api_key: str, base_url: str, model: str, timeout: float = 180, reasoning_effort: str = ""):
        super().__init__(PROVIDERS["glm"], api_key, base_url, model, timeout, reasoning_effort)
