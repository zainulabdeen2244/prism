// Chat state. Every streamed event from the agent is folded into a "turn" (one user
// message and PRISM's whole reply), made of steps in the order they happened:
//   think  {text, startedAt, endedAt}           the model's reasoning
//   text   {text}                               visible reply text
//   tool   {id, name, args, fields, status, lines, output, approval, startedAt, endedAt}
//   interrupt {id, text, urgent, status: queued | delivered}   a message sent mid-reply
// Views re-render a turn only when its version number `v` changes.
import { api } from "../api.js";
import { toolFields } from "./format.js";

const TICK_MS = 500;      // live timers
const CHARS_PER_TOKEN = 4; // estimate while a reply streams; replaced by the real count after

let nextId = 1;

/** The element picked in the preview travels with the message as a short block. */
export function elementBlock(el) {
  return `\n\n<selected-element>\nThe user selected this element in the preview; change only it unless asked otherwise.\n` +
    `selector: ${el.selector}\ntag: ${el.tag}\ntext: ${el.text}\nhtml: ${el.html}\n</selected-element>`;
}

function newTurn(prompt, attachments = [], element = null, autoFix = false) {
  const now = Date.now();
  return {
    id: `t${nextId++}`, v: 0, prompt, attachments, element, autoFix, check: null, status: "running", error: null,
    startedAt: now, endedAt: null, lastEventAt: now,
    waiting: true, waitingSince: now, // no token yet from the current model call
    steps: [],
    tokens: { out: 0, streamChars: 0, prompt: 0, cached: 0 },
    calls: 0, cacheHits: 0,
  };
}

const lastStep = (turn) => turn.steps[turn.steps.length - 1];
const findTool = (turn, id) => turn.steps.find((s) => s.type === "tool" && s.id === id);

function closeThinking(turn, now) {
  const s = lastStep(turn);
  if (s && s.type === "think" && !s.endedAt) s.endedAt = now;
}

function addTool(turn, id, name, now) {
  const step = { type: "tool", id, name, args: "", fields: {}, status: "writing", lines: 0, output: "", startedAt: now, endedAt: null, approval: null };
  turn.steps.push(step);
  return step;
}

/** Applies one agent event to a turn. Returns true when the turn finished. */
export function applyEvent(turn, ev, now = Date.now()) {
  turn.lastEventAt = now;
  turn.v++;
  switch (ev.type) {
    case "llm_start":
      closeThinking(turn, now);
      turn.waiting = true;
      turn.waitingSince = now;
      break;
    case "reasoning_delta": {
      turn.waiting = false;
      turn.tokens.streamChars += ev.text.length;
      const s = lastStep(turn);
      if (s && s.type === "think" && !s.endedAt) s.text += ev.text;
      else turn.steps.push({ type: "think", text: ev.text, startedAt: now, endedAt: null });
      break;
    }
    case "text_delta": {
      closeThinking(turn, now);
      turn.waiting = false;
      turn.tokens.streamChars += ev.text.length;
      const s = lastStep(turn);
      if (s && s.type === "text") s.text += ev.text;
      else turn.steps.push({ type: "text", text: ev.text });
      break;
    }
    case "tool_start":
      closeThinking(turn, now);
      turn.waiting = false;
      if (!findTool(turn, ev.id)) addTool(turn, ev.id, ev.name, now);
      break;
    case "tool_args_delta": {
      const s = findTool(turn, ev.id);
      if (!s) break;
      s.args += ev.delta;
      turn.tokens.streamChars += ev.delta.length;
      // A file being written: count its lines as they arrive (escaped "\n" in the JSON).
      s.lines += (ev.delta.match(/\\n/g) || []).length;
      // The path can come before or after a long file body: until it shows up, look only
      // at the newest part of the stream, so a big file costs nothing extra.
      if (!s.fields.path) {
        const f = toolFields(s.args.length < 600 ? s.args : s.args.slice(-(ev.delta.length + 300)));
        for (const [k, v] of Object.entries(f)) if (v) s.fields[k] = v;
      }
      break;
    }
    case "llm_done": {
      closeThinking(turn, now);
      const u = ev.usage || {};
      turn.calls++;
      if (u.from_cache) turn.cacheHits++;
      turn.tokens.out += u.completion || Math.round(turn.tokens.streamChars / CHARS_PER_TOKEN);
      turn.tokens.streamChars = 0;
      turn.tokens.prompt += u.prompt || 0;
      turn.tokens.cached += u.cached || 0;
      turn.waiting = false;
      break;
    }
    case "tool_call": {
      const s = findTool(turn, ev.id) || addTool(turn, ev.id, ev.name, now);
      s.status = "running";
      s.fields = toolFields(s.args);
      s.lines = exactLines(s);
      break;
    }
    case "approval_request": {
      const s = (ev.call_id && findTool(turn, ev.call_id)) || [...turn.steps].reverse().find((x) => x.type === "tool");
      if (s) s.approval = { id: ev.approval_id, summary: ev.summary, decision: null };
      break;
    }
    case "tool_result": {
      const s = findTool(turn, ev.id);
      if (!s) break;
      s.status = ev.ok ? "done" : "error";
      s.output = ev.output || "";
      s.endedAt = now;
      break;
    }
    case "interrupt_queued":
      closeThinking(turn, now);
      turn.steps.push({ type: "interrupt", id: ev.id, text: ev.text, attachments: ev.attachments || [], urgent: ev.urgent, status: "queued" });
      break;
    case "interrupt_delivered": {
      const s = turn.steps.find((x) => x.type === "interrupt" && x.id === ev.id);
      if (s) s.status = "delivered";
      break;
    }
    case "interrupt_cancelled":
    case "interrupt_returned":
      turn.steps = turn.steps.filter((x) => !(x.type === "interrupt" && x.id === ev.id));
      break;
    case "version_saved":
      turn.version = { number: ev.number, title: ev.title };
      break;
    case "error":
      turn.error = ev.message;
      break;
    case "done":
      closeThinking(turn, now);
      turn.status = ev.reason === "stopped" ? "stopped" : ev.reason === "error" ? "error" : "done";
      turn.endedAt = now;
      turn.waiting = false;
      for (const s of turn.steps) if (s.type === "tool" && (s.status === "writing" || s.status === "running")) s.status = "stopped";
      return true;
  }
  return false;
}

function exactLines(step) {
  try {
    const args = JSON.parse(step.args || "{}");
    const text = step.name === "write_file" ? args.content : step.name === "edit_file" ? args.new_text : null;
    return typeof text === "string" && text ? text.split("\n").length : step.lines;
  } catch {
    return step.lines;
  }
}

/** A finished turn from the saved history (see memory/history.py ui_turns). */
function historyTurn(h) {
  const startedAt = Date.parse(h.started_at) || 0;
  const endedAt = Date.parse(h.ended_at) || startedAt;
  return {
    id: `t${nextId++}`, v: 0, prompt: h.prompt, attachments: h.attachments || [], status: "done", error: null, fromHistory: true,
    version: h.version || null, element: h.element || null, check: null, interrupted: Boolean(h.interrupted),
    startedAt, endedAt, lastEventAt: endedAt, waiting: false, waitingSince: 0,
    tokens: { out: 0, streamChars: 0, prompt: 0, cached: 0 }, calls: 0, cacheHits: 0,
    steps: h.steps.map((s) => s.type === "text" ? { ...s } : {
      type: "tool", id: s.id, name: s.name, args: "", fields: { path: s.path, ...fieldsFromSummary(s) },
      status: s.ok === false ? "error" : "done", lines: s.lines || 0, output: s.output || "",
      startedAt: 0, endedAt: 0, approval: null,
    }),
  };
}

function fieldsFromSummary(s) {
  const key = { bash: "command", search_files: "query", web_search: "query", web_fetch: "url", load_skill: "skill" }[s.name];
  return key ? { [key]: s.summary } : {};
}

const BUSY_POLL_MS = 3000;

function fixMessage(errors) {
  const lines = errors.slice(0, 8).map((e) => `- ${e.message}${e.where ? ` (${e.where})` : ""}`);
  return `The preview shows ${errors.length === 1 ? "this problem" : "these problems"}. Please fix ${errors.length === 1 ? "it" : "them"}:\n${lines.join("\n")}`;
}

export class ChatStore {
  constructor({ onFilesChanged, onTurnFinished, toast, requestOptions, onCode }) {
    this.onFilesChanged = onFilesChanged;
    this.onCode = onCode || (() => {});
    this.onTurnFinished = onTurnFinished;
    this.toast = toast;
    this.requestOptions = requestOptions;
    this.chatId = null;
    this.projectId = null;
    this.projectName = "";
    this.turns = [];
    this.queue = [];            // messages waiting for the project to be free: {id, text, attachments}
    this.running = false;       // PRISM is working in THIS chat
    this.busyElsewhere = false; // ...or in another chat of the same project
    this.notice = null;
    this.resendAfterStop = null;
    this.live = new Map();      // chatId -> the turn streaming in it (kept when you switch chats)
    this.latestVersion = null;  // newest saved version of the project (its chip says "Current")
    this.pendingElement = null; // picked in the preview; sent with the next message
    this.lastBuild = null;      // the reply whose preview is being checked
    this.autoFix = () => true;
    this.onRestored = null;
    this.subs = new Set();
    this.frame = 0;
    this.ticker = null;
    this.busyTimer = null;
  }

  subscribe(fn) { this.subs.add(fn); return () => this.subs.delete(fn); }

  /** Re-render on the next animation frame (many deltas arrive per frame). */
  changed() {
    if (this.frame) return;
    this.frame = requestAnimationFrame(() => { this.frame = 0; this.subs.forEach((fn) => fn()); });
  }

  get activeTurn() {
    const t = this.turns[this.turns.length - 1];
    return t && t.status === "running" ? t : null;
  }

  /** Shows one chat: its saved history, plus the reply still streaming in it (if any). */
  load({ chatId, projectId, projectName, history, status }) {
    this.chatId = chatId;
    this.projectId = projectId;
    this.projectName = projectName;
    this.turns = history.map(historyTurn);
    const live = this.live.get(chatId);
    if (live) {
      // The saved history already holds the part of this reply written so far.
      this.turns = this.turns.filter((t) => t.startedAt < live.startedAt - 2000);
      this.turns.push(live);
    }
    this.queue = [];
    this.notice = status.running && !live
      ? "PRISM is still working on a message in this chat. Its full reply appears here when it finishes; press Stop to cancel it."
      : null;
    this.setRunning(Boolean(status.running || live));
    this.refreshVersions();
    this.setBusyElsewhere(Boolean(status.busy_chat));
    this.changed();
  }

  setRunning(running) {
    this.running = running;
    this.onBusy?.(this.running || this.busyElsewhere);
    clearInterval(this.ticker);
    this.ticker = running ? setInterval(() => { const t = this.activeTurn; if (t) { t.v++; this.changed(); } }, TICK_MS) : null;
  }

  /** While another chat of the project works, poll until it is free, then send what waited. */
  setBusyElsewhere(busy) {
    this.busyElsewhere = busy;
    this.onBusy?.(this.running || this.busyElsewhere);
    clearInterval(this.busyTimer);
    if (!busy) return;
    const chatId = this.chatId;
    this.busyTimer = setInterval(async () => {
      if (this.chatId !== chatId) return clearInterval(this.busyTimer);
      const st = await api.status(chatId).catch(() => null);
      if (st && !st.busy_chat) {
        this.setBusyElsewhere(false);
        this.changed();
        const next = this.queue.shift();
        if (next && !this.running) this.run(next.text, next.attachments);
      }
    }, BUSY_POLL_MS);
  }

  /** Uploads attached files into the project (assets/) and returns their paths. */
  async upload(files) {
    if (!files.length) return [];
    const saved = await api.attach(this.projectId, files);
    return saved.map((f) => f.path);
  }

  /** Sends now. While PRISM works in this chat the message joins the running reply
   *  (read at its next step, or right away when urgent); while it works in another chat
   *  of the project the message waits its turn. */
  async send(text, { urgent = false, files = [] } = {}) {
    text = text.trim();
    if (!text && !files.length) return false;
    let attachments = [];
    try {
      attachments = await this.upload(files);
    } catch (err) {
      this.toast(err.message);
      return false;
    }
    if (this.busyElsewhere) {
      this.queue.push({ id: nextId++, text, attachments });
      this.changed();
      return true;
    }
    const element = this.pendingElement;
    this.pendingElement = null;
    if (!this.running) {
      this.run(text, attachments, element);
      return true;
    }
    if (element) text += elementBlock(element);
    try {
      await api.interrupt(this.chatId, text, attachments, urgent);
    } catch {
      // The reply was already finishing: send it as the next message instead.
      this.queue.push({ id: nextId++, text, attachments });
      this.changed();
    }
    return true;
  }

  cancelInterrupt(step) {
    api.cancelInterrupt(this.chatId, step.id).catch((e) => this.toast(e.message));
  }

  unqueue(id) {
    this.queue = this.queue.filter((q) => q.id !== id);
    this.changed();
  }

  async run(text, attachments = [], element = null, autoFix = false) {
    const chatId = this.chatId;
    const here = () => this.chatId === chatId;
    const turn = newTurn(text, attachments, element, autoFix);
    const message = element ? text + elementBlock(element) : text;
    this.turns.push(turn);
    this.live.set(chatId, turn);
    this.notice = null;
    this.setRunning(true);
    this.changed();
    let changedFiles = false;
    const returned = [];
    try {
      for await (const ev of api.chat(chatId, message, attachments, this.requestOptions())) {
        if (ev.type === "interrupt_returned") returned.push({ id: nextId++, text: ev.text, attachments: ev.attachments || [] });
        if (ev.type === "files_changed") {
          changedFiles = true;
          this.onFilesChanged(ev.paths);
        }
        applyEvent(turn, ev);
        if (ev.type === "version_saved" && here()) this.setLatestVersion(ev.number);
        if (ev.type === "tool_start" || ev.type === "tool_args_delta" || ev.type === "tool_result") {
          this.onCode(ev, turn.steps.find((s) => s.type === "tool" && s.id === ev.id), this.projectId);
        }
        if (here()) this.changed();
      }
    } catch (err) {
      if (err.status === 409 && here()) {
        // Another chat of this project started first: wait for it.
        this.turns = this.turns.filter((t) => t !== turn);
        this.live.delete(chatId);
        this.queue.unshift({ id: nextId++, text, attachments });
        this.setRunning(false);
        this.setBusyElsewhere(true);
        this.changed();
        return;
      }
      turn.error = err.message;
    }
    if (turn.status === "running") applyEvent(turn, { type: "done", reason: turn.error ? "error" : "stopped" });
    this.onCode({ type: "done" }, null, this.projectId);
    if (changedFiles && here()) this.lastBuild = { turn, at: Date.now() }; // the preview reports next
    this.live.delete(chatId);
    this.onTurnFinished(changedFiles);
    if (!here()) return;
    this.setRunning(false);
    this.changed();
    // Messages the reply ended before reading: after Stop they go back to the message
    // box (the user is taking over); otherwise they are sent next.
    if (returned.length && turn.status === "stopped" && !this.resendAfterStop) {
      window.dispatchEvent(new CustomEvent("prism:compose", { detail: returned.map((r) => r.text).join("\n\n") }));
    } else {
      this.queue.unshift(...returned);
    }
    const next = this.resendAfterStop ? { text: this.resendAfterStop, attachments: [] } : this.queue.shift();
    this.resendAfterStop = null;
    if (next) this.run(next.text, next.attachments);
  }

  setPendingElement(el) {
    this.pendingElement = el;
    this.changed();
  }

  /** Self-check: the preview reported (no) errors after a build. Fixes once automatically. */
  onPreviewErrors(errors) {
    const b = this.lastBuild;
    if (!b || Date.now() - b.at > 30_000 || b.turn.check) return;
    this.lastBuild = null;
    b.turn.check = { errors, fixing: false };
    if (errors.length && this.autoFix() && !b.turn.autoFix && !this.running) {
      b.turn.check.fixing = true;
      this.run(fixMessage(errors), [], null, true);
    }
    b.turn.v++;
    this.changed();
  }

  fixPreview(turn) {
    if (!turn.check?.errors.length) return;
    turn.check.fixing = true;
    turn.v++;
    this.send(fixMessage(turn.check.errors));
  }

  /** The newest version number decides which chip says "Current". */
  setLatestVersion(n) {
    this.latestVersion = n;
    for (const t of this.turns) if (t.version) t.v++;
    this.changed();
  }

  async refreshVersions() {
    const pid = this.projectId;
    try {
      const list = await api.versions(pid);
      if (this.projectId === pid) this.setLatestVersion(list.length ? list[0].number : null);
    } catch { /* not important enough to interrupt */ }
  }

  /** Puts the project's files back as they were after that reply (undoable: the current
   *  files are saved as a version first). */
  async restore(number) {
    if (this.running) return this.toast("Wait for PRISM to finish, or press Stop first.");
    if (!confirm(`Go back to version ${number}? Your current files are saved as a version first, so you can undo this.`)) return;
    try {
      await api.restoreVersion(this.projectId, number);
      await this.refreshVersions();
      this.onRestored?.();
      this.toast(`Restored version ${number}`);
    } catch (e) {
      this.toast(e.message);
      if (e.status === 409) { // partly restored: show the files as they are now
        await this.refreshVersions();
        this.onRestored?.();
      }
    }
  }

  stop() {
    if (this.running) api.stop(this.chatId).catch((e) => this.toast(e.message));
  }

  /** Stop the reply that is waiting on a slow model and send the same message again. */
  sendAgain() {
    const t = this.activeTurn;
    if (!t) return;
    this.resendAfterStop = t.prompt;
    this.stop();
  }

  retry(turn) {
    if (turn.prompt) this.send(turn.prompt);
  }

  approve(step, approved) {
    if (!step.approval) return;
    step.approval.decision = approved ? "allowed" : "denied";
    const t = this.turns.find((x) => x.steps.includes(step));
    if (t) t.v++;
    this.changed();
    api.approve(this.chatId, step.approval.id, approved).catch((e) => this.toast(e.message));
  }
}
