// Injected into the PREVIEW only (never into the project's files). Talks to PRISM through
// postMessage:
//   -> {prism: "errors", errors: [...]}   what went wrong while the app loads and runs
//   -> {prism: "picked", element: {...}}  the element the user clicked in "Select" mode
//   <- {prism: "pick", on: true|false}    turn "Select" mode on or off
(() => {
  const parentWin = window.parent;
  if (!parentWin || parentWin === window) return;
  const post = (msg) => parentWin.postMessage(msg, "*");

  // ---------- self-check: errors ----------
  // The first report waits until the page has loaded and settled, so it holds every load error
  // (PRISM's auto-fix reads only that first report). Errors after it are reported as they come.
  const errors = [];
  let timer = 0;
  let settled = false;
  const flush = () => { timer = 0; post({ prism: "errors", errors: errors.slice(0, 20) }); };
  const add = (e) => {
    if (errors.some((x) => x.message === e.message)) return;
    errors.push(e);
    if (settled && !timer) timer = setTimeout(flush, 400);
  };
  window.addEventListener("error", (ev) => {
    const t = ev.target;
    if (t && t !== window && (t.src || t.href)) {
      add({ kind: "resource", message: `Could not load ${t.tagName.toLowerCase()}: ${t.src || t.href}` });
    } else {
      // "Script error." with no file = a script from another site hid its details; nothing to fix here.
      if (!ev.filename && /^Script error\.?$/.test(String(ev.message))) return;
      const where = ev.filename ? `${ev.filename.split("/").pop().split("?")[0]}:${ev.lineno}` : "";
      add({ kind: "script", message: String(ev.message || "Script error"), where });
    }
  }, true);
  window.addEventListener("unhandledrejection", (ev) => {
    add({ kind: "promise", message: String((ev.reason && ev.reason.message) || ev.reason) });
  });
  const consoleError = console.error;
  console.error = (...args) => {
    add({ kind: "console", message: args.map((a) => (a && a.message) || String(a)).join(" ").slice(0, 300) });
    consoleError.apply(console, args);
  };
  // Report once after loading even when there were no errors ("checked: all good").
  window.addEventListener("load", () => setTimeout(() => { settled = true; flush(); }, 1200));

  // ---------- click-to-edit ----------
  let picking = false;
  let box = null;
  const outline = () => {
    if (!box) {
      box = document.createElement("div");
      box.style.cssText = "position:fixed;z-index:2147483647;pointer-events:none;border:2px solid #f5f5f5;" +
        "box-shadow:0 0 0 1px #111, 0 0 0 9999px rgba(0,0,0,.08);border-radius:4px;transition:all .06s";
      document.documentElement.appendChild(box);
    }
    return box;
  };
  const hide = () => { if (box) { box.remove(); box = null; } };
  // CSS.escape: ids and classes like "md:flex" or "item-1.5" are not valid selectors as written.
  const esc = (x) => (window.CSS && CSS.escape ? CSS.escape(x) : x);
  const selectorOf = (el) => {
    if (el.id) return `#${esc(el.id)}`;
    const parts = [];
    for (let n = el; n && n.nodeType === 1 && parts.length < 4 && n !== document.body; n = n.parentElement) {
      let part = n.tagName.toLowerCase();
      const cls = [...n.classList].slice(0, 2);
      if (cls.length) part += "." + cls.map(esc).join(".");
      const same = n.parentElement ? [...n.parentElement.children].filter((c) => c.tagName === n.tagName) : [];
      if (same.length > 1) part += `:nth-of-type(${same.indexOf(n) + 1})`;
      parts.unshift(part);
      if (n.id) { parts[0] = `#${esc(n.id)}`; break; }
    }
    return parts.join(" > ");
  };
  window.addEventListener("message", (ev) => {
    if (!ev.data || ev.data.prism !== "pick") return;
    picking = Boolean(ev.data.on);
    document.documentElement.style.cursor = picking ? "crosshair" : "";
    if (!picking) hide();
  });
  document.addEventListener("mousemove", (ev) => {
    if (!picking) return;
    const r = ev.target.getBoundingClientRect();
    Object.assign(outline().style, { left: `${r.left - 2}px`, top: `${r.top - 2}px`, width: `${r.width + 4}px`, height: `${r.height + 4}px` });
  }, true);
  document.addEventListener("click", (ev) => {
    if (!picking) return;
    ev.preventDefault();
    ev.stopPropagation();
    const el = ev.target;
    picking = false;
    document.documentElement.style.cursor = "";
    hide();
    post({
      prism: "picked",
      element: {
        selector: selectorOf(el),
        tag: el.tagName.toLowerCase(),
        text: (el.innerText || el.value || el.alt || "").trim().replace(/\s+/g, " ").slice(0, 80),
        html: el.outerHTML.replace(/\s+/g, " ").slice(0, 400),
      },
    });
  }, true);
  document.addEventListener("keydown", (ev) => {
    if (picking && ev.key === "Escape") { picking = false; document.documentElement.style.cursor = ""; hide(); post({ prism: "picked", element: null }); }
  }, true);
})();
