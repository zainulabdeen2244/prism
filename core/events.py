"""Events the agent streams to the UI (one JSON object per line).

Types, in the order they usually arrive for one model step:
  llm_start         {step}                         request sent; waiting for the first token
  reasoning_delta   {text}                         the model's thinking, streamed
  text_delta        {text}                         visible answer text, streamed
  tool_start        {id, name}                     the model started writing a tool call
  tool_args_delta   {id, delta}                    more of that call's JSON arguments
  llm_done          {usage}                        reply complete: {prompt, cached, completion, from_cache}
  tool_call         {id, name, summary}            the tool is about to run
  approval_request  {approval_id, call_id, tool, summary}   waiting for the user to approve
  tool_result       {id, name, ok, output}         tool finished (output truncated)
  files_changed     {paths}                        workspace files were modified
  interrupt_queued     {id, text, urgent}          the user sent a message while PRISM works
  interrupt_delivered  {id}                        ...the agent has now read it
  interrupt_cancelled  {id}                        ...or the user took it back
  interrupt_returned   {id, text}                  ...or the turn ended first (the UI sends it next)
  error             {message}
  done              {reason}                       complete | stopped | step_limit | error
"""

UI_OUTPUT_LIMIT = 2_000


def event(type_: str, **data) -> dict:
    return {"type": type_, **data}


def summarize_args(name: str, args: dict) -> str:
    """Short human label for a tool call, shown as a chip in the chat."""
    for key in ("path", "command", "query", "url", "name"):
        if isinstance(args.get(key), str):
            value = args[key].replace("\n", " ")
            return value if len(value) <= 80 else value[:77] + "..."
    return ""


def truncate(text: str, limit: int = UI_OUTPUT_LIMIT) -> str:
    return text if len(text) <= limit else text[:limit] + f"\n[...{len(text) - limit} more chars...]"


MERGEABLE = {"text_delta": "text", "reasoning_delta": "text", "tool_args_delta": "delta"}


def merge_deltas(events: list[dict]) -> list[dict]:
    """Joins consecutive deltas of the same kind (and the same tool call) into one event."""
    out: list[dict] = []
    for ev in events:
        key = MERGEABLE.get(ev["type"])
        prev = out[-1] if out else None
        if key and prev and prev["type"] == ev["type"] and prev.get("id") == ev.get("id"):
            out[-1] = {**prev, key: prev[key] + ev[key]}
        else:
            out.append(ev)
    return out
