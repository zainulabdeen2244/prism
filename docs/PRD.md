# PRISM — Product Requirements

## Idea

A no-code AI app builder that runs on your own computer, written in Python. You describe an app
in plain language; one AI agent plans it, writes it as static web files and shows it live; you
refine it by chatting. You choose the AI provider: GLM, OpenAI, Gemini, DeepSeek or OpenRouter.

## Users

- People who want a working web app or prototype without writing code.
- Students who want to see how an AI coding agent works inside (every step is visible).

## Goals

1. A working, good-looking app from one short description.
2. Refinement through chat, including "click this element and change it".
3. Chat, code and live preview side by side, with live code while it is written.
4. Projects with several chats, persisted history, files and version history.
5. The AI cannot touch anything outside the project folder; the built app cannot touch PRISM.
6. Works with the provider the user already has, including free models.

## Non-goals

Multi-agent swarms, accounts and login, hosting and deployment, backend or database apps,
npm build steps.

## User stories

| # | As a user I want to… | So that… |
|---|---|---|
| 1 | describe "a recipe box" and get a plan first | I can agree before anything is built |
| 2 | see the app running after "Build it" | I get an app without coding |
| 3 | say "make the header bigger", or click the header and say it | I can refine without code |
| 4 | browse the files and watch the code being written | I can learn and check |
| 5 | edit code by hand and save | I can make small fixes |
| 6 | preview on desktop, tablet and phone sizes | I can check every screen size |
| 7 | have PRISM notice and fix errors in the preview | broken apps fix themselves |
| 8 | go back to an earlier version | a bad change is never final |
| 9 | keep several projects and chats | work isn't lost |
| 10 | download the app as `.zip` | I can host it anywhere |
| 11 | stop PRISM and approve terminal commands | I stay in control |
| 12 | pick GLM, OpenAI, Gemini, DeepSeek or OpenRouter | I can use the key I have |

## Requirements

- Runs locally with one command (`run.bat` or `python main.py`).
- Any of five providers through their OpenAI-compatible APIs; keys in `.env` (never committed);
  only providers with a key appear in Settings.
- Clear errors for no credit, bad key, unknown model and busy provider; Stop works at any time.
- Agent loop bounded by `PRISM_MAX_STEPS`; new projects start with a plan.
- Tools: read, write, edit, manage and search files, bash (with approval), web search, web fetch,
  photo search, load skill.
- Every path checked by the sandbox; preview served from a separate origin.
- Version after every reply that changes files (newest 30 kept), restorable.

## Success criteria

From an empty project, a short description plus "Build it" produces a working, styled app that
updates live in the Preview, passes the self-check, and is still there after restarting PRISM,
using any one configured provider.
