// Sidebar: every project (app) with its chats. The history is saved on the server, so any
// chat can be reopened with its full conversation.
import { html, render, useState, useEffect, useRef } from "../vendor/preact-htm.module.js";
import { ICON_PATHS } from "./icon-paths.js";

const Icon = ({ name, size = 16 }) => html`
  <svg class="icon" width=${size} height=${size} viewBox="0 0 256 256" fill="currentColor" aria-hidden="true">
    <path d=${ICON_PATHS[name] || ICON_PATHS.file} />
  </svg>`;

function Rename({ value, onDone }) {
  const ref = useRef(null);
  const [text, setText] = useState(value);
  useEffect(() => { ref.current.focus(); ref.current.select(); }, []);
  const finish = (save) => onDone(save && text.trim() && text.trim() !== value ? text.trim() : null);
  return html`<input ref=${ref} class="rename" value=${text} maxLength="80" aria-label="New name"
    onInput=${(e) => setText(e.currentTarget.value)} onBlur=${() => finish(true)}
    onKeyDown=${(e) => { if (e.key === "Enter") finish(true); if (e.key === "Escape") finish(false); }} />`;
}

/** The ⋯ menu of a project or chat. */
function Menu({ items, onClose }) {
  const ref = useRef(null);
  useEffect(() => {
    const away = (e) => { if (!ref.current?.contains(e.target)) onClose(); };
    const esc = (e) => { if (e.key === "Escape") onClose(); };
    setTimeout(() => document.addEventListener("mousedown", away), 0);
    document.addEventListener("keydown", esc);
    return () => { document.removeEventListener("mousedown", away); document.removeEventListener("keydown", esc); };
  }, []);
  return html`
    <div class="menu" ref=${ref} role="menu">
      ${items.map((it) => html`
        <button type="button" role="menuitem" class=${it.danger ? "danger" : ""} onClick=${() => { onClose(); it.run(); }}>
          <${Icon} name=${it.icon} size=${14} />${it.label}
        </button>`)}
    </div>`;
}

function Item({ cls, icon, label, active, busy, renaming, onOpen, onRename, menu, children }) {
  const [menuOpen, setMenuOpen] = useState(false);
  return html`
    <div class=${`item ${cls}${active ? " active" : ""}${menuOpen ? " open" : ""}`}>
      ${renaming
        ? html`<span class="item-icon"><${Icon} name=${icon} size=${14} /></span><${Rename} value=${label} onDone=${onRename} />`
        : html`
          <button class="item-main" type="button" onClick=${onOpen} title=${label} aria-current=${active ? "page" : undefined}>
            <span class="item-icon">${busy ? html`<span class="spinner"></span>` : html`<${Icon} name=${icon} size=${14} />`}</span>
            <span class="item-label">${label}</span>
          </button>
          ${children}
          <button class="item-more" type="button" aria-label=${`More for ${label}`} onClick=${() => setMenuOpen(!menuOpen)}><${Icon} name="dots-three" size=${14} /></button>`}
      ${menuOpen && html`<${Menu} items=${menu} onClose=${() => setMenuOpen(false)} />`}
    </div>`;
}

function Sidebar({ app }) {
  const [, setV] = useState(0);
  useEffect(() => {
    const off = app.onSidebarChange(() => setV((n) => n + 1));
    setV((n) => n + 1); // catch up on anything that changed before this subscription
    return off;
  }, []);
  const { projects, pid, cid, renaming } = app.state;
  const [open, setOpen] = useState(() => new Set());
  const isOpen = (id) => id === pid || open.has(id);
  const toggle = (id) => { const next = new Set(open); next.has(id) ? next.delete(id) : next.add(id); setOpen(next); };

  return html`
    <div class="sidebar-inner">
      <button class="btn new-project" type="button" onClick=${() => app.newProject()}><${Icon} name="plus" size=${14} />New project</button>
      <div class="tree" role="tree">
        ${projects.map((p) => html`
          <div class="project" key=${p.id}>
            <${Item} cls="project-row" icon=${isOpen(p.id) ? "caret-down" : "caret-right"} label=${p.name}
              active=${false} busy=${false} renaming=${renaming === p.id}
              onOpen=${() => (p.id === pid ? toggle(p.id) : app.openProject(p))}
              onRename=${(name) => app.renameProject(p, name)}
              menu=${[
                { icon: "note-pencil", label: "New chat", run: () => app.newChat(p.id) },
                { icon: "pencil-simple", label: "Rename", run: () => app.startRename(p.id) },
                { icon: "copy", label: "Copy ID", run: () => app.copy(p.id) },
                { icon: "trash", label: "Delete project", danger: true, run: () => app.deleteProject(p) },
              ]} />
            ${isOpen(p.id) && html`
              <div class="chats" role="group">
                ${p.chats.map((c) => html`
                  <${Item} key=${c.id} cls="chat-row" icon="chat-circle" label=${c.title}
                    active=${c.id === cid} busy=${p.running_chat === c.id} renaming=${renaming === c.id}
                    onOpen=${() => app.openChat(p.id, c.id)}
                    onRename=${(title) => app.renameChat(c, title)}
                    menu=${[
                      { icon: "pencil-simple", label: "Rename", run: () => app.startRename(c.id) },
                      { icon: "trash", label: "Delete chat", danger: true, run: () => app.deleteChat(p, c) },
                    ]} />`)}
                <button class="new-chat" type="button" onClick=${() => app.newChat(p.id)}><${Icon} name="plus" size=${12} />New chat</button>
              </div>`}
          </div>`)}
      </div>
      <div class="sidebar-foot">
        <button class="foot-btn" type="button" onClick=${() => app.openSettings()}><${Icon} name="gear-six" />Settings</button>
      </div>
    </div>`;
}

export function mountSidebar(container, app) {
  render(html`<${Sidebar} app=${app} />`, container);
}
