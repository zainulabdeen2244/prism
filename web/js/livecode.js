// Live code: while the model writes a write_file / edit_file call, its arguments stream in as
// JSON text. FieldStream decodes one string field of that JSON incrementally (escapes may be
// split across chunks), and LiveCode feeds the decoded text into the Code editor.

const ESCAPES = { n: "\n", t: "\t", r: "\r", b: "\b", f: "\f" };

export class FieldStream {
  constructor(field) {
    this.re = new RegExp(`"${field}"\\s*:\\s*"`);
    this.pos = -1;     // index in the raw JSON where the next undecoded character is
    this.done = false; // the closing quote was reached
  }

  /** Returns the text decoded since the last call. `raw` is the whole JSON received so far. */
  feed(raw) {
    if (this.done) return "";
    if (this.pos < 0) {
      const m = this.re.exec(raw);
      if (!m) return "";
      this.pos = m.index + m[0].length;
    }
    let out = "";
    let i = this.pos;
    while (i < raw.length) {
      const ch = raw[i];
      if (ch === '"') { this.done = true; i++; break; }
      if (ch !== "\\") { out += ch; i++; continue; }
      if (i + 1 >= raw.length) break; // escape split across chunks: wait for the rest
      const e = raw[i + 1];
      if (e === "u") {
        if (i + 6 > raw.length) break;
        out += String.fromCharCode(parseInt(raw.slice(i + 2, i + 6), 16));
        i += 6;
        continue;
      }
      out += ESCAPES[e] ?? e;
      i += 2;
    }
    this.pos = i;
    return out;
  }
}

/** Routes the agent's file-writing events to the workspace editor. */
export class LiveCode {
  constructor(workspace) {
    this.ws = workspace;
    this.cur = null;
  }

  onEvent(ev, step) {
    if (ev.type === "tool_start" && (ev.name === "write_file" || ev.name === "edit_file")) {
      this.ws.liveEnd(); // follow the newest write
      this.cur = {
        id: ev.id, name: ev.name, started: false,
        body: new FieldStream(ev.name === "write_file" ? "content" : "new_text"),
        old: ev.name === "edit_file" ? new FieldStream("old_text") : null, oldText: "",
      };
      return;
    }
    const c = this.cur;
    if (!c || ev.id !== c.id) return;
    if (ev.type === "tool_args_delta" && step) {
      const path = step.fields?.path || null;
      if (c.name === "write_file") {
        if (!c.started) c.started = this.ws.liveBegin(path) ? "ok" : "skip";
        if (c.started !== "ok") return;
        if (path) this.ws.liveName(path);
        const text = c.body.feed(step.args);
        if (text) this.ws.liveAppend(text);
      } else {
        if (!path) return; // an edit needs the file first
        if (!c.started) c.started = this.ws.liveBeginEdit(path) ? "ok" : "skip";
        if (c.started !== "ok") return;
        if (!c.old.done) {
          c.oldText += c.old.feed(step.args);
          if (c.old.done) this.ws.liveLocate(c.oldText);
        }
        if (c.old.done) {
          const text = c.body.feed(step.args);
          if (text) this.ws.liveAppend(text);
        }
      }
    } else if (ev.type === "tool_result" || ev.type === "tool_call") {
      if (ev.type === "tool_result") { this.ws.liveEnd(); this.cur = null; }
    }
  }

  stop() {
    this.ws.liveEnd();
    this.cur = null;
  }
}
