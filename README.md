<p align="center">
  <img src="web/assets/brand/prism-logo-on-black.png" alt="PRISM" width="360" />
</p>

<h1 align="center">PRISM — AI App Builder</h1>

<p align="center">
  Describe an app in plain words. An AI agent plans it, builds it and shows it live.<br/>
  Runs on your own computer · Python + FastAPI · GLM, OpenAI, Gemini, DeepSeek or OpenRouter
</p>

---

## What is PRISM?

PRISM is a **no-code AI app builder**. You chat with it ("a recipe box with categories and
photos"), it proposes a plan, and after you click **Build it** an AI agent writes the HTML, CSS
and JavaScript into a project folder on your computer. You watch the code being written and the
app appear in a live preview, then keep refining it by chatting, or by clicking an element in the
preview and saying what to change.

- **Chat** that shows every step: files written, commands run (with your approval), photos found.
- **Live preview** on desktop, tablet and phone sizes, with a self-check that finds errors and
  fixes them.
- **Code tab** with a file tree and the Monaco editor; code streams in while the AI writes it.
- **Version history** after every change, so you can always go back.
- **Projects and chats** saved locally (SQLite); download any app as a `.zip`.
- **Your choice of AI**: GLM, OpenAI (ChatGPT), Google Gemini, DeepSeek or OpenRouter, free
  models included.

## How it works

```mermaid
flowchart LR
    U(["👤 You"]) -- "describe / refine" --> C["Chat panel"]
    C -- "message" --> A["AI agent<br/>(one loop per message)"]
    A <-- "prompt · reply · tool calls" --> M["AI model<br/>GLM · OpenAI · Gemini<br/>DeepSeek · OpenRouter"]
    A -- "write / edit files" --> F[("Project folder")]
    F -- "served to" --> P["Live preview"]
    P -- "errors found" --> C
    A -- "after each change" --> V[("Version history")]
    P --> U
```

```mermaid
flowchart TD
    start(["Your message"]) --> plan{"New empty project?"}
    plan -- yes --> p["Reply with a plan<br/>(no tools)"] --> ok{"Build it?"}
    ok -- yes --> loop
    plan -- no --> loop["Ask the model"]
    loop --> tools{"Tool calls?"}
    tools -- yes --> run["Run tools in the sandbox<br/>write_file · edit_file · bash · find_images …"]
    run --> loop
    tools -- no --> done["Answer + save a version"]
    done --> check["Preview reloads → self-check"]
    check -- errors --> fix["Fix automatically (once)"] --> loop
    check -- all good --> end_(["Done"])
```

More diagrams (agent loop, provider routing, errors and retries, preview isolation, versions,
data model, safety): **[docs/DIAGRAMS.md](docs/DIAGRAMS.md)**.

## Quick start

Requirements: Python 3.10+ and a key from at least one AI provider.

```bat
git clone https://github.com/zainulabdeen2244/prism.git
cd prism
copy .env.example .env
REM open .env and paste your key (see the table below)
run.bat
```

On macOS / Linux: `cp .env.example .env`, then `pip install -r requirements.txt && python main.py`.

PRISM opens at **http://127.0.0.1:8000**.

## Choose your AI provider

Put the key of **any** provider in `.env`. Only providers with a key appear in
**Settings → Model**, and you can switch at any time.

| Provider | `.env` key | Get a key | Free option |
|---|---|---|---|
| GLM (Z.ai) | `GLM_API_KEY` | [z.ai](https://z.ai/manage-apikey/apikey-list) | `glm-4.5-flash`, `glm-4.7-flash` |
| OpenAI (ChatGPT) | `OPENAI_API_KEY` | [platform.openai.com](https://platform.openai.com/api-keys) | — |
| Google Gemini | `GEMINI_API_KEY` | [aistudio.google.com](https://aistudio.google.com/apikey) | free tier |
| DeepSeek | `DEEPSEEK_API_KEY` | [platform.deepseek.com](https://platform.deepseek.com/api_keys) | — |
| OpenRouter | `OPENROUTER_API_KEY` | [openrouter.ai](https://openrouter.ai/keys) | models ending in `:free` |

Models are written as `provider:model`, for example `gemini:gemini-flash-latest`. Providers rename
models often; set the ones your account offers with `GLM_MODELS=`, `OPENAI_MODELS=`,
`GEMINI_MODELS=`, `DEEPSEEK_MODELS=` or `OPENROUTER_MODELS=`, and the default with
`PRISM_MODEL=`.

> **Your keys stay on your computer.** `.env` is listed in `.gitignore` and never committed.
> Keys are never sent to the browser.

## Using PRISM

1. **New project** in the sidebar, then describe the app.
2. Read the plan and click **Build it** (or say "just build it").
3. Watch the steps in the chat, the code in **Code** and the app in **Preview**.
4. Refine: "make the buttons rounder", or click **Select**, click an element, and describe the change.
5. Press **Esc** to stop. Enter queues a message for PRISM's next step; Ctrl+Enter interrupts.
6. Click a version chip (`v3`) to go back to that point; download the app as `.zip`.

## Project structure

```
prism/
├── main.py            entry point (starts the server, opens the browser)
├── config.py          settings from .env
├── core/              agent loop, prompts, sandbox, skills, versions, workspace, photo search
├── llm/               providers.py · openai_compat.py · router.py · cache.py
├── memory/            SQLite (projects, chats, messages, versions, usage) · history compaction
├── server/            FastAPI app, routes, preview guard
├── tools/             one file per tool, auto-discovered
├── skills/            one folder per skill (SKILL.md), loaded on demand
├── web/               the UI (plain JS modules, no build step)
├── tests/             pytest unit tests + Playwright end-to-end tests
└── docs/              PRD · ARCHITECTURE · DESIGN · DIAGRAMS
```

## Documentation

| Document | What's inside |
|---|---|
| [docs/PRD.md](docs/PRD.md) | The idea, users, goals, user stories, requirements |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | Layers, one message step by step, providers, data, API, safety |
| [docs/DIAGRAMS.md](docs/DIAGRAMS.md) | Flowcharts and diagrams of the whole system |
| [docs/DESIGN.md](docs/DESIGN.md) | UI principles, design tokens, panels |

## Extend PRISM

**Add a tool**: create `tools/my_tool.py`; it is discovered and offered to the model on restart.

```python
from .base import Tool, ToolContext, ToolResult

class MyTool(Tool):
    name = "my_tool"
    description = "What it does (the model reads this)."
    parameters = {"text": {"type": "string"}}
    required = ["text"]

    def run(self, ctx: ToolContext, text: str) -> ToolResult:
        return ToolResult(True, text.upper())
```

**Add a skill**: create `skills/my-skill/SKILL.md`:

```markdown
---
name: my-skill
description: When the agent should use this skill.
---
# Instructions...
```

**Add a provider**: any OpenAI-compatible API is one entry in `llm/providers.py`.

## Safety

- Every file path goes through `core/sandbox.py`: no `..`, no absolute paths, no symlink escapes.
- `bash` runs in the project folder with a timeout, kills the whole process tree and, by default,
  asks you to approve each command. It is not a full OS sandbox.
- `web_fetch` blocks localhost and private-network addresses.
- Built apps run on a separate origin (`localhost`), and that origin cannot call PRISM's API.

## Configuration (`.env`)

| Variable | Default | |
|---|---|---|
| `GLM_API_KEY` … `OPENROUTER_API_KEY` | — | at least one is required |
| `PRISM_MODEL` | `glm:glm-4.5-flash` | default model (`provider:model`) |
| `<PROVIDER>_MODELS` | built-in list | models shown in Settings |
| `<PROVIDER>_BASE_URL` | official endpoint | e.g. GLM China: `https://open.bigmodel.cn/api/paas/v4` |
| `PRISM_REASONING_EFFORT` | `low` | `low` or `high` thinking |
| `PRISM_LLM_TIMEOUT` | `180` | longest silence (seconds) while streaming |
| `TAVILY_API_KEY` | — | optional; without it web search uses DuckDuckGo |
| `PEXELS_API_KEY` | — | optional; better photos for built apps |
| `PRISM_MAX_STEPS` | `25` | model round trips per message |
| `PRISM_KEEP_VERSIONS` | `30` | versions kept per project (plus v0) |
| `PRISM_ASK_BEFORE_BASH` | `true` | default for "Ask before commands" |
| `PRISM_PORT` | `8000` | |

## Tests

```bat
python -m pytest                      &REM unit tests (no network, no tokens)
set PRISM_E2E=1 && python -m pytest tests/e2e   &REM browser tests (Playwright + Chrome, recorded replies)
```
