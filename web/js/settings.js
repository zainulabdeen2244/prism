// Settings: what the user can change. Saved in this browser (localStorage) and applied at
// once. Defaults come from the server's .env (GET /api/config).
import { html, render, useEffect, useState } from "../vendor/preact-htm.module.js";
import { api } from "./api.js";
import { ICON_PATHS } from "./icon-paths.js";

const KEY = "prism.settings";
const DEFAULTS = {
  theme: "dark",          // system | light | dark
  chatSize: "default",    // small | default | large
  thinking: "low",        // low | high  (how much the AI reasons before answering)
  model: "",              // "" = the server default (.env PRISM_MODEL)
  interactive: true,      // answers as cards with buttons (OpenUI)
  askBeforeCommands: true,
  editorFontSize: 13,
  editorWrap: false,
  liveCode: true,         // show code in the editor while PRISM writes it
  autoFix: true,          // fix errors the preview reports after a build (once per build)
  boostFirstBuild: true,  // High thinking for the first build of a new app
};
const CHAT_SIZES = { small: "13px", default: "14px", large: "16px" };
// Friendlier names for some models; any other id shows as written ("provider:model").
const MODEL_NAMES = {
  "glm:glm-4.5-flash": "GLM 4.5 Flash (free)", "glm:glm-4.7-flash": "GLM 4.7 Flash (free)",
  "glm:glm-5.3-flash": "GLM 5.3 Flash", "glm:glm-5.3": "GLM 5.3", "glm:glm-4.5-air": "GLM 4.5 Air",
  "openrouter:openrouter/auto": "OpenRouter Auto (picks a model)",
  "openrouter:nvidia/nemotron-3.5-super-vl:free": "Nemotron 3.5 Super (free)",
  "openrouter:google/gemma-4-31b-it:free": "Gemma 4 31B (free)",
};
/** "glm-4.5-flash" (saved by older versions) -> "glm:glm-4.5-flash". */
const fullModel = (m) => (!m ? "" : /^(glm|openai|gemini|deepseek|openrouter):/.test(m) ? m : `glm:${m}`);
const modelLabel = (m) => MODEL_NAMES[m] || m.slice(m.indexOf(":") + 1);
/** The menu, grouped by provider (only providers with a key in .env). */
function modelGroups() {
  const models = server.models || (server.model ? [server.model] : []);
  return (server.providers || []).filter((p) => p.ready)
    .map((p) => ({ name: p.name, models: models.filter((m) => m.startsWith(`${p.id}:`)) }))
    .filter((g) => g.models.length);
}

export const settings = { ...DEFAULTS };
let server = {};
const listeners = new Set();
const systemDark = window.matchMedia("(prefers-color-scheme: dark)");

export function onSettings(fn) { listeners.add(fn); return () => listeners.delete(fn); }
export const isDark = () => settings.theme === "dark" || (settings.theme === "system" && systemDark.matches);

function apply() {
  const root = document.documentElement;
  root.setAttribute("data-theme", isDark() ? "dark" : "light"); // "system" resolved here
  root.style.setProperty("--chat-fs", CHAT_SIZES[settings.chatSize] || CHAT_SIZES.default);
  listeners.forEach((fn) => fn(settings));
}
systemDark.addEventListener("change", apply);

/** Server defaults first, then what this user chose before. */
export function initSettings(cfg) {
  server = cfg || {};
  let saved = {};
  try { saved = JSON.parse(localStorage.getItem(KEY) || "{}"); } catch { /* storage unavailable */ }
  Object.assign(settings, DEFAULTS, {
    askBeforeCommands: cfg?.ask_before_bash ?? DEFAULTS.askBeforeCommands,
    thinking: cfg?.reasoning_effort || DEFAULTS.thinking,
  }, saved);
  settings.model = fullModel(settings.model);
  // A model whose provider key was removed from .env: fall back to the server default.
  if (settings.model && server.models && !server.models.includes(settings.model)) settings.model = "";
  apply();
}

export function setSetting(key, value) {
  settings[key] = value;
  try { localStorage.setItem(KEY, JSON.stringify(settings)); } catch { /* storage unavailable */ }
  apply();
}

/** What every chat request carries. */
export const requestOptions = () => ({
  ask_before_bash: settings.askBeforeCommands,
  reasoning_effort: settings.thinking,
  model: settings.model || undefined,
  boost_first_build: settings.boostFirstBuild,
  interactive_ui: settings.interactive,
});

// ---------- the dialog ----------

const Icon = ({ name, size = 16 }) => html`
  <svg class="icon" width=${size} height=${size} viewBox="0 0 256 256" fill="currentColor" aria-hidden="true">
    <path d=${ICON_PATHS[name] || ICON_PATHS.file} />
  </svg>`;

function Segmented({ value, options, onChange, label }) {
  return html`
    <div class="segmented" role="radiogroup" aria-label=${label}>
      ${options.map(([v, text, icon]) => html`
        <button type="button" role="radio" aria-checked=${value === v} class=${value === v ? "tab active" : "tab"} onClick=${() => onChange(v)}>
          ${icon && html`<${Icon} name=${icon} size=${14} />`}${text}
        </button>`)}
    </div>`;
}

function Switch({ checked, onChange, label }) {
  return html`
    <button type="button" role="switch" aria-checked=${checked} aria-label=${label} class=${checked ? "toggle on" : "toggle"} onClick=${() => onChange(!checked)}>
      <span class="knob"></span>
    </button>`;
}

function Row({ title, hint, children }) {
  return html`
    <div class="set-row">
      <div class="set-text"><div class="set-title">${title}</div>${hint && html`<div class="set-hint">${hint}</div>`}</div>
      <div class="set-control">${children}</div>
    </div>`;
}

const n = (v) => Math.round(v || 0).toLocaleString("en-US");

/** Tokens per project: what was sent (and how much came from GLM's cache) and written. */
function UsageView({ usage }) {
  if (!usage) return html`<div class="set-hint" style="padding:8px 0">Loading…</div>`;
  const t = usage.total;
  if (!t || !t.calls) return html`<div class="set-hint" style="padding:8px 0">No usage yet.</div>`;
  const cachedPct = t.prompt ? Math.round((t.cached / t.prompt) * 100) : 0;
  return html`
    <div class="usage-grid">
      <div><span class="u-num">${n(t.prompt + t.completion)}</span><span class="u-label">tokens in total</span></div>
      <div><span class="u-num">${n(t.prompt)}</span><span class="u-label">sent · ${cachedPct}% from cache</span></div>
      <div><span class="u-num">${n(t.completion)}</span><span class="u-label">written by the AI</span></div>
      <div><span class="u-num">${n(t.calls)}</span><span class="u-label">AI calls</span></div>
    </div>
    <table class="usage-table">
      <thead><tr><th>Project</th><th>Sent</th><th>Written</th><th>Calls</th></tr></thead>
      <tbody>${usage.projects.slice(0, 6).map((p) => html`
        <tr><td>${p.name}</td><td>${n(p.prompt)}</td><td>${n(p.completion)}</td><td>${n(p.calls)}</td></tr>`)}</tbody>
    </table>`;
}

function SettingsDialog({ onClose }) {
  const [, setV] = useState(0);
  const [cacheNote, setCacheNote] = useState("");
  const [usage, setUsage] = useState(null);
  useEffect(() => { api.usage().then(setUsage).catch(() => setUsage({ total: null, projects: [] })); }, []);
  useEffect(() => onSettings(() => setV((n) => n + 1)), []);
  useEffect(() => {
    const esc = (e) => { if (e.key === "Escape") onClose(); };
    document.addEventListener("keydown", esc);
    return () => document.removeEventListener("keydown", esc);
  }, []);
  const s = settings;
  const clearCache = async () => {
    try {
      const { removed } = await api.clearCache();
      setCacheNote(`Removed ${removed} saved answer${removed === 1 ? "" : "s"}`);
    } catch (e) { setCacheNote(e.message); }
  };

  return html`
    <div class="modal-scrim" onClick=${(e) => { if (e.target === e.currentTarget) onClose(); }}>
      <section class="modal" role="dialog" aria-modal="true" aria-labelledby="settings-title">
        <header class="modal-head">
          <h2 id="settings-title">Settings</h2>
          <button class="btn icon-only ghost" type="button" aria-label="Close settings" onClick=${onClose}><${Icon} name="x" /></button>
        </header>
        <div class="modal-body">
          <h3>Appearance</h3>
          <${Row} title="Theme">
            <${Segmented} label="Theme" value=${s.theme} onChange=${(v) => setSetting("theme", v)}
              options=${[["system", "System", "desktop"], ["light", "Light", "sun"], ["dark", "Dark", "moon"]]} />
          </${Row}>
          <${Row} title="Chat text size">
            <${Segmented} label="Chat text size" value=${s.chatSize} onChange=${(v) => setSetting("chatSize", v)}
              options=${[["small", "Small"], ["default", "Default"], ["large", "Large"]]} />
          </${Row}>

          <h3>AI</h3>
          <${Row} title="Model" hint="Only providers with a key in prism/.env are listed. Flash / mini models are fastest and cheapest.">
            <select class="select" aria-label="Model" value=${s.model || server.model} onChange=${(e) => setSetting("model", e.currentTarget.value)}>
              ${modelGroups().map((g) => html`<optgroup label=${g.name}>
                ${g.models.map((m) => html`<option value=${m}>${modelLabel(m)}</option>`)}
              </optgroup>`)}
            </select>
          </${Row}>
          <${Row} title="Thinking" hint="Low is faster and uses far fewer tokens. High gives richer results.">
            <${Segmented} label="Thinking" value=${s.thinking} onChange=${(v) => setSetting("thinking", v)}
              options=${[["low", "Low"], ["high", "High"]]} />
          </${Row}>
          <${Row} title="Extra care for new apps" hint="The first build of an app thinks harder (High). Later changes stay fast.">
            <${Switch} label="Extra care for new apps" checked=${s.boostFirstBuild} onChange=${(v) => setSetting("boostFirstBuild", v)} />
          </${Row}>
          <${Row} title="Interactive answers" hint="Answers come as cards with buttons you can click.">
            <${Switch} label="Interactive answers" checked=${s.interactive} onChange=${(v) => setSetting("interactive", v)} />
          </${Row}>
          <${Row} title="Fix preview errors automatically" hint="After a build, PRISM checks the preview and fixes errors once by itself.">
            <${Switch} label="Fix preview errors automatically" checked=${s.autoFix} onChange=${(v) => setSetting("autoFix", v)} />
          </${Row}>
          <${Row} title="Ask before running commands" hint="PRISM asks for your OK before it runs a terminal command.">
            <${Switch} label="Ask before running commands" checked=${s.askBeforeCommands} onChange=${(v) => setSetting("askBeforeCommands", v)} />
          </${Row}>

          <h3>Code editor</h3>
          <${Row} title="Font size">
            <${Segmented} label="Editor font size" value=${s.editorFontSize} onChange=${(v) => setSetting("editorFontSize", v)}
              options=${[[12, "12"], [13, "13"], [14, "14"], [16, "16"]]} />
          </${Row}>
          <${Row} title="Wrap long lines">
            <${Switch} label="Wrap long lines" checked=${s.editorWrap} onChange=${(v) => setSetting("editorWrap", v)} />
          </${Row}>
          <${Row} title="Show code live" hint="Open the Code tab and show each file as PRISM writes it.">
            <${Switch} label="Show code live" checked=${s.liveCode} onChange=${(v) => setSetting("liveCode", v)} />
          </${Row}>

          <h3>Usage</h3>
          <${UsageView} usage=${usage} />

          <h3>About</h3>
          <div class="about-logo">
            <img class="only-dark" src="assets/brand/prism-logo-light.png" alt="PRISM · Code At Speed of Light" />
            <img class="only-light" src="assets/brand/prism-logo-dark.png" alt="PRISM · Code At Speed of Light" />
          </div>
          <${Row} title="AI model"><span class="set-value">${settings.model || server.model || "—"}</span></${Row}>
          <${Row} title="Providers" hint="Add a key to prism/.env and restart PRISM to use another provider.">
            <span class="set-value">${(server.providers || []).filter((p) => p.ready).map((p) => p.name).join(", ") || "None"}</span>
          </${Row}>
          <${Row} title="Photos" hint=${server.photos === "pexels" ? "Pexels: fast, relevant photos." : "Free sources (Openverse, Wikimedia) can be slow. For better photos add a free PEXELS_API_KEY (pexels.com/api) to prism/.env."}>
            <span class=${server.photos === "pexels" ? "set-value ok" : "set-value"}>${server.photos === "pexels" ? "Pexels" : "Free sources"}</span>
          </${Row}>
          <${Row} title="API key" hint=${server.has_api_key ? "" : "Add a key (GLM_API_KEY, OPENAI_API_KEY, GEMINI_API_KEY, DEEPSEEK_API_KEY or OPENROUTER_API_KEY) to prism/.env and restart PRISM."}>
            <span class=${server.has_api_key ? "set-value ok" : "set-value bad"}>${server.has_api_key ? "Connected" : "Missing"}</span>
          </${Row}>
          <${Row} title="Saved answers" hint=${cacheNote || "Identical questions are answered instantly from a local cache."}>
            <button class="btn sm" type="button" onClick=${clearCache} disabled=${!server.response_cache}>Clear</button>
          </${Row}>
        </div>
      </section>
    </div>`;
}

let host = null;
export function openSettings() {
  if (!host) { host = document.createElement("div"); document.body.append(host); }
  const close = () => render(null, host);
  render(html`<${SettingsDialog} onClose=${close} />`, host);
}
