// Workspace: Code (files + editor side by side) and Preview (real device sizes).
import { api } from "./api.js";
import { FileTree } from "./filetree.js";
import { isDark, onSettings, settings } from "./settings.js";

const MONACO = "https://cdnjs.cloudflare.com/ajax/libs/monaco-editor/0.52.0/min";
const LANGS = {
  html: "html", htm: "html", css: "css", js: "javascript", mjs: "javascript", json: "json",
  md: "markdown", svg: "xml", xml: "xml", py: "python", txt: "plaintext",
};
const $ = (id) => document.getElementById(id);
const langFor = (path) => LANGS[path.split(".").pop().toLowerCase()] || "plaintext";

function formatSize(n) {
  return n < 1024 ? `${n} B` : n < 1024 * 1024 ? `${(n / 1024).toFixed(1)} KB` : `${(n / 1048576).toFixed(1)} MB`;
}

// The generated app is served from the *other* loopback hostname (localhost <-> 127.0.0.1),
// which makes it a different origin: its scripts can't reach into PRISM's own page.
function previewOrigin() {
  const { protocol, hostname, port } = window.location;
  const alt = hostname === "127.0.0.1" ? "localhost" : hostname === "localhost" ? "127.0.0.1" : hostname;
  return `${protocol}//${alt}${port ? ":" + port : ""}`;
}

let monacoPromise = null;
function loadMonaco() {
  if (monacoPromise) return monacoPromise;
  monacoPromise = new Promise((resolve, reject) => {
    const timer = setTimeout(() => reject(new Error("Monaco load timed out")), 12000);
    const script = document.createElement("script");
    script.src = `${MONACO}/vs/loader.min.js`;
    script.onerror = () => { clearTimeout(timer); reject(new Error("Monaco failed to load")); };
    script.onload = () => {
      // Workers must be same-origin, so bootstrap them through a data: URL.
      window.MonacoEnvironment = {
        getWorkerUrl: () => `data:text/javascript;charset=utf-8,${encodeURIComponent(
          `self.MonacoEnvironment={baseUrl:'${MONACO}/'};importScripts('${MONACO}/vs/base/worker/workerMain.js');`)}`,
      };
      window.require.config({ paths: { vs: `${MONACO}/vs` } });
      window.require(["vs/editor/editor.main"], () => { clearTimeout(timer); resolve(window.monaco); },
        (err) => { clearTimeout(timer); reject(err); });
    };
    document.head.append(script);
  });
  return monacoPromise;
}

/** Same small interface for Monaco and the plain-textarea fallback. */
async function createEditor(host, onChange) {
  try {
    const monaco = await loadMonaco();
    // Themes matching PRISM's surfaces (see css/app.css tokens).
    monaco.editor.defineTheme("prism-light", {
      base: "vs", inherit: true, rules: [
        // One Light / One Dark syntax colours: tags, keywords, strings and CSS properties each stand out.
        { token: "comment", foreground: "a0a1a7", fontStyle: "italic" },
        { token: "keyword", foreground: "a626a4" },
        { token: "string", foreground: "50a14f" },
        { token: "number", foreground: "986801" },
        { token: "regexp", foreground: "0184bc" },
        { token: "type", foreground: "c18401" },
        { token: "type.identifier", foreground: "c18401" },
        { token: "tag", foreground: "e45649" },
        { token: "metatag", foreground: "a626a4" },
        { token: "attribute.name", foreground: "986801" },
        { token: "attribute.value", foreground: "50a14f" },
        { token: "attribute.value.number", foreground: "986801" },
        { token: "attribute.value.unit", foreground: "986801" },
        { token: "attribute.value.hex", foreground: "0184bc" },
        { token: "delimiter", foreground: "383a42" },
        { token: "variable", foreground: "e45649" },
        { token: "predefined", foreground: "4078f2" },
        { token: "tag.html", foreground: "e45649" },
        { token: "delimiter.html", foreground: "383a42" },
        { token: "attribute.name.html", foreground: "986801" },
        { token: "attribute.value.html", foreground: "50a14f" },
        { token: "tag.css", foreground: "c18401" },
        { token: "attribute.name.css", foreground: "4078f2" },
        { token: "attribute.value.css", foreground: "50a14f" },
        { token: "keyword.js", foreground: "a626a4" },
        { token: "identifier.js", foreground: "383a42" },
        { token: "type.identifier.js", foreground: "c18401" },
      ],
      colors: {
        "editor.background": "#ffffff", "editorLineNumber.foreground": "#8a8a8a", "editorLineNumber.activeForeground": "#1f1f1f",
        "editor.lineHighlightBackground": "#f4f4f4", "editor.lineHighlightBorder": "#00000000", "editorIndentGuide.background1": "#e9e9e9",
      },
    });
    monaco.editor.defineTheme("prism-dark", {
      base: "vs-dark", inherit: true, rules: [
        { token: "comment", foreground: "7f848e", fontStyle: "italic" },
        { token: "keyword", foreground: "c678dd" },
        { token: "string", foreground: "98c379" },
        { token: "number", foreground: "d19a66" },
        { token: "regexp", foreground: "56b6c2" },
        { token: "type", foreground: "e5c07b" },
        { token: "type.identifier", foreground: "e5c07b" },
        { token: "tag", foreground: "e06c75" },
        { token: "metatag", foreground: "c678dd" },
        { token: "attribute.name", foreground: "d19a66" },
        { token: "attribute.value", foreground: "98c379" },
        { token: "attribute.value.number", foreground: "d19a66" },
        { token: "attribute.value.unit", foreground: "d19a66" },
        { token: "attribute.value.hex", foreground: "56b6c2" },
        { token: "delimiter", foreground: "abb2bf" },
        { token: "variable", foreground: "e06c75" },
        { token: "predefined", foreground: "61afef" },
        { token: "tag.html", foreground: "e06c75" },
        { token: "delimiter.html", foreground: "abb2bf" },
        { token: "attribute.name.html", foreground: "d19a66" },
        { token: "attribute.value.html", foreground: "98c379" },
        { token: "tag.css", foreground: "e5c07b" },
        { token: "attribute.name.css", foreground: "61afef" },
        { token: "attribute.value.css", foreground: "98c379" },
        { token: "keyword.js", foreground: "c678dd" },
        { token: "identifier.js", foreground: "abb2bf" },
        { token: "type.identifier.js", foreground: "e5c07b" },
      ],
      colors: {
        "editor.background": "#333333", "editorLineNumber.foreground": "#8a8a8a", "editorLineNumber.activeForeground": "#f5f5f5",
        "editor.lineHighlightBackground": "#3a3a3a", "editor.lineHighlightBorder": "#00000000", "editorIndentGuide.background1": "#444444",
        "editorGutter.background": "#333333", "scrollbarSlider.background": "#55555580",
      },
    });
    const ed = monaco.editor.create(host, {
      value: "", language: "html", theme: isDark() ? "prism-dark" : "prism-light", automaticLayout: true,
      fontFamily: '"Cascadia Code", "Cascadia Mono", Consolas, monospace', fontSize: settings.editorFontSize, lineHeight: Math.round(settings.editorFontSize * 1.55), tabSize: 2,
      // One code line = one numbered row (long lines scroll sideways, like any code editor).
      wordWrap: settings.editorWrap ? "on" : "off",
      lineNumbersMinChars: 3, lineDecorationsWidth: 12, glyphMargin: false, folding: true,
      minimap: { enabled: false }, scrollBeyondLastLine: false, padding: { top: 8, bottom: 8 },
      overviewRulerLanes: 0, hideCursorInOverviewRuler: true, overviewRulerBorder: false,
      renderLineHighlight: "line", stickyScroll: { enabled: false }, scrollbar: { verticalScrollbarSize: 10, horizontalScrollbarSize: 10, useShadows: false },
    });
    // Settings: theme, font size and line wrapping apply at once.
    onSettings((s) => {
      monaco.editor.setTheme(isDark() ? "prism-dark" : "prism-light");
      ed.updateOptions({ fontSize: s.editorFontSize, lineHeight: Math.round(s.editorFontSize * 1.55), wordWrap: s.editorWrap ? "on" : "off" });
    });
    ed.onDidChangeModelContent(() => { if (!ed._silent) onChange(); });
    return {
      getValue: () => ed.getValue(),
      setValue(text, path) {
        ed._silent = true;
        monaco.editor.setModelLanguage(ed.getModel(), langFor(path));
        ed.setValue(text);
        ed.setScrollPosition({ scrollTop: 0, scrollLeft: 0 });
        ed._silent = false;
      },
      setReadOnly: (ro) => ed.updateOptions({ readOnly: ro }),
      setLanguage: (path) => monaco.editor.setModelLanguage(ed.getModel(), langFor(path)),
      indexOf: (text) => ed.getModel().getValue().indexOf(text),
      length: () => ed.getModel().getValueLength(),
      // Live code: edits that do not mark the file as changed by the user.
      replaceRange(start, end, text) {
        const m = ed.getModel();
        const a = m.getPositionAt(start), b = m.getPositionAt(end);
        ed._silent = true;
        m.applyEdits([{ range: new monaco.Range(a.lineNumber, a.column, b.lineNumber, b.column), text }]);
        ed._silent = false;
        const at = m.getPositionAt(start + text.length);
        ed.revealLineInCenterIfOutsideViewport(at.lineNumber, 0);
      },
    };
  } catch (err) {
    console.warn("Using plain editor:", err);
    const ta = document.createElement("textarea");
    ta.spellcheck = false;
    ta.addEventListener("input", onChange);
    ta.addEventListener("keydown", (e) => {
      if (e.key === "Tab") {
        e.preventDefault();
        ta.setRangeText("  ", ta.selectionStart, ta.selectionEnd, "end");
        onChange();
      }
    });
    host.replaceChildren(ta);
    return {
      getValue: () => ta.value,
      setValue: (text) => { ta.value = text; },
      setReadOnly: (ro) => { ta.readOnly = ro; },
      setLanguage() {},
      indexOf: (text) => ta.value.indexOf(text),
      length: () => ta.value.length,
      replaceRange(start, end, text) {
        ta.value = ta.value.slice(0, start) + text + ta.value.slice(end);
        ta.scrollTop = ta.scrollHeight;
      },
    };
  }
}

// Real screen sizes (CSS pixels) the preview renders at, scaled down to fit when needed.
/** A file name whose extension matches what the code looks like (for colouring), or null. */
function guessFileName(code) {
  const t = code.trimStart();
  if (t.length < 12) return null;
  if (/^<(!doctype|html|head|body|meta|div|section|main|header|!--)/i.test(t)) return "x.html";
  if (/^(import |export |const |let |var |function |class |document\.|window\.|\(\(|["']use strict)/.test(t)) return "x.js";
  if (/^(\/\*|@import|@media|:root|[.#*a-z][\w\s.#:,>+~\-\[\]="'()*]*\{)/i.test(t)) return "x.css";
  if (/^[[{]/.test(t)) return "x.json";
  if (/^(#{1,6} |[-*] |> |\d+\. )/.test(t)) return "x.md";
  return null;
}

const DEVICES = {
  desktop: null, // fills the panel
  tablet: { name: "iPad Air", w: 820, h: 1180 },
  mobile: { name: "iPhone 14", w: 390, h: 844 },
};
const STAGE_PAD = 24;   // space around the device
const LABEL_SPACE = 32; // room for the size label under it

export class Workspace {
  constructor({ toast }) {
    this.toast = toast;
    this.sid = null;
    this.files = [];
    this.folders = [];
    this.busy = false;
    this.tree = new FileTree($("file-list"), {
      getSid: () => this.sid,
      onOpen: (path) => this.openFile(path),
      onChanged: (paths, info) => this.afterUserChange(paths, info),
      toast: (msg) => this.toast(msg),
    });
    $("btn-new-file").onclick = () => this.tree.startNew("file");
    $("btn-new-folder").onclick = () => this.tree.startNew("folder");
    $("btn-refresh-files").onclick = () => this.refreshFiles();
    this.current = null;
    this.dirty = false;
    this.editor = null;
    this.editorPromise = null;
    this.tab = "preview";
    this.device = "desktop";
    this.landscape = false;
    this.reloadTimer = null;
    this.live = null;       // a file PRISM is writing right now (shown live in the editor)
    this.userTabAt = 0;     // when the user last picked a tab (we don't switch away for 30s)
    this.autoTab = false;   // the Code tab was opened for live code (go back to Preview after)

    document.querySelectorAll(".tab[data-tab]").forEach((b) => (b.onclick = () => {
      this.userTabAt = Date.now();
      this.autoTab = false;
      this.setTab(b.dataset.tab);
    }));
    document.querySelectorAll(".device").forEach((b) => (b.onclick = () => this.setDevice(b.dataset.device)));
    $("btn-rotate").onclick = () => { this.landscape = !this.landscape; this.layoutDevice(); };
    $("btn-reload").onclick = () => this.reloadPreview();
    $("btn-save").onclick = () => this.save();
    window.addEventListener("keydown", (e) => {
      if ((e.ctrlKey || e.metaKey) && e.key === "s" && this.tab === "code") { e.preventDefault(); this.save(); }
    });
    new ResizeObserver(() => this.layoutDevice()).observe($("stage"));
    this.initCodeDivider();
    // Messages from the helper injected into the preview (server/routes_preview.py).
    this.previewErrors = null;
    this.picking = false;
    this.onPreviewErrors = null;
    this.onPicked = null;
    $("btn-pick").onclick = () => this.setPicking(!this.picking);
    // A reload (PRISM changed a file) starts a fresh page: switch "Select" on again there.
    $("preview-frame").addEventListener("load", () => {
      if (this.picking) $("preview-frame").contentWindow?.postMessage({ prism: "pick", on: true }, "*");
    });
    window.addEventListener("message", (ev) => {
      if (ev.source !== $("preview-frame").contentWindow || !ev.data) return;
      if (ev.data.prism === "errors") this.setPreviewErrors(ev.data.errors || []);
      if (ev.data.prism === "picked") {
        this.setPicking(false, false);
        if (ev.data.element) this.onPicked?.(ev.data.element);
      }
    });
  }

  /** The draggable line between the file list and the editor (width remembered). */
  initCodeDivider() {
    const MIN = 160, MAX = 400, DEFAULT = 220, KEY = "prism.filesWidth";
    const grid = $("tab-code"), bar = $("code-divider");
    const set = (px, save = true) => {
      const room = Math.max(MIN, Math.min(MAX, grid.clientWidth - 280 || MAX));
      const w = Math.round(Math.max(MIN, Math.min(room, px)));
      grid.style.setProperty("--files-width", `${w}px`);
      if (save) try { localStorage.setItem(KEY, String(w)); } catch { /* storage unavailable */ }
      return w;
    };
    let saved = DEFAULT;
    try { saved = Number(localStorage.getItem(KEY)) || DEFAULT; } catch { /* storage unavailable */ }
    grid.style.setProperty("--files-width", `${saved}px`);
    bar.addEventListener("pointerdown", (e) => {
      bar.setPointerCapture(e.pointerId);
      bar.classList.add("dragging");
      document.body.classList.add("dragging");
      const left = grid.getBoundingClientRect().left;
      const move = (ev) => set(ev.clientX - left);
      const up = () => {
        bar.classList.remove("dragging");
        document.body.classList.remove("dragging");
        bar.removeEventListener("pointermove", move);
        bar.removeEventListener("pointerup", up);
      };
      bar.addEventListener("pointermove", move);
      bar.addEventListener("pointerup", up);
    });
    bar.addEventListener("dblclick", () => set(DEFAULT));
    bar.addEventListener("keydown", (e) => {
      const now = parseInt(grid.style.getPropertyValue("--files-width"), 10) || DEFAULT;
      if (e.key === "ArrowLeft") { e.preventDefault(); set(now - 16); }
      if (e.key === "ArrowRight") { e.preventDefault(); set(now + 16); }
    });
  }

  get previewUrl() { return `${previewOrigin()}/preview/${this.sid}/`; }

  async setSession(sid) {
    this.sid = sid;
    this.current = null;
    this.setDirty(false);
    await this.refreshFiles();
    this.reloadPreview();
    if (this.tab === "code") await this.openDefault();
  }

  async refreshFiles() {
    if (!this.sid) return;
    const sid = this.sid;
    const data = await api.tree(sid);
    if (sid !== this.sid) return; // switched project meanwhile
    this.files = data.files;
    this.folders = data.folders;
    $("file-count").textContent = this.files.length ? String(this.files.length) : "";
    this.tree.setData(data);
  }

  /** PRISM is working on this project: file actions wait (see FileTree.setBusy). */
  setBusy(busy) {
    this.busy = busy;
    this.tree.setBusy(busy);
    for (const id of ["btn-new-file", "btn-new-folder"]) {
      $(id).disabled = busy;
      $(id).title = busy ? "Available when PRISM finishes" : $(id).getAttribute("aria-label");
    }
  }

  /** After New file / New folder / Rename / Delete in the Files panel. */
  async afterUserChange(paths, { removed, renamed, created } = {}) {
    await this.refreshFiles();
    clearTimeout(this.reloadTimer);
    this.reloadTimer = setTimeout(() => this.reloadPreview(), 300);
    const cur = this.current;
    if (renamed && cur && (cur === renamed.from || cur.startsWith(`${renamed.from}/`))) {
      this.current = renamed.to + cur.slice(renamed.from.length);
    } else if (removed && cur && (cur === removed || cur.startsWith(`${removed}/`))) {
      this.current = null;
      this.setDirty(false);
      if (this.tab === "code") await this.openDefault();
    }
    if (created) await this.openFile(created, { force: !this.dirty });
    this.markActiveFile();
  }

  markActiveFile() {
    this.tree.setCurrent(this.current, this.live ? this.live.path : null);
    $("code-path").textContent = this.live ? `Writing ${this.live.path || "a new file"}…` : this.current || "No file open";
    $("code-path").classList.toggle("live", Boolean(this.live));
    $("btn-save").disabled = !this.current || !this.dirty;
  }

  async setTab(name, { open = true } = {}) {
    this.tab = name;
    if (name !== "code") this.autoTab = false;
    document.querySelectorAll(".tab[data-tab]").forEach((b) => b.classList.toggle("active", b.dataset.tab === name));
    $("tab-code").hidden = name !== "code";
    $("tab-preview").hidden = name !== "preview";
    $("preview-tools").hidden = name !== "preview";
    if (name === "code" && open) await this.openDefault();
    else if (name !== "code") this.layoutDevice();
  }

  // ---------- live code: the file PRISM is writing appears here as it is written ----------

  /** Opens the Code tab for live code, unless the user picked a tab in the last 30 seconds. */
  showCodeForLive() {
    if (!settings.liveCode) return;
    if (this.tab === "code" || Date.now() - this.userTabAt < 30_000) return;
    this.autoTab = true;
    this.setTab("code", { open: false });
  }

  /** A new file (or a full rewrite) starts streaming. False = leave the editor alone. */
  liveBegin(path) {
    if (this.dirty) return false; // the user's unsaved edits win
    this.showCodeForLive();
    this.live = { mode: "write", path, pos: 0, buf: "", ready: false };
    this.showBinary(null);
    this.ensureEditor().then(() => {
      const L = this.live;
      if (!L || L.mode !== "write") return;
      this.editor.setValue("", path || "x.txt");
      this.editor.setReadOnly(true);
      this.current = path || null;
      L.ready = true;
      this.markActiveFile();
      this.pump();
    });
    return true;
  }

  /** The file name arrived (it can come after the content). */
  liveName(path) {
    const L = this.live;
    if (!L || L.path === path) return;
    L.path = path;
    this.current = path;
    if (L.ready) this.editor.setLanguage(path);
    this.markActiveFile();
  }

  /** An edit starts: open the file; the new text streams in where the old text was. */
  liveBeginEdit(path) {
    if (this.dirty) return false;
    this.showCodeForLive();
    this.live = { mode: "edit", path, pos: null, buf: "", ready: false, pendingOld: null };
    this.showBinary(null);
    const L = this.live;
    this.ensureEditor()
      .then(() => api.readFile(this.sid, path))
      .then((data) => {
        if (this.live !== L || data.binary) return;
        this.editor.setValue(data.content, path);
        this.editor.setReadOnly(true);
        this.current = path;
        L.ready = true;
        if (L.pendingOld !== null) this.liveLocate(L.pendingOld);
        this.markActiveFile();
      })
      .catch(() => { if (this.live === L) this.live = null; });
    return true;
  }

  liveLocate(oldText) {
    const L = this.live;
    if (!L) return;
    if (!L.ready) { L.pendingOld = oldText; return; }
    const at = this.editor.indexOf(oldText);
    if (at < 0) { L.failed = true; return; } // the saved file is reloaded when the edit lands
    this.editor.replaceRange(at, at + oldText.length, "");
    L.pos = at;
    this.pump();
  }

  liveAppend(text) {
    const L = this.live;
    if (!L) return;
    L.buf += text;
    // The file name may come after the content: colour the code by what it looks like.
    if (!L.path && !L.guessed && L.ready) {
      L.sample = (L.sample || "") + text;
      const lang = guessFileName(L.sample);
      if (lang) { L.guessed = true; this.editor.setLanguage(lang); }
    }
    this.pump();
  }

  /** Types the waiting text at a steady pace: catches up quickly on a burst, never stalls. */
  pump() {
    if (this.pumpRaf) return;
    let last = performance.now();
    const step = (t) => {
      this.pumpRaf = 0;
      const L = this.live;
      if (!L || !L.ready || !L.buf || L.failed || (L.mode === "edit" && L.pos === null)) return;
      const dt = Math.min(t - last, 100);
      last = t;
      const n = Math.max(1, Math.ceil(Math.max(L.buf.length * (1 - Math.exp(-dt / 120)), (1500 * dt) / 1000)));
      const chunk = L.buf.slice(0, n);
      L.buf = L.buf.slice(n);
      const at = L.mode === "edit" ? L.pos : this.editor.length();
      this.editor.replaceRange(at, at, chunk);
      if (L.mode === "edit") L.pos += chunk.length;
      if (L.buf) this.pumpRaf = requestAnimationFrame(step);
    };
    this.pumpRaf = requestAnimationFrame(step);
  }

  /** The write finished (or stopped): show the rest, then the saved file replaces it. */
  liveEnd() {
    const L = this.live;
    if (!L) return;
    if (L.ready && L.buf && !L.failed && !(L.mode === "edit" && L.pos === null)) {
      const at = L.mode === "edit" ? L.pos : this.editor.length();
      this.editor.replaceRange(at, at, L.buf);
    }
    cancelAnimationFrame(this.pumpRaf);
    this.pumpRaf = 0;
    this.live = null;
    if (this.editor) this.editor.setReadOnly(false);
    this.markActiveFile();
  }

  setDevice(device) {
    this.device = device;
    this.landscape = false;
    document.querySelectorAll(".device").forEach((b) => b.classList.toggle("active", b.dataset.device === device));
    $("btn-rotate").disabled = device === "desktop";
    this.layoutDevice();
  }

  /** Renders the app at the device's real size and scales it down to fit the panel. */
  layoutDevice() {
    const frame = $("device-frame");
    const iframe = $("preview-frame");
    const label = $("device-label");
    const spec = DEVICES[this.device];
    frame.dataset.device = this.device;
    if (!spec) {
      frame.style.width = frame.style.height = "";
      iframe.style.width = iframe.style.height = iframe.style.transform = "";
      label.hidden = true;
      return;
    }
    const stage = $("stage");
    const w = this.landscape ? spec.h : spec.w;
    const h = this.landscape ? spec.w : spec.h;
    const scale = Math.min(1, (stage.clientWidth - STAGE_PAD * 2) / w, (stage.clientHeight - STAGE_PAD * 2 - LABEL_SPACE) / h);
    const s = Math.max(0.1, scale);
    frame.style.width = `${Math.round(w * s)}px`;
    frame.style.height = `${Math.round(h * s)}px`;
    iframe.style.width = `${w}px`;
    iframe.style.height = `${h}px`;
    iframe.style.transform = `scale(${s})`;
    label.hidden = false;
    label.textContent = `${spec.name} · ${w} × ${h}${s < 1 ? ` · ${Math.round(s * 100)}%` : ""}`;
  }

  /** Errors the preview reported after loading (self-check). */
  setPreviewErrors(errors) {
    this.previewErrors = errors;
    const badge = $("preview-errors");
    badge.hidden = !errors.length;
    badge.textContent = String(errors.length);
    badge.title = errors.map((e) => e.message).join("\n");
    this.onPreviewErrors?.(errors);
  }

  /** "Select" mode: click something in the app to tell PRISM what to change. */
  setPicking(on, tell = true) {
    this.picking = on;
    $("btn-pick").classList.toggle("active", on);
    $("btn-pick").setAttribute("aria-pressed", String(on));
    if (on && this.tab !== "preview") this.setTab("preview");
    if (tell) $("preview-frame").contentWindow?.postMessage({ prism: "pick", on }, "*");
  }

  reloadPreview() {
    if (!this.sid) return;
    clearTimeout(this.reloadTimer); // one load, not a second one right after
    this.previewErrors = null;
    $("preview-errors").hidden = true;
    $("preview-frame").src = `${this.previewUrl}?t=${Date.now()}`;
    $("btn-open").href = this.previewUrl;
  }

  async ensureEditor() {
    if (!this.editorPromise) {
      this.editorPromise = createEditor($("editor"), () => this.setDirty(true)).then((ed) => (this.editor = ed));
    }
    return this.editorPromise;
  }

  async openDefault() {
    await this.ensureEditor();
    if (this.current && this.files.some((f) => f.path === this.current)) return this.markActiveFile();
    const first = this.files.find((f) => f.path === "index.html") || this.files[0];
    if (first) await this.openFile(first.path, { force: true });
    else { this.current = null; this.editor.setValue("", "x.txt"); this.editor.setReadOnly(true); this.markActiveFile(); }
  }

  async openFile(path, { force = false } = {}) {
    if (!force && this.dirty && path !== this.current && !confirm("Discard unsaved changes?")) return;
    if (this.tab !== "code") { this.tab = "code"; await this.setTab("code"); }
    await this.ensureEditor();
    const data = await api.readFile(this.sid, path);
    this.current = path;
    this.showBinary(data.binary ? path : null);
    if (data.binary) {
      this.editor.setValue("", "x.txt");
      this.editor.setReadOnly(true);
    } else {
      this.editor.setValue(data.content, path);
      this.editor.setReadOnly(false);
    }
    this.setDirty(false);
  }

  /** Photos, PDFs, zips...: a calm note with Open instead of unreadable text in the editor. */
  showBinary(path) {
    const note = $("binary-note");
    note.hidden = !path;
    $("editor").hidden = Boolean(path);
    if (!path) return;
    const f = this.files.find((x) => x.path === path);
    $("binary-name").textContent = path.slice(path.lastIndexOf("/") + 1);
    $("binary-size").textContent = f ? formatSize(f.size) : "";
    $("binary-open").href = this.previewUrl + path.split("/").map(encodeURIComponent).join("/");
  }

  setDirty(dirty) {
    this.dirty = dirty;
    $("dirty").hidden = !dirty;
    this.markActiveFile();
  }

  async save() {
    if (!this.current || !this.dirty) return;
    await api.saveFile(this.sid, this.current, this.editor.getValue());
    this.setDirty(false);
    this.toast(`Saved ${this.current}`);
    await this.refreshFiles();
    this.markActiveFile();
    this.reloadPreview();
  }

  /** Called when the agent (or the user) changes files. */
  async onFilesChanged(paths) {
    this.tree.markChanged(paths); // quiet dots on what PRISM changed
    await this.refreshFiles();
    clearTimeout(this.reloadTimer);
    this.reloadTimer = setTimeout(() => this.reloadPreview(), 400);
    if (this.current && paths.includes(this.current) && !this.dirty && !this.live) {
      if (this.files.some((f) => f.path === this.current)) {
        if (this.tab === "code") await this.openFile(this.current, { force: true });
      } else {
        this.current = null;
        if (this.tab === "code") await this.openDefault();
      }
    }
    this.markActiveFile();
  }
}
