// App shell: the history sidebar (projects and their chats), layout, and wiring the chat
// stream to the workspace.
import { api } from "./api.js";
import { ChatStore } from "./chat/store.js";
import { mountChat } from "./chat/view.js";
import { hydrateIcons } from "./icons.js";
import { LiveCode } from "./livecode.js";
import { initSettings, openSettings, requestOptions, settings } from "./settings.js";
import { mountSidebar } from "./sidebar.js";
import { Workspace } from "./workspace.js";

const $ = (id) => document.getElementById(id);
const NARROW = window.matchMedia("(max-width: 860px)");

const local = {
  get(key) { try { return localStorage.getItem(key); } catch { return null; } },
  set(key, value) { try { localStorage.setItem(key, value); } catch { /* storage unavailable */ } },
};

let toastTimer;
function toast(text) {
  const t = $("toast");
  t.textContent = text;
  t.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => (t.hidden = true), 2200);
}

const workspace = new Workspace({ toast });
const liveCode = new LiveCode(workspace);
const chat = new ChatStore({
  toast,
  requestOptions,
  onFilesChanged: (paths) => { if (chat.projectId === app.state.pid) workspace.onFilesChanged(paths); },
  // The file PRISM is writing streams into the Code editor (only for the project on screen).
  onCode: (ev, step, projectId) => {
    if (projectId !== app.state.pid || !settings.liveCode) return;
    if (ev.type === "done") liveCode.stop();
    else liveCode.onEvent(ev, step);
  },
  onTurnFinished: (changedFiles) => {
    // Back to the Preview when the build ends (unless the user chose the Code tab themselves).
    if (changedFiles && (workspace.tab !== "code" || workspace.autoTab)) workspace.setTab("preview");
    // A fresh load after the whole reply, so the self-check sees the finished app. (The reloads
    // during the build report too early: the chat only listens once the reply has ended.)
    if (changedFiles && chat.projectId === app.state.pid) workspace.reloadPreview();
    app.refresh();
  },
});

workspace.onPreviewErrors = (errors) => chat.onPreviewErrors(errors);
workspace.onPicked = (element) => chat.setPendingElement(element);
chat.onBusy = (busy) => workspace.setBusy(busy);
chat.autoFix = () => settings.autoFix;

// After a restore the files changed on disk: refresh the file list, editor and preview.
chat.onRestored = () => workspace.onFilesChanged(workspace.files.map((f) => f.path).concat(workspace.current ? [workspace.current] : []));

// ---------- projects and chats ----------

const app = {
  state: { projects: [], pid: null, cid: null, renaming: null },
  listeners: new Set(),
  onSidebarChange(fn) { this.listeners.add(fn); return () => this.listeners.delete(fn); },
  changed() { this.listeners.forEach((fn) => fn()); renderCrumbs(); },

  project(id = this.state.pid) { return this.state.projects.find((p) => p.id === id); },

  async refresh() {
    this.state.projects = await api.projects();
    this.changed();
  },

  /** Opens a chat with its whole saved conversation. */
  async openChat(pid, cid) {
    const projectChanged = pid !== this.state.pid;
    this.state.pid = pid;
    this.state.cid = cid;
    local.set("prism.chat", cid);
    this.changed();
    if (NARROW.matches) setSidebar(false);
    const [history, status] = await Promise.all([
      api.messages(cid),
      api.status(cid),
      projectChanged ? workspace.setSession(pid) : null,
    ]);
    if (this.state.cid !== cid) return; // the user already moved on
    chat.load({ chatId: cid, projectId: pid, projectName: this.project(pid)?.name || "", history, status });
    $("btn-download").href = api.downloadUrl(pid);
  },

  async openProject(p) {
    const first = p.chats[0] || (await api.createChat(p.id));
    if (!p.chats.length) await this.refresh();
    await this.openChat(p.id, first.id);
  },

  async newProject() {
    const { project, chat: c } = await api.createProject("Untitled app");
    await this.refresh();
    await this.openChat(project.id, c.id);
    // After the new chat has rendered, so its message box does not take the focus back.
    requestAnimationFrame(() => requestAnimationFrame(() => this.startRename(project.id)));
  },

  async newChat(pid) {
    const c = await api.createChat(pid);
    await this.refresh();
    await this.openChat(pid, c.id);
  },

  startRename(id) { this.state.renaming = id; this.changed(); },

  async renameProject(p, name) {
    this.state.renaming = null;
    if (name) await api.renameProject(p.id, name).catch((e) => toast(e.message));
    await this.refresh();
  },

  async renameChat(c, title) {
    this.state.renaming = null;
    if (title) await api.renameChat(c.id, title).catch((e) => toast(e.message));
    await this.refresh();
  },

  async deleteProject(p) {
    if (!confirm(`Delete “${p.name}”, its chats and all its files? This cannot be undone.`)) return;
    try { await api.deleteProject(p.id); } catch (e) { return toast(e.message); }
    await this.refresh();
    if (p.id === this.state.pid) await this.openFirst();
    toast("Project deleted");
  },

  async deleteChat(p, c) {
    if (!confirm(`Delete the chat “${c.title}”? The project's files stay.`)) return;
    try { await api.deleteChat(c.id); } catch (e) { return toast(e.message); }
    await this.refresh();
    if (c.id === this.state.cid) {
      const rest = this.project(p.id)?.chats || [];
      if (rest.length) await this.openChat(p.id, rest[0].id);
      else await this.newChat(p.id);
    }
  },

  openSettings,

  copy(text) {
    navigator.clipboard?.writeText(text).then(() => toast("Copied"), () => toast(text));
  },

  /** The saved chat, else the most recent one, else a brand-new project. */
  async openFirst() {
    if (!this.state.projects.length) {
      await api.createProject("My first app");
      await this.refresh();
    }
    const saved = local.get("prism.chat");
    for (const p of this.state.projects) {
      if (p.chats.some((c) => c.id === saved)) return this.openChat(p.id, saved);
    }
    return this.openProject(this.state.projects[0]);
  },
};

function renderCrumbs() {
  const p = app.project();
  const c = p?.chats.find((x) => x.id === app.state.cid);
  $("crumb-project").textContent = p?.name || "";
  $("crumb-chat").textContent = c?.title || "";
  document.title = p ? `${p.name} · PRISM` : "PRISM";
}

// ---------- layout: sidebar, resizable divider, swap sides ----------

function setSidebar(open) {
  document.body.classList.toggle("sidebar-closed", !open);
  $("scrim").hidden = !(open && NARROW.matches);
  if (!NARROW.matches) local.set("prism.sidebar", open ? "1" : "0");
}

function initLayout() {
  setSidebar(NARROW.matches ? false : local.get("prism.sidebar") !== "0");
  $("btn-sidebar").onclick = () => setSidebar(document.body.classList.contains("sidebar-closed"));
  $("scrim").onclick = () => setSidebar(false);
  NARROW.addEventListener("change", () => setSidebar(!NARROW.matches && local.get("prism.sidebar") !== "0"));

  const split = $("split");
  const divider = $("divider");
  const savedWidth = local.get("prism.chatWidth");
  if (savedWidth) document.documentElement.style.setProperty("--chat-width", savedWidth);
  if (local.get("prism.swapped") === "1") split.classList.add("swapped");

  $("btn-swap").onclick = () => {
    split.classList.toggle("swapped");
    local.set("prism.swapped", split.classList.contains("swapped") ? "1" : "0");
  };

  divider.addEventListener("pointerdown", (e) => {
    divider.setPointerCapture(e.pointerId);
    divider.classList.add("dragging");
    document.body.classList.add("dragging");
    const rect = split.getBoundingClientRect();
    const move = (ev) => {
      let pct = ((ev.clientX - rect.left) / rect.width) * 100;
      if (split.classList.contains("swapped")) pct = 100 - pct;
      const width = `${Math.min(70, Math.max(22, pct)).toFixed(1)}%`;
      document.documentElement.style.setProperty("--chat-width", width);
      local.set("prism.chatWidth", width);
    };
    const up = () => {
      divider.classList.remove("dragging");
      document.body.classList.remove("dragging");
      divider.removeEventListener("pointermove", move);
      divider.removeEventListener("pointerup", up);
    };
    divider.addEventListener("pointermove", move);
    divider.addEventListener("pointerup", up);
  });
}

// ---------- boot ----------

async function init() {
  hydrateIcons();
  initLayout();
  mountSidebar($("sidebar"), app);
  mountChat($("chat"), chat, { onOpenFile: (path) => workspace.openFile(path) });

  const cfg = await api.config();
  initSettings(cfg); // .env defaults, then what this user chose
  if (!cfg.has_api_key) toast("No API key: set GLM_API_KEY in prism/.env and restart");

  await app.refresh();
  await app.openFirst();
}

init().catch((err) => toast(`Could not start PRISM: ${err.message}`));
