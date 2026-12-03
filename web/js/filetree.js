// The Files panel: a folder tree with New file / New folder / Rename / Delete.
// Rows are rebuilt in one go on each update, while open folders (saved per project),
// the scroll position and keyboard focus are kept, so the tree never jumps.
import { api } from "./api.js";
import { fileIcon } from "./chat/format.js";
import { iconSvg } from "./icons.js";

const RESERVED = /^(con|prn|aux|nul|com[1-9]|lpt[1-9])(\..*)?$/i;
const BAD_CHARS = /[\\/:*?"<>|]/;
const BIG_FOLDER = 12; // folders with more entries start closed

const base = (p) => p.slice(p.lastIndexOf("/") + 1);
const parent = (p) => (p.includes("/") ? p.slice(0, p.lastIndexOf("/")) : "");
const join = (dir, name) => (dir ? `${dir}/${name}` : name);
const byName = (a, b) => a.localeCompare(b, undefined, { sensitivity: "base", numeric: true });

function el(tag, cls, text) {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text != null) e.textContent = text;
  return e;
}

export class FileTree {
  /** host: the <ul>; hooks: { getSid, onOpen(path), onChanged(paths, {removed}), toast(msg) } */
  constructor(host, hooks) {
    this.host = host;
    this.hooks = hooks;
    this.files = [];
    this.folders = [];
    this.current = null;
    this.livePath = null;
    this.busy = false;
    this.changed = new Set(); // changed by PRISM since last opened (quiet dot)
    this.closed = new Set(); // folders the user closed; every other folder is open
    this.seen = new Set();   // folders already shown once (a big new folder starts closed)
    this.openFor = null;
    this.edit = null;         // {mode: "rename"|"file"|"folder", path?, dir?, error?}
    this.focusPath = null;
    this.menu = null;
    host.setAttribute("role", "tree");
    host.setAttribute("aria-label", "Project files");
    host.addEventListener("keydown", (e) => this.onKey(e));
    host.addEventListener("contextmenu", (e) => {
      const row = e.target.closest("li[data-path]");
      if (!row) return;
      e.preventDefault();
      this.showMenu(row.dataset.path, row.dataset.kind, { x: e.clientX, y: e.clientY });
    });
  }

  // ---------- state ----------

  setData({ files, folders }) {
    const sid = this.hooks.getSid();
    if (this.openFor !== sid) this.loadOpen(sid);
    this.closeBigNewFolders(folders, files);
    this.files = files;
    this.folders = folders;
    const known = new Set(files.map((f) => f.path));
    for (const p of this.changed) if (!known.has(p)) this.changed.delete(p);
    this.render();
  }

  setCurrent(current, livePath) {
    this.current = current;
    this.livePath = livePath || null;
    if (current) this.changed.delete(current);
    this.reveal(livePath || current);
    this.render();
  }

  setBusy(busy) {
    if (this.busy === busy) return;
    this.busy = busy;
    if (busy) { this.edit = null; this.inputEl = null; this.closeMenu(); }
    this.render();
  }

  markChanged(paths) {
    const files = new Set(this.files.map((f) => f.path));
    for (const p of paths) if (p !== this.current && (files.has(p) || !this.folders.includes(p))) this.changed.add(p);
  }

  isOpen(dir) { return !this.closed.has(dir); }

  setOpen(dir, open) {
    if (open) this.closed.delete(dir); else this.closed.add(dir);
  }

  loadOpen(sid) {
    this.openFor = sid;
    let saved = null;
    try { saved = JSON.parse(localStorage.getItem(`prism.tree2.${sid}`) || "null"); } catch { /* storage off */ }
    this.closed = new Set(saved?.closed || []);
    this.seen = new Set(saved?.seen || []);
  }

  /** New folders (made by you or PRISM) appear open, except big ones (30 photos in assets/). */
  closeBigNewFolders(folders, files) {
    const fresh = folders.filter((d) => !this.seen.has(d));
    if (!fresh.length) return;
    const count = {};
    for (const p of [...files.map((f) => f.path), ...folders]) count[parent(p)] = (count[parent(p)] || 0) + 1;
    for (const d of fresh) {
      this.seen.add(d);
      if ((count[d] || 0) > BIG_FOLDER) this.closed.add(d);
    }
    this.saveOpen();
  }

  saveOpen() {
    try {
      localStorage.setItem(`prism.tree2.${this.openFor}`, JSON.stringify({ closed: [...this.closed], seen: [...this.seen] }));
    } catch { /* storage off */ }
  }

  reveal(path) {
    if (!path) return;
    let d = parent(path);
    let added = false;
    while (d) { if (!this.isOpen(d)) { this.setOpen(d, true); added = true; } d = parent(d); }
    if (added) this.saveOpen();
  }

  toggle(dir, force) {
    this.setOpen(dir, force ?? !this.isOpen(dir));
    this.saveOpen();
    this.render();
  }

  // ---------- rendering ----------

  /** Nested entries: {dirs: Map(name -> node), files: [paths]} */
  build() {
    const rootNode = { path: "", dirs: new Map(), files: [] };
    const dirNode = (path) => {
      if (!path) return rootNode;
      const up = dirNode(parent(path));
      let node = up.dirs.get(base(path));
      if (!node) { node = { path, dirs: new Map(), files: [] }; up.dirs.set(base(path), node); }
      return node;
    };
    for (const d of this.folders) dirNode(d);
    const paths = this.files.map((f) => f.path);
    if (this.livePath && !paths.includes(this.livePath)) paths.push(this.livePath); // being written
    for (const p of paths) dirNode(parent(p)).files.push(p);
    return rootNode;
  }

  render() {
    const scroll = this.host.scrollTop;
    const hadFocus = this.host.contains(document.activeElement) && !document.activeElement.matches("input");
    const rows = [];
    const walk = (node, depth) => {
      if (this.edit && this.edit.mode !== "rename" && this.edit.dir === node.path) rows.push(this.inputRow(depth));
      for (const name of [...node.dirs.keys()].sort(byName)) {
        const child = node.dirs.get(name);
        const isOpen = this.isOpen(child.path);
        rows.push(this.row(child.path, "dir", depth, isOpen));
        if (isOpen) walk(child, depth + 1);
      }
      for (const p of node.files.sort((a, b) => byName(base(a), base(b)))) rows.push(this.row(p, "file", depth));
    };
    walk(this.build(), 0);
    if (!rows.length) {
      const li = el("li", "none", this.busy ? "PRISM is creating files…" : "No files yet. Ask PRISM to build something, or add a file.");
      rows.push(li);
    }
    this.host.replaceChildren(...rows);
    this.host.scrollTop = scroll;
    // Roving focus: one row is tabbable (the focused one, else the open file, else the first).
    const items = [...this.host.querySelectorAll("li[data-path]")];
    const target = items.find((r) => r.dataset.path === this.focusPath) || items.find((r) => r.dataset.path === this.current) || items[0];
    if (target) target.tabIndex = 0;
    if (hadFocus && target) target.focus({ preventScroll: true });
    const input = this.host.querySelector("input.tree-input");
    if (input && document.activeElement !== input) {
      input.focus({ preventScroll: true });
      if (input.dataset.fresh) { input.select(); delete input.dataset.fresh; }
    }
    const live = this.host.querySelector("li.writing");
    if (live) live.scrollIntoView({ block: "nearest" });
  }

  row(path, kind, depth, isOpen) {
    const li = el("li", "tree-row");
    li.dataset.path = path;
    li.dataset.kind = kind;
    li.tabIndex = -1;
    li.setAttribute("role", "treeitem");
    li.setAttribute("aria-level", String(depth + 1));
    li.style.setProperty("--depth", depth);
    li.title = path;
    if (kind === "dir") li.setAttribute("aria-expanded", String(isOpen));
    const writing = path === this.livePath;
    li.classList.toggle("active", path === this.current);
    li.classList.toggle("writing", writing);

    const caret = el("span", "caret");
    if (kind === "dir") caret.innerHTML = iconSvg(isOpen ? "caret-down" : "caret-right", 12);
    const icon = el("span", "f-icon");
    icon.innerHTML = iconSvg(kind === "dir" ? "folder-simple" : fileIcon(path), 16);

    if (this.edit?.mode === "rename" && this.edit.path === path) {
      li.append(caret, icon, this.input(base(path)));
      if (this.edit.error) li.append(el("span", "tree-error", this.edit.error));
      li.classList.add("editing");
      return li;
    }
    const name = el("span", "name", base(path));
    li.append(caret, icon, name);
    if (writing) li.append(el("span", "dot live", ""));
    else if (this.changed.has(path)) { const d = el("span", "dot", ""); d.title = "Changed by PRISM"; li.append(d); }

    const more = el("button", "btn sm icon-only ghost more");
    more.type = "button";
    more.tabIndex = -1;
    more.setAttribute("aria-label", `Actions for ${base(path)}`);
    more.innerHTML = iconSvg("dots-three", 14);
    more.onclick = (e) => { e.stopPropagation(); this.showMenu(path, kind, more); };
    li.append(more);

    li.onclick = () => {
      this.focusPath = path;
      if (kind === "dir") this.toggle(path);
      else this.hooks.onOpen(path);
    };
    return li;
  }

  inputRow(depth) {
    const li = el("li", "tree-row editing");
    li.style.setProperty("--depth", depth);
    const icon = el("span", "f-icon");
    icon.innerHTML = iconSvg(this.edit.mode === "folder" ? "folder-simple" : "file", 16);
    li.append(el("span", "caret"), icon, this.input(""));
    if (this.edit.error) li.append(el("span", "tree-error", this.edit.error));
    return li;
  }

  /** The name box. The same element is kept across re-renders (files refreshing, the open file
   *  changing), so typing is never interrupted; a new one only for a new edit. */
  input(value) {
    const key = `${this.edit.mode}|${this.edit.path || ""}|${this.edit.dir ?? ""}`;
    if (this.inputEl && this.inputEl.dataset.key === key) return this.inputEl;
    const input = el("input", "tree-input");
    input.dataset.key = key;
    input.dataset.fresh = "1";
    input.value = this.edit.draft ?? value;
    input.spellcheck = false;
    input.setAttribute("aria-label", this.edit.mode === "rename" ? "New name" : this.edit.mode === "folder" ? "Folder name" : "File name");
    let saving = false;
    const finish = async (commit) => {
      if (saving || this.inputEl !== input) return;
      if (!commit) { this.endEdit(); return; }
      saving = true;
      await this.commit(input.value.trim()); // a name error keeps this box open for another try
      saving = false;
    };
    input.onkeydown = (e) => {
      e.stopPropagation();
      if (e.key === "Enter") { e.preventDefault(); finish(true); }
      if (e.key === "Escape") { e.preventDefault(); finish(false); }
    };
    input.oninput = () => { this.edit.draft = input.value; };
    // Moving the box during a re-render also blurs it; it is focused again right away, so only a
    // real click elsewhere commits (or cancels when empty).
    input.onblur = () => setTimeout(() => { if (document.activeElement !== input) finish(Boolean(input.value.trim())); }, 0);
    input.onclick = (e) => e.stopPropagation();
    this.inputEl = input;
    return input;
  }

  endEdit() {
    this.edit = null;
    this.inputEl = null;
    this.render();
  }

  // ---------- actions ----------

  startNew(mode, dir = "") {
    if (this.busy) return;
    this.closeMenu();
    if (dir) this.setOpen(dir, true);
    this.inputEl = null;
    this.edit = { mode, dir };
    this.render();
  }

  startRename(path) {
    if (this.busy) return;
    this.closeMenu();
    this.inputEl = null;
    this.edit = { mode: "rename", path };
    this.render();
  }

  exists(path) {
    const low = path.toLowerCase();
    return this.files.some((f) => f.path.toLowerCase() === low) || this.folders.some((d) => d.toLowerCase() === low);
  }

  check(name, dir, self) {
    if (!name) return "Enter a name";
    if (BAD_CHARS.test(name)) return 'Not allowed: \\ / : * ? " < > |';
    if (RESERVED.test(name) || /[. ]$/.test(name)) return "Windows does not allow this name";
    const target = join(dir, name);
    if (this.exists(target) && target.toLowerCase() !== (self || "").toLowerCase()) return "That name is taken";
    return null;
  }

  async commit(name) {
    const e = this.edit;
    if (!e) return;
    const dir = e.mode === "rename" ? parent(e.path) : e.dir;
    if (e.mode === "rename" && name === base(e.path)) { this.endEdit(); return; }
    const error = this.check(name, dir, e.mode === "rename" ? e.path : null);
    if (error) { this.edit = { ...e, draft: name, error }; this.render(); return; }
    const sid = this.hooks.getSid();
    const target = join(dir, name);
    try {
      if (e.mode === "folder") await api.newFolder(sid, target);
      else if (e.mode === "file") await api.saveFile(sid, target, "");
      else await api.move(sid, e.path, target);
    } catch (err) {
      this.edit = { ...e, draft: name, error: err.message || "Could not do that" };
      this.render();
      return;
    }
    this.edit = null;
    this.inputEl = null;
    this.focusPath = target;
    if (e.mode === "folder") { this.seen.add(target); this.setOpen(target, true); }
    if (e.mode === "rename") { this.seen.add(target); this.setOpen(target, this.isOpen(e.path)); this.closed.delete(e.path); }
    this.saveOpen();
    await this.hooks.onChanged(e.mode === "rename" ? [e.path, target] : [target], {
      renamed: e.mode === "rename" ? { from: e.path, to: target } : null,
      created: e.mode === "file" ? target : null,
    });
  }

  async remove(path, kind) {
    if (this.busy) return;
    this.closeMenu();
    const inside = kind === "dir" ? this.files.filter((f) => f.path.startsWith(`${path}/`)).length : 0;
    const what = kind === "dir" ? `${base(path)}/${inside ? ` and ${inside} file${inside === 1 ? "" : "s"} in it` : ""}` : base(path);
    if (!confirm(`Delete ${what}?`)) return;
    const sid = this.hooks.getSid();
    try {
      if (kind === "dir") await api.deleteFolder(sid, path);
      else await api.deleteFile(sid, path);
    } catch (err) {
      this.hooks.toast(err.message || "Could not delete");
      return;
    }
    this.closed.delete(path);
    this.saveOpen();
    await this.hooks.onChanged([path], { removed: path });
  }

  showMenu(path, kind, anchor) {
    this.closeMenu();
    const menu = el("div", "menu tree-menu");
    menu.setAttribute("role", "menu");
    const items = kind === "dir"
      ? [["New file", "file", () => this.startNew("file", path)], ["New folder", "folder-simple-plus", () => this.startNew("folder", path)],
         ["Rename", "pencil-simple", () => this.startRename(path)], ["Delete", "trash", () => this.remove(path, kind), true]]
      : [["Rename", "pencil-simple", () => this.startRename(path)], ["Delete", "trash", () => this.remove(path, kind), true]];
    for (const [label, icon, run, danger] of items) {
      const b = el("button", danger ? "danger" : "");
      b.type = "button";
      b.setAttribute("role", "menuitem");
      b.innerHTML = iconSvg(icon, 14);
      b.append(label);
      b.disabled = this.busy;
      if (this.busy) b.title = "Available when PRISM finishes";
      b.onclick = (e) => { e.stopPropagation(); run(); };
      menu.append(b);
    }
    document.body.append(menu);
    const box = anchor instanceof Element ? anchor.getBoundingClientRect() : { left: anchor.x, right: anchor.x, bottom: anchor.y, top: anchor.y };
    const w = menu.offsetWidth, h = menu.offsetHeight;
    menu.style.position = "fixed";
    menu.style.left = `${Math.max(8, Math.min(box.right - w, innerWidth - w - 8))}px`;
    menu.style.top = `${box.bottom + h + 8 > innerHeight ? box.top - h - 2 : box.bottom + 2}px`;
    menu.style.right = "auto";
    this.menu = menu;
    menu.querySelector("button:not(:disabled)")?.focus();
    const close = (e) => {
      if (e.type === "keydown" && e.key !== "Escape") {
        if (["ArrowDown", "ArrowUp"].includes(e.key)) {
          e.preventDefault();
          const all = [...menu.querySelectorAll("button:not(:disabled)")];
          const i = all.indexOf(document.activeElement);
          all[(i + (e.key === "ArrowDown" ? 1 : -1) + all.length) % all.length]?.focus();
        }
        return;
      }
      if (e.type === "mousedown" && menu.contains(e.target)) return;
      this.closeMenu();
      if (e.type === "keydown") this.host.querySelector(`li[data-path="${CSS.escape(path)}"]`)?.focus();
    };
    this.menuClose = close;
    setTimeout(() => { document.addEventListener("mousedown", close); document.addEventListener("keydown", close); }, 0);
  }

  closeMenu() {
    if (!this.menu) return;
    this.menu.remove();
    this.menu = null;
    document.removeEventListener("mousedown", this.menuClose);
    document.removeEventListener("keydown", this.menuClose);
  }

  // ---------- keyboard ----------

  onKey(e) {
    const row = e.target.closest("li[data-path]");
    if (!row || e.target.matches("input")) return;
    const rows = [...this.host.querySelectorAll("li[data-path]")];
    const i = rows.indexOf(row);
    const { path, kind } = row.dataset;
    const focus = (r) => { if (r) { this.focusPath = r.dataset.path; rows.forEach((x) => (x.tabIndex = -1)); r.tabIndex = 0; r.focus(); } };
    const keys = {
      ArrowDown: () => focus(rows[i + 1]),
      ArrowUp: () => focus(rows[i - 1]),
      Home: () => focus(rows[0]),
      End: () => focus(rows[rows.length - 1]),
      ArrowRight: () => { if (kind === "dir") { if (!this.isOpen(path)) { this.focusPath = path; this.toggle(path, true); } else focus(rows[i + 1]); } },
      ArrowLeft: () => {
        if (kind === "dir" && this.isOpen(path)) { this.focusPath = path; this.toggle(path, false); }
        else focus(rows.find((r) => r.dataset.path === parent(path)));
      },
      Enter: () => row.click(),
      " ": () => row.click(),
      F2: () => this.startRename(path),
      Delete: () => this.remove(path, kind),
      ContextMenu: () => this.showMenu(path, kind, row.querySelector(".more")),
    };
    const key = e.shiftKey && e.key === "F10" ? "ContextMenu" : e.key;
    if (keys[key]) { e.preventDefault(); keys[key](); }
  }
}
