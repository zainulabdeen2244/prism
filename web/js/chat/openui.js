// Interactive answers: ```openui blocks in a reply are drawn with OpenUI (openui.com) and the
// open-intelligent-ui component library (photos, maps, charts...; MIT). The bundle is built by
// build/openui and loaded the first time a reply needs it. Each block gets its own React root
// inside the Preact chat; buttons and forms send their message back through the chat.
// Cards saved before (root = Card, CardHeader...) still draw with the older chat library.
import { html, useEffect, useRef, useState } from "../../vendor/preact-htm.module.js";
import { isDark, onSettings } from "../settings.js";

const BUNDLE = "vendor/openui/prism-openui.js";
const STYLES = "vendor/openui/prism-openui.css";
const LEGACY_BUNDLE = "vendor/openui/openui-bundle.min.js";
const LEGACY_STYLES = "vendor/openui/openui-styles.css";
const LEGACY = /\b(CardHeader|TextContent|FollowUpBlock|FollowUpItem|StepsItem|ListBlock|TagBlock|Callout|Buttons)\(/;
const FENCE_OPEN = /^```openui[ \t]*$/;
const FENCE_CLOSE = /^```[ \t]*$/;

const loading = {};

function loadBundle(js, css, global) {
  if (window[global]) return Promise.resolve(window[global]);
  if (!loading[global]) {
    loading[global] = new Promise((resolve, reject) => {
      const link = document.createElement("link");
      link.rel = "stylesheet";
      link.href = css;
      document.head.append(link);
      const script = document.createElement("script");
      script.src = js;
      script.onload = () => (window[global] ? resolve(window[global]) : reject(new Error("OpenUI did not start")));
      script.onerror = () => { delete loading[global]; reject(new Error("Could not load the interactive view")); };
      document.head.append(script);
    });
  }
  return loading[global];
}

/** {React, createRoot, Renderer, library, run} for this card's source. */
function loadOpenUI(source) {
  if (LEGACY.test(source)) {
    return loadBundle(LEGACY_BUNDLE, LEGACY_STYLES, "__OpenUI")
      .then((ou) => ({ React: ou.React, createRoot: ou.createRoot, Renderer: ou.Renderer, library: ou.openuiChatLibrary, run: () => null }));
  }
  return loadBundle(BUNDLE, STYLES, "__PrismOpenUI")
    .then((ou) => ({ React: ou.React, createRoot: ou.createRoot, Renderer: ou.Renderer, library: ou.library, run: ou.runLibraryAction }));
}

// OpenUI's dark palette follows PRISM's theme (Settings > Theme).
function applyTheme() {
  if (isDark()) document.documentElement.setAttribute("data-openui-theme", "dark");
  else document.documentElement.removeAttribute("data-openui-theme");
}
applyTheme();
onSettings(applyTheme);

/** Splits reply text into markdown and ```openui segments. A block still being
 *  written (no closing fence yet) is returned with open: true. */
export function splitOpenUI(text) {
  const out = [];
  let md = [];
  let ui = null;
  for (const line of text.split("\n")) {
    if (ui === null && FENCE_OPEN.test(line.trim())) {
      if (md.length) out.push({ type: "md", text: md.join("\n") });
      md = [];
      ui = [];
    } else if (ui !== null && FENCE_CLOSE.test(line.trim())) {
      out.push({ type: "ui", text: ui.join("\n"), open: false });
      ui = null;
    } else if (ui !== null) {
      ui.push(line);
    } else {
      md.push(line);
    }
  }
  if (ui !== null) out.push({ type: "ui", text: ui.join("\n"), open: true });
  if (md.join("").trim()) out.push({ type: "md", text: md.join("\n") });
  return out;
}

export const hasOpenUI = (text) => /^```openui[ \t]*$/m.test(text);

/** The reply without its UI blocks (for Copy). */
export function withoutOpenUI(text) {
  return splitOpenUI(text).filter((s) => s.type === "md").map((s) => s.text.trim()).join("\n\n");
}

function describeValue(v) {
  if (v === null || v === undefined || v === "") return "";
  if (Array.isArray(v)) return v.map(describeValue).filter(Boolean).join(", ");
  if (typeof v === "object") return Object.entries(v).map(([k, x]) => `${k}: ${describeValue(x)}`).join("; ");
  return String(v);
}

/** Turns a button or form action into the user's next chat message. */
export function actionMessage(action) {
  let text = action.humanFriendlyMessage || "";
  const fields = [];
  const walk = (obj, prefix = "") => {
    for (const [k, v] of Object.entries(obj || {})) {
      if (v && typeof v === "object" && !Array.isArray(v) && "value" in v) fields.push([prefix + k, v.value]);
      else if (v && typeof v === "object" && !Array.isArray(v)) walk(v, "");
      else fields.push([prefix + k, v]);
    }
  };
  walk(action.formState);
  const filled = fields.map(([k, v]) => [k, describeValue(v)]).filter(([, v]) => v);
  if (filled.length) text += `${text ? "\n\n" : ""}${filled.map(([k, v]) => `- ${k}: ${v}`).join("\n")}`;
  const context = describeValue(action.params?.context);
  if (context) text += `\n\n(${context})`;
  return text.trim();
}

const webUrl = (u) => (typeof u === "string" && /^https?:\/\//i.test(u) ? u : null);

/** Runs what a card can do by itself (copy, open a link); returns true when handled. */
function runLocal(ou, action) {
  const done = ou.run?.(action);
  if (done) return true;
  if (action.type === "open_url") {
    const url = webUrl(action.params?.url);
    if (url) window.open(url, "_blank", "noopener,noreferrer");
    return true;
  }
  return false;
}

/** The readable strings of a card (titles, text, buttons), for when it cannot be drawn. */
function cardText(source) {
  const out = [];
  for (const m of source.matchAll(/"((?:[^"\\]|\\.)*)"/g)) {
    let s;
    try { s = JSON.parse(`"${m[1]}"`); } catch { s = m[1]; }
    if (/\s/.test(s) && s.length > 3 && !/^@|^https?:/.test(s)) out.push(s.replace(/\*\*/g, ""));
  }
  return out;
}

export function OpenUIBlock({ source, streaming, onAction }) {
  const host = useRef(null);
  const root = useRef(null);      // React root
  const rootHost = useRef(null);  // the element that root renders into
  const handler = useRef(onAction);
  const [error, setError] = useState(null);
  const [failed, setFailed] = useState(false); // drawn, but nothing came out
  handler.current = onAction;

  const latest = useRef({ source, streaming });
  latest.current = { source, streaming };
  // Always draws into the CURRENT container (it can be replaced while the bundle loads).
  const ouRef = useRef(null);
  const draw = (ou) => {
    ouRef.current = ou;
    const el = host.current;
    if (!el) return;
    if (!root.current || rootHost.current !== el) {
      const old = root.current;
      if (old) setTimeout(() => old.unmount(), 0);
      root.current = ou.createRoot(el);
      rootHost.current = el;
    }
    root.current.render(ou.React.createElement(ou.Renderer, {
      response: latest.current.source, library: ou.library, isStreaming: latest.current.streaming,
      onAction: (a) => { if (!runLocal(ou, a)) handler.current?.(a); },
    }));
  };

  useEffect(() => {
    let gone = false;
    loadOpenUI(source).then((ou) => { if (!gone) draw(ou); }).catch((e) => setError(e.message));
    return () => {
      gone = true;
      const r = root.current;
      root.current = null;
      rootHost.current = null;
      if (r) setTimeout(() => r.unmount(), 0); // React must not unmount during Preact's render
    };
  }, []);
  // While streaming, redraw at most every 100 ms (each redraw re-parses the whole block).
  const timer = useRef(0);
  useEffect(() => {
    if (!ouRef.current) return;
    if (!streaming) { clearTimeout(timer.current); timer.current = 0; draw(ouRef.current); return; }
    if (!timer.current) timer.current = setTimeout(() => { timer.current = 0; draw(ouRef.current); }, 100);
  }, [source, streaming]);
  // Self-heal: if the card is ever empty once OpenUI is ready, draw it again; if it is
  // still empty after that, show its text instead of an empty box.
  useEffect(() => {
    if (streaming || failed) return;
    const empty = () => ouRef.current && host.current && !host.current.textContent.trim() && !host.current.querySelector("img,svg,canvas");
    const t1 = setTimeout(() => { if (empty()) draw(ouRef.current); }, 300);
    const t2 = setTimeout(() => { if (empty()) setFailed(true); }, 1500);
    return () => { clearTimeout(t1); clearTimeout(t2); };
  });

  return html`
    <div class="openui-wrap">
      <div class="openui-block" ref=${host} hidden=${failed}></div>
      ${failed && html`<div class="openui-fallback">${cardText(source).map((t) => html`<p>${t}</p>`)}</div>`}
      ${error && html`<div class="notice err">${error}</div>`}
    </div>`;
}
