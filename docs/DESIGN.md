# PRISM — UI Design

Calm and precise: neutral greys with one accent, colour only for status, and a strict size
system so every control lines up.

```
┌───────────┬──────────────────────────┬─────────────────────────────────────────┐
│ ◆ PRISM   │ Chat                     │ [Code] [Preview]   ▭ ▯ ▯  ⟳  ↗  Select │
│           │                          │ ┌─────────────────────────────────────┐ │
│ Projects  │  Hi! I'm PRISM 👋         │ │                                     │ │
│  ▸ Todo   │  Tell me what to build…  │ │        your app (live preview)      │ │
│  ▸ Bakery │                          │ │                                     │ │
│   chats   │  ● Wrote index.html      │ │                                     │ │
│           │  ● Wrote app.js          │ │                                     │ │
│           │  ✓ Checked: all good  v3 │ └─────────────────────────────────────┘ │
│ ⚙ Settings│ ┌──────────────────────┐ │                                         │
│           │ │ Describe a change…   │ │                                         │
└───────────┴─┴──────────────────────┴─┴─────────────────────────────────────────┘
```

## Principles

- **Neutral first.** Greys for surfaces and text, one near-black / near-white accent. Green,
  amber and red only mean ok, warning and error.
- **Fixed sizes.** Controls are 24, 28 or 32 px high; spacing follows a 4 px grid; three radii
  (6, 8, 12 px); one icon size per context.
- **Quiet text.** 12 / 13 / 14 / 16 px type scale. PRISM's replies read as plain text in the
  chat, not as boxed cards.
- **Show the work.** Each step (file written, command run, photos found) is one line in the
  chat; details open on click. Code streams into the editor while it is written.

## Tokens (`web/css/app.css`)

| Token | Light | Dark | Use |
|---|---|---|---|
| `--bg` | `#f2f2f2` | dark grey | page |
| `--surface` / `-2` / `-3` | white → light greys | dark greys | panels, inputs, hovers |
| `--text` / `-2` / `-3` | `#1f1f1f` / `#555` / `#8a8a8a` | light greys | primary, secondary, hints |
| `--accent` | `#2b2b2b` | `#e6e6e6` | primary buttons, focus |
| `--ok` / `--warn` / `--err` | `#1f7a4d` / `#a35400` / `#c62f33` | lighter tints | status only |
| `--h-xs` / `-sm` / `-md` | 24 / 28 / 32 px | | control heights |
| `--r-sm` / `-md` / `-lg` | 6 / 8 / 12 px | | radii |
| `--fs-xs` … `--fs-lg` | 12 / 13 / 14 / 16 px | | type scale |

## Chat panel

- Your messages on the right, PRISM's replies on the left as plain text (Markdown, sanitised).
- Interactive answers (plans, choices, photos, maps) render as OpenUI blocks without a frame.
- Steps show as compact lines; bash asks Approve / Deny inline.
- While PRISM works: Enter queues a message for its next step, Ctrl+Enter interrupts, Esc stops.
- After a build: "Checked: all good" or the preview's errors with a Fix button, plus a version
  chip (`v3`) that can restore that point.

## Workspace

- **Code**: file tree (folders, ⋯ menu, F2 rename, Delete, arrow keys) beside Monaco
  (textarea fallback offline). Ctrl+S saves.
- **Preview**: desktop, tablet and phone at their real sizes, scaled to fit, with rotate,
  reload, open in a new tab, and **Select** (click an element to tell PRISM what to change).

## Settings

Theme (system / light / dark), chat text size, model (grouped by provider; only providers with a
key), thinking (low / high), extra care for new apps, interactive answers, ask before commands,
live code, auto-fix, editor font size and wrap, token usage, and clearing saved answers.
