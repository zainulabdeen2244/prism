"""The provider interface the agent depends on."""

from abc import ABC, abstractmethod
from typing import Callable

# on_delta(kind, data) is called while a reply streams in:
#   "reasoning"  {text}           the model's thinking
#   "text"       {text}           visible answer text
#   "tool_start" {id, name}       the model started writing a tool call
#   "tool_args"  {id, delta}      more of that call's JSON arguments
DeltaCallback = Callable[[str, dict], None]


class LLMError(Exception):
    pass


class LLMCancelled(LLMError):
    """The user pressed Stop while the reply was streaming. Carries the text received so far."""

    def __init__(self, partial_content: str = ""):
        super().__init__("Cancelled")
        self.partial_content = partial_content


class LLMProvider(ABC):
    model: str = ""

    @abstractmethod
    def chat(
        self,
        messages: list[dict],
        tools: list[dict],
        on_delta: DeltaCallback | None = None,
        should_stop: Callable[[], bool] | None = None,
        reasoning_effort: str | None = None,
        model: str | None = None,
    ) -> dict:
        """Send OpenAI-format messages + tool schemas; return the assistant message dict:
        {"role": "assistant", "content": str | None, "tool_calls": [...] | None,
         "usage": {...} | None, "finish_reason": str | None}
        Streaming providers report progress through `on_delta` and raise LLMCancelled
        as soon as `should_stop()` returns True.
        """
