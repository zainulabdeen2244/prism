"""One streaming client for every OpenAI-compatible provider (GLM, OpenAI, Gemini, DeepSeek,
OpenRouter). What differs between them lives in llm/providers.py.

Shared behaviour: the reply streams through on_delta; Stop works at any moment (even while the
model thinks silently or PRISM waits to retry); errors that waiting cannot fix (no credit, bad
key, unknown model) fail at once in plain words; busy / overloaded errors are retried.
"""

import json
import secrets
import threading
import time

import httpx

from .base import DeltaCallback, LLMCancelled, LLMError, LLMProvider
from .providers import DEFAULT_PROVIDER, PROVIDERS, Provider

RETRY_STATUS = {429, 500, 502, 503, 504}
MAX_RETRIES = 2
MAX_RETRY_WAIT = 20  # seconds: the longest Retry-After we honour

# Z.ai (GLM) error codes that waiting cannot fix. (A GLM 429 can mean "slow down" -- worth a
# retry -- or "no money left" -- not worth one.)
GLM_FATAL = {
    "1113": "Your GLM account has no balance left. Recharge it at z.ai (Billing), or pick a free model "
            "(glm-4.5-flash) in Settings.",
    "1304": "You reached today's GLM usage limit. Try again tomorrow or recharge at z.ai.",
    "1308": "Your GLM plan's usage limit is used up. Wait for it to reset or recharge at z.ai.",
    "1309": "Your GLM plan has expired. Renew it at z.ai.",
    "1000": "GLM rejected the API key. Check GLM_API_KEY in prism/.env.",
    "1001": "GLM rejected the API key. Check GLM_API_KEY in prism/.env.",
    "1002": "GLM rejected the API key. Check GLM_API_KEY in prism/.env.",
    "1211": "GLM does not know that model. Pick another model in Settings.",
}
# Other providers' codes for "no credit left" (OpenAI sends 429 insufficient_quota).
NO_CREDIT_CODES = {"insufficient_quota", "insufficient_balance", "billing_hard_limit_reached"}
# Request fields some models refuse; on a 400 that names one, PRISM sends the request again without it.
OPTIONAL_FIELDS = ("reasoning_effort", "reasoning", "stream_options", "tool_stream")


def _error_code(text: str) -> tuple[str, str]:
    """(code, message) from an error body: {"error": {"code": ..., "message": ...}} (most providers)
    or [{"error": {...}}] (Gemini)."""
    try:
        body = json.loads(text)
        if isinstance(body, list):
            body = body[0] if body else {}
        err = body.get("error") or {}
        if isinstance(err, str):
            return "", err
        return str(err.get("code") or err.get("status") or ""), str(err.get("message") or "")
    except (ValueError, AttributeError, IndexError):
        return "", ""


def _is_fatal(provider: Provider, status: int, code: str) -> bool:
    if provider.id == "glm":
        return code in GLM_FATAL
    return status in (401, 402, 403, 404) or code in NO_CREDIT_CODES


def friendly_error(provider: Provider, model: str, status: int, text: str) -> str:
    """The error in words a person understands, with what to do about it."""
    code, message = _error_code(text)
    name, key = provider.name, provider.key_env
    if provider.id == "glm" and code in GLM_FATAL:
        return GLM_FATAL[code]
    if status == 402 or code in NO_CREDIT_CODES:
        base = f"Your {name} account has no credit left. Add credit, or pick another model in Settings."
    elif status in (401, 403):
        base = f"{name} rejected the API key. Check {key} in prism/.env or your system environment (new keys: {provider.signup})."
    elif status == 404:
        base = f"{name} does not know the model '{model}'. Pick another model in Settings, or fix the list in prism/.env."
    elif status == 429:
        base = f"{name} is busy (too many requests). Wait a minute and try again."
    elif status >= 500:
        base = f"{name} is having problems right now ({status}). Try again in a moment."
    else:
        base = f"{name} API error {status}."
    detail = message or text[:200]
    return f"{base} ({detail})" if detail else base


def _normalize_usage(usage: dict | None) -> dict | None:
    """DeepSeek reports cached prompt tokens as prompt_cache_hit_tokens; PRISM reads the OpenAI shape."""
    if not usage:
        return usage
    if "prompt_cache_hit_tokens" in usage and not (usage.get("prompt_tokens_details") or {}).get("cached_tokens"):
        usage = {**usage, "prompt_tokens_details": {"cached_tokens": usage["prompt_cache_hit_tokens"]}}
    return usage


def _retry_after(r: httpx.Response, fallback: float) -> float:
    try:
        return min(MAX_RETRY_WAIT, max(0.0, float(r.headers.get("retry-after", ""))))
    except ValueError:
        return fallback


def _sleep(seconds: float, should_stop) -> None:
    """A wait that Stop can cut short."""
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if should_stop and should_stop():
            raise LLMCancelled("")
        time.sleep(max(0.0, min(0.25, end - time.monotonic())))


class _StopWatcher:
    """Closes the HTTP response when the user presses Stop. Without it, Stop would wait until
    the model sent its next chunk -- up to the full timeout while it is still thinking silently."""

    def __init__(self, should_stop):
        self.should_stop = should_stop
        self.response = None
        self.fired = False
        self.done = threading.Event()

    def __enter__(self):
        if self.should_stop:
            threading.Thread(target=self._watch, daemon=True).start()
        return self

    def __exit__(self, *exc):
        self.done.set()

    def _watch(self):
        while not self.done.wait(0.3):
            if self.should_stop():
                self.fired = True
                if self.response is not None:
                    try:
                        self.response.close()
                    except Exception:
                        pass
                return


class OpenAICompatProvider(LLMProvider):
    """One provider (one base URL + key). llm/router.py picks the right one per request."""

    def __init__(self, provider: Provider, api_key: str, base_url: str, model: str,
                 timeout: float = 180, reasoning_effort: str = ""):
        self.provider = provider
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.model = model
        # With streaming this is the longest silence allowed between two chunks
        # (including the wait for the first one), not a cap on the whole reply.
        self.timeout = timeout
        self.reasoning_effort = reasoning_effort

    def payload(self, messages, tools, model: str, effort: str) -> dict:
        p = self.provider
        payload = {"model": model, "messages": messages, "stream": True}
        if effort and p.effort_style == "reasoning_effort":
            payload["reasoning_effort"] = effort
        elif effort and p.effort_style == "openrouter":
            payload["reasoning"] = {"effort": effort}
        for k, v in p.extra.items():
            if k == "tool_stream" and not tools:
                continue
            payload[k] = v
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = "auto"
        return payload

    def chat(self, messages, tools, on_delta: DeltaCallback | None = None, should_stop=None,
             reasoning_effort: str | None = None, model: str | None = None) -> dict:
        p = self.provider
        if not self.api_key:
            raise LLMError(f"{p.key_env} is not set. Add your {p.name} key to prism/.env "
                           f"({p.signup}) and restart PRISM, or pick another model in Settings.")
        model = model or self.model
        effort = reasoning_effort or self.reasoning_effort  # the user's setting wins over .env
        payload = self.payload(messages, tools, model, effort)
        headers = {"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"}
        if p.id == "openrouter":  # shown on openrouter.ai as the app making the request
            headers.update({"HTTP-Referer": "https://github.com/zainulabdeen2244/prism", "X-Title": "PRISM"})
        timeout = httpx.Timeout(self.timeout, connect=15)
        reader = _StreamReader(on_delta, should_stop, p, model)

        attempt = 0
        while True:
            if should_stop and should_stop():
                raise LLMCancelled("")
            with _StopWatcher(should_stop) as watcher:
                try:
                    with httpx.stream("POST", f"{self.base_url}/chat/completions",
                                      json=payload, headers=headers, timeout=timeout) as r:
                        watcher.response = r
                        if r.status_code >= 400:
                            r.read()
                            code, message = _error_code(r.text)
                            dropped = _drop_refused_field(payload, r.status_code, message or r.text)
                            if dropped:  # e.g. a model without thinking refuses reasoning_effort
                                continue
                            if r.status_code in RETRY_STATUS and not _is_fatal(p, r.status_code, code) \
                                    and attempt < MAX_RETRIES:
                                attempt += 1
                                watcher.done.set()
                                _sleep(_retry_after(r, 2 ** attempt), should_stop)
                                continue
                            raise LLMError(friendly_error(p, model, r.status_code, r.text))
                        return reader.read(r)
                except LLMError:
                    raise
                except (httpx.HTTPError, OSError, RuntimeError) as e:
                    if watcher.fired or (should_stop and should_stop()):
                        raise LLMCancelled("".join(reader.content)) from e
                    # Retrying after part of the reply was shown would show it twice.
                    if attempt < MAX_RETRIES and not reader.started:
                        attempt += 1
                        _sleep(2 ** (attempt - 1), should_stop)
                        continue
                    raise LLMError(f"Could not reach {p.name}: {e}") from e


def _drop_refused_field(payload: dict, status: int, message: str) -> str | None:
    """On a 400 that names an optional field PRISM sent, removes it (once) and says which."""
    if status != 400:
        return None
    for name in OPTIONAL_FIELDS:
        if name in payload and name in message:
            del payload[name]
            return name
    return None


class _StreamReader:
    """Assembles a streamed chat completion and reports each piece as it arrives."""

    def __init__(self, on_delta: DeltaCallback | None, should_stop, provider: Provider | None = None, model: str = ""):
        self.provider = provider or PROVIDERS[DEFAULT_PROVIDER]
        self.model = model
        self.on_delta = on_delta or (lambda kind, data: None)
        self.should_stop = should_stop or (lambda: False)
        self.started = False
        self.content: list[str] = []

    def read(self, response: httpx.Response) -> dict:
        content = self.content
        reasoning: list[str] = []
        calls: dict[int, dict] = {}  # index -> {"id", "name", "args": [str]}
        usage = finish = None

        for line in response.iter_lines():
            if self.should_stop():
                raise LLMCancelled("".join(content))
            if not line.startswith("data:"):
                continue
            data = line[5:].strip()
            if data == "[DONE]":
                break
            try:
                chunk = json.loads(data)
            except ValueError:
                continue
            if "error" in chunk:
                raise LLMError(friendly_error(self.provider, self.model, 200, json.dumps({"error": chunk["error"]})))
            self.started = True
            usage = _normalize_usage(chunk.get("usage")) or usage
            for choice in chunk.get("choices") or []:
                finish = choice.get("finish_reason") or finish
                delta = choice.get("delta") or {}
                thought = delta.get("reasoning_content") or delta.get("reasoning")
                if isinstance(thought, str) and thought:
                    reasoning.append(thought)
                    self.on_delta("reasoning", {"text": thought})
                if delta.get("content"):
                    content.append(delta["content"])
                    self.on_delta("text", {"text": delta["content"]})
                for tc in delta.get("tool_calls") or []:
                    self._tool_delta(calls, tc)

        if not finish and self.should_stop():  # Stop closed the connection: cut off, not finished
            raise LLMCancelled("".join(content))

        tool_calls = [
            {"id": c["id"], "type": "function", "function": {"name": c["name"], "arguments": "".join(c["args"])}}
            for _, c in sorted(calls.items())
        ]
        return {
            "role": "assistant",
            "content": "".join(content),
            "reasoning_content": "".join(reasoning),
            "tool_calls": tool_calls or None,
            "usage": usage,
            "finish_reason": finish,
        }

    def _tool_delta(self, calls: dict, tc: dict) -> None:
        index = tc.get("index", 0)
        fn = tc.get("function") or {}
        call = calls.get(index)
        if call is None:
            call = calls[index] = {"id": tc.get("id") or f"call_{secrets.token_hex(4)}_{index}",
                                   "name": "", "args": [], "announced": False}
        if fn.get("name"):
            call["name"] = fn["name"]
        if call["name"] and not call["announced"]:
            call["announced"] = True
            self.on_delta("tool_start", {"id": call["id"], "name": call["name"]})
        args = fn.get("arguments")
        if args:
            if not isinstance(args, str):
                args = json.dumps(args)
            call["args"].append(args)
            self.on_delta("tool_args", {"id": call["id"], "delta": args})
