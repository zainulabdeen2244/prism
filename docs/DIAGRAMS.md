# PRISM — Diagrams

High-level flowcharts of how PRISM works. GitHub draws them from the Mermaid code below.
For the explanations behind them, see [ARCHITECTURE.md](ARCHITECTURE.md).

1. [System overview](#1-system-overview)
2. [What happens when you send a message](#2-what-happens-when-you-send-a-message)
3. [The agent loop](#3-the-agent-loop)
4. [New project: plan first](#4-new-project-plan-first)
5. [Choosing the AI provider](#5-choosing-the-ai-provider)
6. [Errors, retries and Stop](#6-errors-retries-and-stop)
7. [Live preview, self-check and auto-fix](#7-live-preview-self-check-and-auto-fix)
8. [Click-to-edit](#8-click-to-edit)
9. [Version history and restore](#9-version-history-and-restore)
10. [Data model](#10-data-model)
11. [Safety boundaries](#11-safety-boundaries)
12. [Folder map](#12-folder-map)

---

## 1. System overview

```mermaid
flowchart LR
    user(["👤 You"])

    subgraph browser["Browser · web/"]
        chat["Chat panel<br/>messages, steps, approvals"]
        ws["Workspace<br/>Files · Code · Preview"]
        settings["Settings<br/>model, thinking, theme"]
    end

    subgraph server["PRISM server · FastAPI · server/"]
        routes["REST + streaming routes"]
        guard["Preview guard<br/>preview_guard.py"]
        agent["Agent loop<br/>core/agent.py"]
        tools["Tools<br/>tools/*.py"]
        skills["Skills<br/>skills/*/SKILL.md"]
        llm["LLM router<br/>llm/router.py"]
    end

    subgraph disk["Your computer · data/"]
        db[("SQLite<br/>prism.db")]
        files[("Project files<br/>workspaces/&lt;id&gt;/")]
        vers[("Versions<br/>versions/&lt;id&gt;/&lt;n&gt;/")]
        cache[("Answer cache<br/>cache.db")]
    end

    subgraph cloud["AI providers"]
        glm["GLM"]
        oai["OpenAI"]
        gem["Gemini"]
        ds["DeepSeek"]
        orr["OpenRouter"]
    end

    user --> chat & ws & settings
    chat -- "message → event stream" --> routes
    ws -- "files, versions" --> routes
    ws -- "iframe on localhost" --> guard
    routes --> agent
    agent --> tools & skills
    agent --> llm
    llm --> glm & oai & gem & ds & orr
    agent --> db
    tools --> files
    agent --> vers
    llm -.-> cache
    guard --> files
```

---

## 2. What happens when you send a message

```mermaid
sequenceDiagram
    autonumber
    actor U as You
    participant UI as Chat panel
    participant API as routes_chat.py
    participant A as Agent (background thread)
    participant M as AI model
    participant T as Tools
    participant P as Preview

    U->>UI: "Build a to-do app"
    UI->>API: POST /api/chats/{id}/chat
    API->>A: start Run (one per project)
    API-->>UI: streaming events (NDJSON)
    loop until the model answers in plain text
        A->>M: system prompt + history + file list + tools
        M-->>A: thinking, text, tool calls (streamed)
        A-->>UI: reasoning_delta · text_delta · tool_start
        opt a tool call
            A->>T: write_file / edit_file / bash / find_images …
            T-->>A: result
            A-->>UI: tool_result · files_changed
            UI->>P: reload preview
        end
    end
    A->>A: save a version (if files changed)
    A-->>UI: version_saved · done
    UI->>P: fresh reload → self-check
```

---

## 3. The agent loop

```mermaid
flowchart TD
    start(["User message"]) --> save["Save message to SQLite"]
    save --> plan{"New, empty project<br/>and a build request?"}
    plan -- yes --> notools["Send WITHOUT tools<br/>→ model replies with a plan"]
    plan -- no --> tools["Send WITH tool schemas"]
    notools --> llmcall
    tools --> llmcall["Call the model<br/>(stream reply)"]
    llmcall --> stop1{"Stop pressed?"}
    stop1 -- yes --> stopped(["done: stopped"])
    stop1 -- no --> kind{"Reply has<br/>tool calls?"}
    kind -- no --> inbox{"New message<br/>waiting?"}
    inbox -- yes --> llmcall
    inbox -- no --> done(["done: complete"])
    kind -- yes --> each["For each tool call"]
    each --> appr{"bash and<br/>'Ask before commands'?"}
    appr -- yes --> ask["Ask the user<br/>Approve / Deny"]
    appr -- no --> run
    ask --> run["Run the tool<br/>(inside the sandbox)"]
    run --> record["Save result · emit events"]
    record --> steps{"Step limit<br/>reached?"}
    steps -- no --> llmcall
    steps -- yes --> limit(["done: step_limit"])
```

---

## 4. New project: plan first

```mermaid
flowchart LR
    a["'Build me a recipe box'"] --> b{"Project has files?"}
    b -- yes --> build["Normal turn<br/>(tools on)"]
    b -- no --> c{"Says 'Build it' /<br/>'just build'?"}
    c -- yes --> build
    c -- no --> d["Plan turn<br/>(tools off, enforced in code)"]
    d --> e["Plan card with<br/>'Build it' button"]
    e -- click --> build
```

---

## 5. Choosing the AI provider

```mermaid
flowchart TD
    pick["Settings → Model<br/>e.g. gemini:gemini-flash-latest"] --> req["Chat request carries the model id"]
    req --> valid{"On the menu?<br/>(provider has a key)"}
    valid -- no --> def["Use the default<br/>PRISM_MODEL"]
    valid -- yes --> split
    def --> split["split 'provider:model'<br/>(bare name = GLM)"]
    split --> cache{"Same request<br/>answered before?"}
    cache -- yes --> replay(["Replay from cache.db"])
    cache -- no --> client["OpenAI-compatible client<br/>+ provider quirks"]
    client --> g["GLM · api.z.ai"]
    client --> o["OpenAI · api.openai.com"]
    client --> ge["Gemini · generativelanguage.googleapis.com"]
    client --> d["DeepSeek · api.deepseek.com"]
    client --> r["OpenRouter · openrouter.ai"]
```

| Provider | Key in `.env` | Thinking setting sent as | Extra |
|---|---|---|---|
| GLM | `GLM_API_KEY` | `reasoning_effort` | `tool_stream` (tool arguments stream live) |
| OpenAI | `OPENAI_API_KEY` | `reasoning_effort` | usage in stream |
| Gemini | `GEMINI_API_KEY` | `reasoning_effort` | usage in stream |
| DeepSeek | `DEEPSEEK_API_KEY` | not sent (the model decides) | usage in stream |
| OpenRouter | `OPENROUTER_API_KEY` | `reasoning: {effort}` | usage in stream |

---

## 6. Errors, retries and Stop

```mermaid
flowchart TD
    send["Send request"] --> resp{"Response"}
    resp -- "200" --> stream["Stream the reply"]
    resp -- "400 naming an optional field<br/>(e.g. reasoning_effort)" --> drop["Remove that field,<br/>send again"]
    drop --> send
    resp -- "no credit · bad key ·<br/>unknown model" --> fatal(["Fail at once,<br/>plain-words message"])
    resp -- "busy / overloaded<br/>429 · 5xx" --> retry{"Tries left?<br/>(max 2 retries)"}
    retry -- yes --> wait["Wait (Retry-After or 2s, 4s)<br/>Stop cuts it short"]
    wait --> send
    retry -- no --> busy(["'Provider is busy,<br/>try again in a minute'"])
    stream --> watch["Stop watcher closes the<br/>connection if Stop is pressed"]
    watch --> ok(["Reply"])
```

---

## 7. Live preview, self-check and auto-fix

```mermaid
sequenceDiagram
    participant UI as PRISM page (127.0.0.1)
    participant F as Preview iframe (localhost)
    participant Pr as probe.js (injected)
    participant Ch as Chat

    Note over UI,F: Different hostnames = different origins.<br/>The built app cannot touch PRISM's page or API.
    UI->>F: load /preview/{project}/ (after the reply ends)
    F->>Pr: probe.js added to HTML in the preview only
    Pr->>Pr: collect script errors, failed images/files,<br/>console errors (until load + 1.2 s)
    Pr-->>UI: postMessage {errors}
    UI->>Ch: show "Checked: all good" or the errors
    alt errors and auto-fix on and not already a fix
        Ch->>Ch: send "The preview shows these problems…"
    end
```

---

## 8. Click-to-edit

```mermaid
flowchart LR
    a["Select button"] --> b["Preview shows outline<br/>under the cursor"]
    b --> c["Click an element"]
    c --> d["probe.js sends selector,<br/>tag, text, HTML"]
    d --> e["Chip above the message box"]
    e --> f["'Make this bigger'"]
    f --> g["Message + selected-element block<br/>→ agent edits only that element"]
```

---

## 9. Version history and restore

```mermaid
flowchart TD
    first["First file change in a project"] --> v0["Save v0 'Start'<br/>(project before PRISM touched it)"]
    reply["Every reply that changed files"] --> vn["Save vN (full copy)"]
    vn --> prune{"More than 30<br/>versions?"}
    prune -- yes --> del["Delete the oldest<br/>(v0 always kept)"]
    restore["Restore vK"] --> before["Save 'Before restoring vK'"]
    before --> clear["Clear project files<br/>(keeps node_modules, .git)"]
    clear --> copy["Copy vK back"]
    copy --> ok{"Every file<br/>replaced?"}
    ok -- yes --> after(["Save 'Restored vK'"])
    ok -- no --> warn(["Tell the user which file is locked<br/>and how to undo"])
```

---

## 10. Data model

```mermaid
erDiagram
    PROJECTS ||--o{ CHATS : has
    CHATS ||--o{ MESSAGES : has
    PROJECTS ||--o{ VERSIONS : has
    PROJECTS ||--o{ USAGE : records

    PROJECTS {
        text id PK "12 hex chars = workspace folder"
        text name
        text created_at
        text updated_at
    }
    CHATS {
        text id PK
        text project_id FK
        text title
    }
    MESSAGES {
        int id PK
        text chat_id FK
        text role "user | assistant | tool"
        text content
        text tool_calls "JSON (assistant)"
        text tool_call_id "tool results"
        int is_error
    }
    VERSIONS {
        int id PK
        text project_id FK
        int number
        text title
        int message_id "the request that made it"
        int files
    }
    USAGE {
        int id PK
        text project_id
        text model "provider:model"
        int prompt
        int cached
        int completion
    }
```

---

## 11. Safety boundaries

```mermaid
flowchart TB
    subgraph trusted["PRISM (trusted)"]
        ui["PRISM page<br/>127.0.0.1:8000"]
        api["/api/* routes"]
    end
    subgraph untrusted["Generated app (untrusted)"]
        app["Preview<br/>localhost:8000/preview/…"]
    end
    subgraph agentside["What the agent can reach"]
        sb["Sandbox: project folder only<br/>no '..', no absolute paths, no symlink escape"]
        sh["bash: project folder, timeout,<br/>process-tree kill, approval"]
        net["web_fetch: http(s) only,<br/>no private / loopback IPs"]
    end

    ui --> api
    app -. "403: preview host may only<br/>load /preview and /__prism" .-x api
    app -. "different origin:<br/>no access to PRISM's page" .-x ui
    api --> sb & sh & net
    keys[".env with API keys<br/>(never committed)"] --> api
```

---

## 12. Folder map

```mermaid
flowchart LR
    root["prism/"] --> main["main.py · config.py · run.bat"]
    root --> core["core/<br/>agent · prompts · sandbox · skills<br/>versions · workspace · images"]
    root --> llmd["llm/<br/>providers · openai_compat · router · cache"]
    root --> mem["memory/<br/>db (SQLite) · history (compaction)"]
    root --> srv["server/<br/>app · state · routes_* · preview_guard"]
    root --> tl["tools/<br/>one file per tool + registry"]
    root --> sk["skills/<br/>one folder per skill (SKILL.md)"]
    root --> web["web/<br/>index.html · css · js · vendor"]
    root --> tests["tests/<br/>unit + e2e (Playwright)"]
    root --> docs["docs/<br/>PRD · ARCHITECTURE · DESIGN · DIAGRAMS"]
```
