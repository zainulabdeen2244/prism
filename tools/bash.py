"""Run a shell command inside the project folder.

Safety model (honest version): the command runs with the project folder as its
working directory, a timeout, capped output and no stdin, and by default the
user must approve it in the UI first. It is NOT a full OS sandbox: an approved
command can still reach files outside the project, which is why approval is on.
"""

import os
import signal
import subprocess

import config
from core.workspace import MAX_CHANGED, changes_line, diff, state

from .base import Tool, ToolContext, ToolError, ToolResult

MAX_OUTPUT_CHARS = 20_000


def _kill_tree(proc: subprocess.Popen) -> None:
    """Kill the command and everything it spawned (so nothing is left running)."""
    try:
        if os.name == "nt":
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)], capture_output=True)
        else:
            os.killpg(proc.pid, signal.SIGKILL)
    except (OSError, ProcessLookupError):
        proc.kill()


class Bash(Tool):
    name = "bash"
    # Environment facts live here (sent only with tools), not in the system prompt.
    description = (f"Git Bash on Windows, in the project folder ({config.BASH_TIMEOUT}s limit). Only when really needed; "
                   "not for reading/searching files (read_file with start/end, search_files). Folders/moves: manage_files. "
                   "No zip/python3; node works. The Download button zips the project.")
    parameters = {"command": {"type": "string", "description": "Command"}}
    required = ["command"]

    def run(self, ctx: ToolContext, command: str) -> ToolResult:
        if not config.BASH_PATH:
            raise ToolError("bash is not available on this machine (install Git for Windows).")
        if not command.strip():
            raise ToolError("command must not be empty")
        if not ctx.approve(self.name, command):
            return ToolResult(False, "The user denied running this command.")

        env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "PAGER": "cat", "CI": "1"}
        popen_kwargs = {}
        if os.name == "nt":
            popen_kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
        else:
            popen_kwargs["start_new_session"] = True

        before = state(ctx.workspace)
        proc = subprocess.Popen(
            [config.BASH_PATH, "-c", command],
            cwd=ctx.workspace,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=env,
            **popen_kwargs,
        )
        try:
            output, _ = proc.communicate(timeout=config.BASH_TIMEOUT)
            timed_out = False
        except subprocess.TimeoutExpired:
            _kill_tree(proc)
            try:
                output, _ = proc.communicate(timeout=5)
            except subprocess.TimeoutExpired:
                output = ""
            timed_out = True

        output = output or ""
        created, modified, deleted = diff(before, state(ctx.workspace))
        changed = (created + modified + deleted)[:MAX_CHANGED]
        note = changes_line(created, modified, deleted)
        if len(output) > MAX_OUTPUT_CHARS:
            output = output[:MAX_OUTPUT_CHARS] + "\n[...output truncated...]"
        if note:
            output = f"{output.rstrip()}\n{note}"
        if timed_out:
            return ToolResult(False, f"Timed out after {config.BASH_TIMEOUT}s and was stopped.\n{output}", changed)
        return ToolResult(proc.returncode == 0, f"exit code {proc.returncode}\n{output}".rstrip(), changed)
