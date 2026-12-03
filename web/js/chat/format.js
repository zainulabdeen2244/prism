// Words, icons and numbers for the chat panel. Plain language: the user is not a programmer.

export function fmtDuration(ms) {
  const s = Math.max(0, Math.round(ms / 1000));
  if (s < 60) return `${s}s`;
  const m = Math.floor(s / 60);
  if (m < 60) return `${m}m ${s % 60}s`;
  return `${Math.floor(m / 60)}h ${m % 60}m`;
}

export const fmtCount = (n) => Math.round(n).toLocaleString("en-US");
const plural = (n, word) => `${n} ${word}${n === 1 ? "" : "s"}`;
export { plural };

export function basename(path) {
  return (path || "").split(/[\\/]/).pop();
}

export function fileIcon(path) {
  const ext = (path || "").split(".").pop().toLowerCase();
  if (ext === "html" || ext === "htm") return "file-html";
  if (ext === "css") return "file-css";
  if (ext === "js" || ext === "mjs") return "file-js";
  if (["md", "txt", "json"].includes(ext)) return "file-text";
  return "file";
}

/** Reads one string field out of (possibly still streaming) JSON arguments. */
export function partialField(raw, name) {
  if (!raw) return null;
  // Only a complete value (closing quote received): never show half a file name.
  const m = raw.match(new RegExp(`"${name}"\\s*:\\s*"((?:[^"\\\\]|\\\\.)*)"`));
  if (!m) return null;
  try { return JSON.parse(`"${m[1]}"`); } catch { return m[1]; }
}

function shortUrl(url) {
  try { const u = new URL(url); return (u.hostname.replace(/^www\./, "") + u.pathname).replace(/\/$/, ""); } catch { return url; }
}

// verb while running · verb when done · icon · subject from the arguments · group
const TOOLS = {
  write_file: { run: "Writing", done: "Wrote", icon: (s) => fileIcon(s.path), subject: (s) => basename(s.path), kind: "build" },
  edit_file: { run: "Editing", done: "Edited", icon: (s) => fileIcon(s.path), subject: (s) => basename(s.path), kind: "build" },
  manage_files: { run: "Changing", done: "Changed", icon: () => "folder-simple", subject: (s) => (s.to ? `${s.path} → ${s.to}` : s.path), kind: "build" },
  read_file: { run: "Reading", done: "Read", icon: (s) => fileIcon(s.path), subject: (s) => basename(s.path), kind: "look" },
  search_files: { run: "Searching for", done: "Searched for", icon: () => "magnifying-glass", subject: (s) => s.query, kind: "look" },
  bash: { run: "Running", done: "Ran", icon: () => "terminal-window", subject: (s) => s.command, kind: "run" },
  find_images: { run: "Finding photos of", done: "Found photos of", icon: () => "image", subject: (s) => s.queries || s.query, kind: "web" },
  web_search: { run: "Searching the web for", done: "Searched the web for", icon: () => "globe", subject: (s) => s.query, kind: "web" },
  web_fetch: { run: "Reading", done: "Read", icon: () => "globe", subject: (s) => shortUrl(s.url || ""), kind: "web" },
  load_skill: { run: "Loading the", done: "Used the", icon: () => "book-open", subject: (s) => s.skill ? `${s.skill} skill` : "skill", kind: "look" },
};

// manage_files: the verb follows the action.
const FILE_ACTIONS = { mkdir: ["Creating folder", "Created folder"], move: ["Moving", "Moved"], copy: ["Copying", "Copied"], delete: ["Deleting", "Deleted"] };

// Shell commands in plain words for people who don't code ("Searched styles.css"), and
// whether a command only looks (those fold into "Looked at your project").
const LOOK_CMDS = new Set(["grep", "rg", "sed", "head", "tail", "cat", "ls", "find", "wc", "echo", "sort", "uniq", "cut", "awk", "tr", "file", "stat", "pwd", "tree", "du", "xargs"]);
const FILE_IN_CMD = /(?:^|[\s'"=])((?:[\w.-]+\/)*[\w.-]+\.(?:html?|css|js|mjs|json|md|txt|svg|py|ts|jsx|tsx|xml|csv))\b/g;

// Quoted text removed first, so a | inside a grep pattern is not taken for a pipe.
const unquote = (cmd) => cmd.replace(/"(?:[^"\\]|\\.)*"|'[^']*'/g, '""');

function cmdWords(cmd) {
  // first word of each part of a pipeline / list (`a | b && c; d`)
  return unquote(cmd).split(/\|\||&&|\||;|\n/).map((part) => part.trim().replace(/^\(+/, "").replace(/^(do|then|else)\s+/, "").split(/\s+/)[0]).filter(Boolean);
}

export function isLookCommand(cmd) {
  if (!cmd || /(^|[^>2&])>(?!&)|\brm\b|\bmv\b|\bcp\b|\bmkdir\b|\btouch\b|\bsed\s+-i/.test(unquote(cmd))) return false;
  const words = cmdWords(cmd);
  if (!words.length) return false;
  return words.every((w) => LOOK_CMDS.has(w) || w === "for" || w === "do" || w === "done" || (w === "node" && /node\s+(--check|-c\b|-e)/.test(cmd)));
}

function filesIn(cmd) {
  const names = [...new Set([...cmd.matchAll(FILE_IN_CMD)].map((m) => basename(m[1])))];
  return names.length ? names.slice(0, 2).join(", ") + (names.length > 2 ? ` +${names.length - 2}` : "") : "";
}

/** {run, done, subject} for a shell command. */
export function describeCommand(cmd = "") {
  const words = cmdWords(cmd);
  const first = words[0] || "";
  const files = filesIn(cmd);
  if (/\bnode\b.*(--check|new Function|-c\b)/.test(cmd) || /\bnpm (test|run (test|lint|build))/.test(cmd)) return { run: "Checking the code", done: "Checked the code", subject: files };
  if (/Compress-Archive|\bzip\b|\btar\b/.test(cmd)) return { run: "Making a zip", done: "Made a zip", subject: "" };
  if (/\bnpm (i|install)\b|\bpip install\b/.test(cmd)) return { run: "Installing", done: "Installed", subject: "" };
  if (isLookCommand(cmd)) {
    if (words.some((w) => w === "grep" || w === "rg")) return { run: "Searching", done: "Searched", subject: files || "the code" };
    if (words.every((w) => ["ls", "find", "tree", "pwd", "du", "wc", "echo"].includes(w))) return { run: "Looking at files", done: "Looked at files", subject: files };
    return { run: "Reading", done: "Read", subject: files || "files" };
  }
  return { run: "Running", done: "Ran", subject: cmd.length > 60 ? `${cmd.slice(0, 57)}…` : cmd, raw: true };
}

/** Arguments the row needs, from parsed JSON or (while streaming) the raw text. */
export function toolFields(raw) {
  let args = null;
  try { args = JSON.parse(raw || ""); } catch { /* still streaming */ }
  const get = (k) => (args && typeof args[k] === "string" ? args[k] : partialField(raw, k));
  const queries = args && Array.isArray(args.queries) ? args.queries.join(", ") : null;
  return { queries, path: get("path"), query: get("query"), command: get("command"), url: get("url"), skill: get("name"), action: get("action"), to: get("to") };
}

export function toolView(step) {
  const t = TOOLS[step.name] || { run: "Using", done: "Used", icon: () => "sparkle", subject: () => step.name, kind: "other" };
  const f = step.fields || {};
  const active = step.status === "writing" || step.status === "running";
  let verb = active || step.status === "stopped" ? t.run : t.done;
  if (step.name === "write_file" && step.status === "done" && /^Updated/.test(step.output || "")) verb = "Updated";
  if (step.name === "manage_files" && FILE_ACTIONS[f.action]) verb = FILE_ACTIONS[f.action][active || step.status === "stopped" ? 0 : 1];
  if (step.name === "bash" && f.command) {
    const d = describeCommand(f.command);
    return { verb: active || step.status === "stopped" ? d.run : d.done, subject: d.subject, icon: d.raw ? t.icon(f) : isLookCommand(f.command) ? "magnifying-glass" : t.icon(f),
             kind: isLookCommand(f.command) ? "look" : t.kind, mono: true };
  }
  return { verb, subject: t.subject(f) || "", icon: t.icon(f), kind: t.kind, mono: step.name !== "load_skill" };
}

export const isLookTool = (step) => step.type === "tool" && !step.approval &&
  (TOOLS[step.name]?.kind === "look" || (step.name === "bash" && isLookCommand(step.fields?.command)));
export const isFileWrite = (step) => step.type === "tool" && (step.name === "write_file" || step.name === "edit_file");
