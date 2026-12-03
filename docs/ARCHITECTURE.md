# PRISM — Architecture

PRISM is a local web app: a Python server (FastAPI) on your computer, a browser UI, and an AI
model from the provider you choose. One AI agent writes plain HTML/CSS/JS into a project folder,
and the Preview shows the result live. Flowcharts of everything below are in
[DIAGRAMS.md](DIAGRAMS.md).

```mermaid
flowchart LR
    B["Browser UI<br/>web/"] <-- "REST + NDJSON stream" --> S["FastAPI server<br/>server/"]
    S --> A["Agent loop<br/>core/agent.py"]
    A <--> L["LLM router<br/>llm/"]
    L <--> P["GLM · OpenAI · Gemini<br/>DeepSeek · OpenRouter"]
    A --> T["Tools<br/>tools/"]
    T --> W[("data/workspaces/&lt;project&gt;/")]
    A --> D[("data/prism.db")]
    B -- "iframe" --> W
```

## Layers

| Layer | Folder | What it does |
|---|---|---|
| UI | `web/` | Plain JS modules + Preact/htm, no build step. Chat (`js/chat/`), workspace with file tree, Monaco editor and preview (`js/workspace.js`, `js/filetree.js`), settings, sidebar. |
| Server | `server/` | FastAPI routes for projects, chats, files, versions, chat streaming and the preview. `state.py` holds the shared objects. `preview_guard.py` separates the PRISM page from previewed apps. |
| Agent | `core/agent.py` | One loop per user message, in a background thread: call the model, run its tool calls, repeat until it answers in plain text. |
| Prompting | `core/prompts.py`, `memory/history.py` | A fixed system prompt (so provider prompt caches keep hitting), a compact file list, and history compaction (old tool output and file contents are shortened). |
| LLM | `llm/` | `providers.py` (the provider table), `openai_compat.py` (one streaming client for all of them), `router.py` (picks the provider from the model id), `cache.py` (answers identical requests from disk). |
| Tools | `tools/` | One file per tool, discovered automatically: `read_file`, `write_file`, `edit_file`, `manage_files`, `search_files`, `bash`, `web_search`, `web_fetch`, `find_images`, `load_skill`. |
| Skills | `skills/` | Playbooks (`SKILL.md`) the agent can load when a task needs them (UI engineering, debugging, security…). Only their names and one-line descriptions are in the prompt. |
| Storage | `memory/db.py`, `core/versions.py` | SQLite for projects, chats, messages, versions and token usage; full file copies for versions. |

## One message, step by step

1. The UI sends `POST /api/chats/{chat_id}/chat` with the text and the settings (model,
   thinking level, ask-before-commands…). Only one reply runs per project at a time.
2. `routes_chat.py` creates a `Run` and starts `Agent.run_turn` in a thread. The response is an
   NDJSON stream of the run's events.
3. The agent saves the message and decides the turn type:
   - **Plan turn**: the first build request in an empty project is sent without tools, so the
     model can only answer with a plan. "Build it" (or "just build") skips this.
   - **Chat turn**: no build words and no files, so tools are left out to save tokens.
   - **Build turn**: everything else, with all tool schemas.
4. It sends the system prompt, the compacted history and the file list to the model through the
   router. Thinking, text and tool-call arguments stream back as events.
5. For each tool call it runs the tool inside the sandbox (bash waits for approval if that is on),
   saves the result and emits `tool_result` / `files_changed`. Before the first change, version 0
   is saved.
6. Steps 4 and 5 repeat until the model replies with plain text, the user presses Stop, or
   `PRISM_MAX_STEPS` is reached. Messages typed meanwhile are read at the next step (Ctrl+Enter
   reads them right away).
7. If files changed, a new version is saved. The UI reloads the preview once more and the
   self-check reports errors. With auto-fix on, PRISM fixes them once on its own.

## Events (server → UI)

`llm_start`, `reasoning_delta`, `text_delta`, `tool_start`, `tool_args_delta`, `tool_call`,
`approval_request`, `tool_result`, `files_changed`, `llm_done` (token usage), `version_saved`,
`interrupt_queued` / `_delivered` / `_returned`, `error`, `done` (reason: complete, stopped,
error, step_limit).

## AI providers

All supported providers speak the OpenAI Chat Completions format, so one client serves them all.
A model id is `provider:model` (`gemini:gemini-flash-latest`); a bare name means GLM, so settings
saved by older versions still work.

- **Keys** come from `prism/.env` or the system environment. Only providers with a key are
  offered in Settings.
- **Model lists** default to `llm/providers.py` and can be replaced per provider with
  `<PROVIDER>_MODELS=` in `.env`. Providers rename models often.
- **Quirks** live in the provider table: how "Thinking" is sent, GLM's `tool_stream`, usage in
  the stream. If a model refuses an optional field (400 naming it), the client removes the field
  and sends the request again.
- **Errors**: no credit, a bad key or an unknown model fail at once with a plain-words message.
  Busy or overloaded responses are retried twice, honouring `Retry-After`. Stop works at any
  moment, including during waits.

## Data

```
data/
├── prism.db                 projects, chats, messages, versions, usage
├── cache.db                 saved answers (24 h)
├── workspaces/<project>/    the app's files (the preview serves these)
└── versions/<project>/<n>/  a full copy per version (newest 30 + v0)
```

Messages are stored in the OpenAI format (role, content, tool_calls, tool_call_id) so history
replays exactly. The project id (12 hex characters) is also its folder name.

## API

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/config` | default model, model menu, providers with keys, tools, skills |
| GET/POST | `/api/projects` | list / create projects |
| PATCH/DELETE | `/api/projects/{id}` | rename / delete |
| GET | `/api/projects/{id}/download` | the app as a `.zip` |
| POST | `/api/projects/{id}/chats` | new chat |
| PATCH/DELETE | `/api/chats/{id}` | rename / delete a chat |
| GET | `/api/chats/{id}/messages` | chat history for the UI |
| POST | `/api/chats/{id}/chat` | run the agent (NDJSON stream) |
| POST | `/api/chats/{id}/stop` · `/approve` · `/interrupt` · `/interrupt/cancel` | control a running reply |
| GET | `/api/chats/{id}/status` | is a reply running? |
| GET | `/api/projects/{id}/files` · `/tree` | file list / tree with folders |
| GET/PUT/DELETE | `/api/projects/{id}/file?path=` | read / save / delete a file |
| POST/DELETE | `/api/projects/{id}/folder` · POST `/move` | folders, rename / move |
| POST | `/api/projects/{id}/attachments` | upload images to `assets/` |
| GET | `/api/projects/{id}/versions` · POST `/versions/{n}/restore` | version history |
| GET | `/api/usage` | token usage per project |
| GET | `/api/image-search` · `/api/wiki` · `/api/street-route` | data for interactive chat cards |
| GET | `/preview/{id}/{path}` | the generated app (preview host only) |

## Safety boundaries

- **Sandbox**: every path from the agent or the UI goes through `core/sandbox.py`: no `..`, no
  absolute paths, no symlinks leading out of the project.
- **bash**: runs in the project folder with a timeout, kills the whole process tree, caps output,
  and asks for approval by default. It is not an OS-level sandbox.
- **web_fetch**: http(s) only; loopback and private addresses are blocked, also after redirects.
- **Preview isolation**: PRISM runs on `127.0.0.1`, previews on `localhost`. Different origins
  keep the app's scripts away from PRISM's page, and `preview_guard.py` answers only `/preview`
  and `/__prism` on `localhost`, so a built app cannot call PRISM's API.
- **Keys**: `.env` is in `.gitignore`. Keys never reach the browser; `/api/config` only says
  which providers have one.

## Tests

- `tests/` (pytest): sandbox, tools, agent loop with a fake model, history compaction, providers
  (request shapes, routing, errors), versions, the preview guard.
- `tests/e2e/` (Playwright, `PRISM_E2E=1`): the real UI driven in Chrome, using a recorded model
  reply (`PRISM_REPLAY`), so no tokens are spent.
