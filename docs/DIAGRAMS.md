# PRISM — Diagrams

High-level flowcharts of how PRISM works. Each image links to its Mermaid source in
[docs/diagrams/](diagrams/); edit a `.mmd` file and re-render it (for example at mermaid.live).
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

<p align="center"><img src="images/system-overview.png" alt="System overview" /></p>

<sub>Diagram source: <a href="diagrams/system-overview.mmd">diagrams/system-overview.mmd</a></sub>

---

## 2. What happens when you send a message

<p align="center"><img src="images/send-a-message.png" alt="Send a message" /></p>

<sub>Diagram source: <a href="diagrams/send-a-message.mmd">diagrams/send-a-message.mmd</a></sub>

---

## 3. The agent loop

<p align="center"><img src="images/agent-loop.png" width="420" alt="Agent loop" /></p>

<sub>Diagram source: <a href="diagrams/agent-loop.mmd">diagrams/agent-loop.mmd</a></sub>

---

## 4. New project: plan first

<p align="center"><img src="images/plan-first.png" alt="Plan first" /></p>

<sub>Diagram source: <a href="diagrams/plan-first.mmd">diagrams/plan-first.mmd</a></sub>

---

## 5. Choosing the AI provider

<p align="center"><img src="images/provider-routing.png" width="560" alt="Provider routing" /></p>

<sub>Diagram source: <a href="diagrams/provider-routing.mmd">diagrams/provider-routing.mmd</a></sub>

| Provider | Key in `.env` | Thinking setting sent as | Extra |
|---|---|---|---|
| GLM | `GLM_API_KEY` | `reasoning_effort` | `tool_stream` (tool arguments stream live) |
| OpenAI | `OPENAI_API_KEY` | `reasoning_effort` | usage in stream |
| Gemini | `GEMINI_API_KEY` | `reasoning_effort` | usage in stream |
| DeepSeek | `DEEPSEEK_API_KEY` | not sent (the model decides) | usage in stream |
| OpenRouter | `OPENROUTER_API_KEY` | `reasoning: {effort}` | usage in stream |

---

## 6. Errors, retries and Stop

<p align="center"><img src="images/errors-retries-stop.png" alt="Errors retries stop" /></p>

<sub>Diagram source: <a href="diagrams/errors-retries-stop.mmd">diagrams/errors-retries-stop.mmd</a></sub>

---

## 7. Live preview, self-check and auto-fix

<p align="center"><img src="images/preview-self-check.png" alt="Preview self check" /></p>

<sub>Diagram source: <a href="diagrams/preview-self-check.mmd">diagrams/preview-self-check.mmd</a></sub>

---

## 8. Click-to-edit

<p align="center"><img src="images/click-to-edit.png" alt="Click to edit" /></p>

<sub>Diagram source: <a href="diagrams/click-to-edit.mmd">diagrams/click-to-edit.mmd</a></sub>

---

## 9. Version history and restore

<p align="center"><img src="images/versions.png" width="560" alt="Versions" /></p>

<sub>Diagram source: <a href="diagrams/versions.mmd">diagrams/versions.mmd</a></sub>

---

## 10. Data model

<p align="center"><img src="images/data-model.png" alt="Data model" /></p>

<sub>Diagram source: <a href="diagrams/data-model.mmd">diagrams/data-model.mmd</a></sub>

---

## 11. Safety boundaries

<p align="center"><img src="images/safety-boundaries.png" alt="Safety boundaries" /></p>

<sub>Diagram source: <a href="diagrams/safety-boundaries.mmd">diagrams/safety-boundaries.mmd</a></sub>

---

## 12. Folder map

<p align="center"><img src="images/folder-map.png" width="420" alt="Folder map" /></p>

<sub>Diagram source: <a href="diagrams/folder-map.mmd">diagrams/folder-map.mmd</a></sub>
