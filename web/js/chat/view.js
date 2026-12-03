// The chat panel (Preact + htm, no build step).
//   ChatPanel ─ turns ─ Turn ─ bubble · BuildCard (one row per step) · reply · footer
//             └ Composer
import { html, render, Component, useState, useEffect, useLayoutEffect, useMemo, useRef } from "../../vendor/preact-htm.module.js";
import { ICON_PATHS } from "../icon-paths.js";
import { basename, fileIcon, fmtCount, fmtDuration, isFileWrite, isLookTool, plural, toolView } from "./format.js";
import { OpenUIBlock, actionMessage, hasOpenUI, splitOpenUI, withoutOpenUI } from "./openui.js";

// Templates on the empty screen: one click sends a detailed starting prompt.
const TEMPLATES = [
  { icon: "rocket-launch", title: "Landing page", text: "Hero, features, pricing and a sign-up form",
    prompt: "Build a modern landing page for a product: a hero with headline and call-to-action, three feature cards, testimonials, a pricing section with three plans, and a footer. Use real photos and make it responsive." },
  { icon: "chart-bar", title: "Dashboard", text: "Stats, charts and a recent-activity table",
    prompt: "Build an analytics dashboard: a sidebar, four stat cards, a line chart and a bar chart (Chart.js) with realistic sample data, and a recent-activity table with search. Responsive, with a dark mode switch." },
  { icon: "user-circle", title: "Portfolio", text: "About me, projects and a contact form",
    prompt: "Build a personal portfolio site: an intro with photo, a skills section, four project cards with real images and links, and a contact form with validation. Clean, modern and responsive." },
  { icon: "storefront", title: "Online shop", text: "Products, filters and a shopping cart",
    prompt: "Build a small online shop: a product grid with real photos, category filters and search, and a cart drawer with quantities and totals saved in localStorage. Responsive." },
];
const SLOW_AFTER_MS = 20_000;
const STALLED_AFTER_MS = 60_000;
const SHOW_THOUGHT_AFTER_MS = 3_000;

// ---------- small pieces ----------

const Icon = ({ name, size = 16 }) => html`
  <svg class="icon" width=${size} height=${size} viewBox="0 0 256 256" fill="currentColor" aria-hidden="true">
    <path d=${ICON_PATHS[name] || ICON_PATHS.file} />
  </svg>`;

function renderMarkdown(text) {
  if (window.marked && window.DOMPurify) return window.DOMPurify.sanitize(window.marked.parse(text, { gfm: true, breaks: true }));
  const div = document.createElement("div");
  div.textContent = text;
  return div.innerHTML.replace(/\n/g, "<br>");
}

/** Reveals streaming text at a steady pace that catches up when a burst arrives. */
function nextReveal(shown, target, dt) {
  if (shown >= target) return target;
  const eased = (target - shown) * (1 - Math.exp(-Math.min(dt, 100) / 80));
  return Math.min(target, shown + Math.ceil(Math.max(eased, (90 * dt) / 1000, 1)));
}

function useSmoothText(text, streaming) {
  const state = useRef({ shown: streaming ? 0 : text.length, target: text.length });
  const [, setTick] = useState(0);
  state.current.target = text.length;
  useEffect(() => {
    if (!streaming) return;
    let raf, last = performance.now();
    const tick = (t) => {
      const s = state.current;
      const next = nextReveal(s.shown, s.target, t - last);
      last = t;
      if (next !== s.shown) { s.shown = next; setTick((n) => n + 1); }
      raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [streaming]);
  return streaming ? text.slice(0, state.current.shown) : text;
}

/** Splits markdown into top-level blocks at blank lines outside code fences, so a streaming
 *  reply re-renders only its last block instead of re-parsing the whole message each frame. */
function splitBlocks(text) {
  const blocks = [];
  let cur = [];
  let fence = null;
  for (const line of text.split("\n")) {
    const open = line.match(/^\s{0,3}(`{3,}|~{3,})/);
    if (open) fence = fence === null ? open[1][0] : open[1][0] === fence ? null : fence;
    if (fence === null && !line.trim()) {
      if (cur.length) blocks.push(cur.join("\n"));
      cur = [];
    } else {
      cur.push(line);
    }
  }
  if (cur.length) blocks.push(cur.join("\n"));
  return blocks;
}

/** One markdown block; parsed again only when its own text changes. */
class MdBlock extends Component {
  shouldComponentUpdate(next) { return next.text !== this.props.text || next.caret !== this.props.caret; }
  render({ text, caret }) {
    let h = renderMarkdown(text);
    if (caret) h = h.replace(/(<\/(?:p|li|h\d|pre|code|ul|ol|blockquote)>\s*)*$/, (m) => `<span class="caret"></span>${m}`);
    return html`<div class="md-block" dangerouslySetInnerHTML=${{ __html: h }} />`;
  }
}

function Markdown({ text, streaming = false, className = "md" }) {
  const shown = useSmoothText(text, streaming);
  const blocks = useMemo(() => splitBlocks(shown), [shown]);
  return html`<div class=${className}>${blocks.map((b, i) => html`<${MdBlock} key=${i} text=${b} caret=${streaming && i === blocks.length - 1} />`)}</div>`;
}

/** Reply text: markdown, plus interactive ```openui blocks drawn with OpenUI. */
function RichText({ text, streaming = false, className = "md", store }) {
  if (!hasOpenUI(text)) return html`<${Markdown} text=${text} streaming=${streaming} className=${className} />`;
  const parts = splitOpenUI(text);
  const onAction = (a) => {
    if (a.type === "open_url" && a.params?.url) return window.open(a.params.url, "_blank", "noopener");
    const message = actionMessage(a);
    if (message) store.send(message);
  };
  return html`${parts.map((p, i) => p.type === "md"
    ? html`<${Markdown} key=${"m" + i} text=${p.text} streaming=${streaming && i === parts.length - 1} className=${className} />`
    : html`<${OpenUIBlock} key=${"u" + i} source=${p.text} streaming=${streaming && p.open} onAction=${onAction} />`)}`;
}

// ---------- what PRISM is doing right now ----------

const lastOf = (arr) => arr[arr.length - 1];

function pendingApproval(turn) {
  return turn.steps.find((s) => s.type === "tool" && s.approval && !s.approval.decision);
}

/** One honest phrase for the current moment, from the real events only. */
function liveWord(turn) {
  if (pendingApproval(turn)) return "Needs your OK";
  if (turn.waiting) return "Thinking";
  const s = lastOf(turn.steps);
  if (!s) return "Thinking";
  if (s.type === "think" && !s.endedAt) return "Thinking";
  if (s.type === "text") return "Writing the reply";
  if (s.type === "tool" && (s.status === "writing" || s.status === "running")) {
    const v = toolView(s);
    if (s.name === "bash") return s.status === "running" ? "Running a command" : "Preparing a command";
    return [v.verb, v.subject].filter(Boolean).join(" ");
  }
  return "Working";
}

function liveness(turn, now) {
  if (pendingApproval(turn)) return "slow";
  const quiet = now - (turn.waiting ? turn.waitingSince : turn.lastEventAt);
  const toolRunning = turn.steps.some((s) => s.type === "tool" && s.status === "running");
  if (toolRunning) return "live";
  if (quiet >= STALLED_AFTER_MS) return "stalled";
  if (turn.waiting && quiet >= SLOW_AFTER_MS) return "slow";
  return "live";
}

function liveMeta(turn, now) {
  const parts = [fmtDuration(now - turn.startedAt)];
  const tokens = turn.tokens.out + turn.tokens.streamChars / 4;
  if (tokens >= 1) parts.push(`${fmtCount(tokens)} tokens`);
  return parts.join(" · ");
}

function SlowNotice({ turn, store, now }) {
  if (turn.status !== "running" || pendingApproval(turn)) return null;
  if (turn.steps.some((s) => s.type === "tool" && s.status === "running")) return null;
  const quiet = now - (turn.waiting ? turn.waitingSince : turn.lastEventAt);
  if (quiet < SLOW_AFTER_MS || (!turn.waiting && quiet < STALLED_AFTER_MS)) return null;
  const stalled = quiet >= STALLED_AFTER_MS;
  const text = !stalled
    ? "This is taking longer than usual. PRISM is still working on it."
    : turn.waiting
      ? `No answer for ${fmtDuration(quiet)}. The AI service may be busy right now.`
      : `The reply stopped ${fmtDuration(quiet)} ago.`;
  return html`
    <div class="notice warn" role="status">
      <${Icon} name="clock" />
      <span class="grow">${text}</span>
      ${stalled && html`<button class="btn sm" type="button" onClick=${() => store.sendAgain()}>Send again</button>`}
    </div>`;
}

function StatusLine({ turn, now }) {
  const think = lastOf(turn.steps);
  const ticker = think && think.type === "think" && !think.endedAt ? lastSentence(think.text) : "";
  return html`
    <div class="status-line" role="status" aria-live="polite">
      <span class="pulse" data-state=${liveness(turn, now)}></span>
      <span class="word">${liveWord(turn)}</span>
      <span class="meta">${liveMeta(turn, now)}</span>
    </div>
    ${ticker && html`<div class="ticker">${ticker}</div>`}`;
}

function lastSentence(text) {
  const clean = text.replace(/\s+/g, " ").trim();
  const parts = clean.split(/(?<=[.!?])\s/);
  const s = parts.length > 1 && parts[parts.length - 1].length < 24 ? parts[parts.length - 2] : parts[parts.length - 1];
  return s.length > 140 ? `${s.slice(0, 139)}…` : s;
}

// ---------- the build card ----------

function ToolRow({ step, child, onOpenFile, now }) {
  const [open, setOpen] = useState(false);
  const v = toolView(step);
  const active = step.status === "writing" || step.status === "running";
  const canOpenFile = isFileWrite(step) && step.status === "done" && step.fields.path;
  const expandable = Boolean(step.output || step.fields.command) || canOpenFile;
  let meta = "";
  let metaClass = "r-meta";
  if (step.status === "error") meta = "failed";
  else if (step.status === "stopped") meta = "stopped";
  else if (step.approval?.decision === "denied") meta = "not allowed";
  else if (isFileWrite(step) && step.lines > 0) { meta = `+${step.lines}`; metaClass += " add"; }
  else if (step.status === "running" && step.startedAt && now - step.startedAt > 2000) meta = fmtDuration(now - step.startedAt);

  const body = html`
    <span class="r-icon">${active ? html`<span class="spinner"></span>` : html`<${Icon} name=${step.status === "error" ? "warning-circle" : v.icon} />`}</span>
    <span class="r-label">
      <span class="verb">${v.verb}</span>
      ${v.subject && html`<span class=${v.mono ? "subject" : "subject plain"} title=${step.fields.command || step.fields.path || v.subject}>${v.subject}</span>`}
    </span>
    <span class=${metaClass}>${meta}</span>
    <span class="r-caret">${expandable && html`<${Icon} name="caret-right" size=${14} />`}</span>`;

  return html`
    ${expandable
      ? html`<button class=${child ? "row child" : "row"} type="button" data-status=${step.status} aria-expanded=${open} onClick=${() => setOpen(!open)}>${body}</button>`
      : html`<div class=${child ? "row child" : "row"} data-status=${step.status}>${body}</div>`}
    ${open && html`
      <div class="detail">
        ${step.fields.command && html`<pre class="cmd">$ ${step.fields.command}</pre>`}
        ${step.output && html`<pre>${step.output}</pre>`}
        ${canOpenFile && html`<div class="actions"><button class="btn sm" type="button" onClick=${() => onOpenFile(step.fields.path)}><${Icon} name="code" size=${14} />Open in Code</button></div>`}
      </div>`}`;
}

function LookGroup({ steps, onOpenFile, now }) {
  const [open, setOpen] = useState(false);
  const active = steps.some((s) => s.status === "writing" || s.status === "running");
  const files = steps.filter((s) => s.name === "read_file").map((s) => basename(s.fields.path)).filter(Boolean);
  const subject = files.length ? files.slice(0, 2).join(", ") + (files.length > 2 ? ` +${files.length - 2}` : "") : "";
  return html`
    <button class="row" type="button" data-status=${active ? "running" : "done"} aria-expanded=${open} onClick=${() => setOpen(!open)}>
      <span class="r-icon">${active ? html`<span class="spinner"></span>` : html`<${Icon} name="eye" />`}</span>
      <span class="r-label"><span class="verb">${active ? "Looking at your project" : "Looked at your project"}</span>${subject && html`<span class="subject">${subject}</span>`}</span>
      <span class="r-meta">${plural(steps.length, "step")}</span>
      <span class="r-caret"><${Icon} name="caret-right" size=${14} /></span>
    </button>
    ${open && steps.map((s) => html`<${ToolRow} key=${s.id} step=${s} child onOpenFile=${onOpenFile} now=${now} />`)}`;
}

function ThinkRow({ step, now }) {
  const [open, setOpen] = useState(false);
  const live = !step.endedAt;
  const took = (step.endedAt || now) - step.startedAt;
  if (!live && took < 1000) return null;
  return html`
    <button class="row" type="button" data-status=${live ? "running" : "done"} aria-expanded=${open} onClick=${() => setOpen(!open)}>
      <span class="r-icon">${live ? html`<span class="spinner"></span>` : html`<${Icon} name="lightbulb" />`}</span>
      <span class="r-label">
        <span class="verb">${live ? "Thinking" : `Thought for ${fmtDuration(took)}`}</span>
        ${live && html`<span class="subject plain think">${lastSentence(step.text)}</span>`}
      </span>
      <span class="r-meta"></span>
      <span class="r-caret"><${Icon} name="caret-right" size=${14} /></span>
    </button>
    ${open && html`<div class="detail"><div class="thought">${step.text.trim()}</div></div>`}`;
}

function Approval({ step, store }) {
  const a = step.approval;
  if (!a || a.decision) return null;
  return html`
    <div class="approval" role="group" aria-label="Approval needed">
      <span>PRISM wants to run this command in your project folder:</span>
      <code>${a.summary}</code>
      <div class="actions">
        <button class="btn sm primary" type="button" onClick=${() => store.approve(step, true)}>Allow</button>
        <button class="btn sm" type="button" onClick=${() => store.approve(step, false)}>Don't allow</button>
      </div>
    </div>`;
}

/** A message the user sent while PRISM worked, where they sent it. */
function MidReply({ step, store }) {
  const read = step.status === "delivered";
  return html`
    <div class="mid-reply">
      <${UserMessage} text=${step.text} attachments=${step.attachments} />
      <div class="mid-status" role="status">
        ${read
          ? html`<${Icon} name="check" size=${12} /><span>Read by PRISM</span>`
          : html`<span class="dot"></span><span>${step.urgent ? "PRISM is stopping to read this" : "PRISM reads this at its next step"}</span>
                 <button class="link" type="button" onClick=${() => store.cancelInterrupt(step)}>Cancel</button>`}
      </div>
    </div>`;
}

/** Index of the step shown as the reply under the card: the last text with no tool or
 *  message from the user after it. */
function replyIndex(steps) {
  for (let i = steps.length - 1; i >= 0; i--) {
    if (steps[i].type === "tool" || steps[i].type === "interrupt") return -1;
    if (steps[i].type === "text") return steps[i].text.trim() ? i : -1;
  }
  return -1;
}

function CardRows({ turn, store, onOpenFile, now, skip }) {
  const out = [];
  let look = [];
  const flush = () => {
    if (look.length === 1) out.push(html`<${ToolRow} key=${look[0].id} step=${look[0]} onOpenFile=${onOpenFile} now=${now} />`);
    else if (look.length > 1) out.push(html`<${LookGroup} key=${look[0].id} steps=${look} onOpenFile=${onOpenFile} now=${now} />`);
    look = [];
  };
  turn.steps.forEach((s, i) => {
    if (i === skip) return;
    if (isLookTool(s)) { look.push(s); return; }
    flush();
    if (s.type === "think") out.push(html`<${ThinkRow} key=${"k" + i} step=${s} now=${now} />`);
    else if (s.type === "interrupt") out.push(html`<${MidReply} key=${s.id} step=${s} store=${store} />`);
    else if (s.type === "text" && s.text.trim()) out.push(html`<${RichText} key=${"n" + i} text=${s.text} className="note md" store=${store} />`);
    else if (s.type === "tool") {
      out.push(html`<${ToolRow} key=${s.id} step=${s} onOpenFile=${onOpenFile} now=${now} />`);
      out.push(html`<${Approval} key=${s.id + "a"} step=${s} store=${store} />`);
    }
  });
  flush();
  return out;
}

function BuildCard({ turn, store, onOpenFile, now, skip }) {
  const running = turn.status === "running";
  const [open, setOpen] = useState(running);
  useEffect(() => { setOpen(running); }, [running]);

  const tools = turn.steps.filter((s) => s.type === "tool");
  const files = new Set(tools.filter((s) => isFileWrite(s) && s.status === "done").map((s) => s.fields.path)).size;
  const took = fmtDuration((turn.endedAt || now) - turn.startedAt);
  const summary = [files && `${plural(files, "file")} changed`, plural(tools.length, "step")].filter(Boolean).join(" · ");

  let head;
  if (running) {
    head = html`
      <div class="card-head" role="status" aria-live="polite">
        <span class="pulse" data-state=${liveness(turn, now)}></span>
        <span class="word">${liveWord(turn)}</span>
        <span class="meta">${liveMeta(turn, now)}</span>
      </div>`;
  } else {
    const [icon, cls, word] = turn.status === "done" && !turn.error ? ["check", "done-icon", `Worked for ${took}`]
      : turn.status === "stopped" ? ["stop", "stop-icon", `Stopped after ${took}`]
      : ["warning-circle", "err-icon", `Stopped by a problem after ${took}`];
    head = html`
      <button class="card-head" type="button" aria-expanded=${open} onClick=${() => setOpen(!open)}>
        <span class=${cls}><${Icon} name=${icon} /></span>
        <span class="word">${word}</span>
        <span class="meta">${summary}</span>
        <span class="caret-icon"><${Icon} name="caret-right" size=${14} /></span>
      </button>`;
  }
  return html`
    <section class="card" aria-label="What PRISM did">
      ${head}
      ${running && html`<div class="progress"></div>`}
      ${open && html`
        <div class="card-body">
          <${CardRows} turn=${turn} store=${store} onOpenFile=${onOpenFile} now=${now} skip=${skip} />
          <${SlowNotice} turn=${turn} store=${store} now=${now} />
        </div>`}
    </section>`;
}

// ---------- one turn ----------

function ThoughtLine({ turn }) {
  const [open, setOpen] = useState(false);
  const thoughts = turn.steps.filter((s) => s.type === "think" && s.endedAt);
  const took = thoughts.reduce((n, s) => n + (s.endedAt - s.startedAt), 0);
  if (took < SHOW_THOUGHT_AFTER_MS) return null;
  return html`
    <button class="thought-line" type="button" aria-expanded=${open} onClick=${() => setOpen(!open)}>
      <${Icon} name="lightbulb" size=${14} />Thought for ${fmtDuration(took)}<span class="r-caret"><${Icon} name="caret-right" size=${12} /></span>
    </button>
    ${open && html`<div class="detail" style="padding-left:0"><div class="thought">${thoughts.map((s) => s.text.trim()).join("\n\n")}</div></div>`}`;
}

function CopyButton({ text }) {
  const [done, setDone] = useState(false);
  const copy = () => navigator.clipboard?.writeText(text).then(() => { setDone(true); setTimeout(() => setDone(false), 1500); }, () => {});
  return html`<button class="btn sm ghost" type="button" onClick=${copy} title="Copy reply"><${Icon} name=${done ? "check" : "copy"} size=${14} />${done ? "Copied" : "Copy"}</button>`;
}

function usageNote(turn) {
  if (!turn.calls) return "";
  if (turn.cacheHits === turn.calls) return "Answered instantly from PRISM's cache";
  const parts = [`${fmtCount(turn.tokens.prompt + turn.tokens.out)} tokens`];
  if (turn.tokens.prompt && turn.tokens.cached) parts.push(`${Math.round((turn.tokens.cached / turn.tokens.prompt) * 100)}% reused from cache`);
  return parts.join(" · ");
}

/** The user's message: text plus the files attached to it. */
function ElementChip({ el, onRemove }) {
  return html`
    <span class="file-chip el-chip" title=${el.selector}>
      <${Icon} name="cursor-click" size=${14} />
      <span class="fname">${el.tag}${el.text ? ` “${el.text.slice(0, 40)}”` : ""}</span>
      ${onRemove && html`<button type="button" aria-label="Unselect" onClick=${onRemove}><${Icon} name="x" size=${12} /></button>`}
    </span>`;
}

function UserMessage({ text, attachments = [], queued = false, element = null }) {
  return html`
    <div class=${queued ? "bubble queued" : "bubble"}>
      ${text}
      ${element && html`<div class="bubble-files"><${ElementChip} el=${element} /></div>`}
      ${attachments.length > 0 && html`
        <div class="bubble-files">
          ${attachments.map((path) => html`<span class="file-chip" title=${path}><${Icon} name=${fileIcon(path)} size=${14} />${basename(path)}</span>`)}
        </div>`}
    </div>`;
}

function Turn({ turn, store, onOpenFile }) {
  const now = Date.now();
  const running = turn.status === "running";
  const hasTools = turn.steps.some((s) => s.type === "tool");
  const ri = replyIndex(turn.steps);
  const reply = ri >= 0 ? turn.steps[ri] : null;
  const replyStreaming = running && reply && ri === turn.steps.length - 1;

  return html`
    <article class="turn">
      ${(turn.prompt || turn.attachments?.length > 0) && html`<${UserMessage} text=${turn.prompt} attachments=${turn.attachments} element=${turn.element} />`}
      ${hasTools
        ? html`<${BuildCard} turn=${turn} store=${store} onOpenFile=${onOpenFile} now=${now} skip=${ri} />`
        : running
          ? !replyStreaming && html`<${StatusLine} turn=${turn} now=${now} /><${SlowNotice} turn=${turn} store=${store} now=${now} />`
          : html`<${ThoughtLine} turn=${turn} />`}
      ${!hasTools && turn.steps.filter((x) => x.type === "interrupt").map((x) => html`<${MidReply} key=${x.id} step=${x} store=${store} />`)}
      ${reply && html`<${RichText} text=${reply.text} streaming=${replyStreaming} store=${store} />`}
      ${turn.error && html`
        <div class="notice err" role="alert">
          <${Icon} name="warning-circle" />
          <span class="grow">${turn.error}</span>
          ${turn.prompt && !running && html`<button class="btn sm" type="button" onClick=${() => store.retry(turn)}>Try again</button>`}
        </div>`}
      ${turn.check && html`<${CheckResult} turn=${turn} store=${store} />`}
      ${turn.interrupted && !running && html`
        <div class="notice" role="status">
          <${Icon} name="clock" />
          <span class="grow">This reply was cut off before it finished (PRISM was closed or restarted).</span>
          <button class="btn sm" type="button" onClick=${() => store.send("Continue where you stopped.")}>Continue</button>
        </div>`}
      ${!hasTools && turn.status === "stopped" && html`<div class="status-line"><${Icon} name="stop" size=${14} /><span>Stopped</span></div>`}
      ${!running && (reply || turn.version) && html`
        <div class="reply-actions">
          ${turn.version && html`
            <span class="vtag" title=${turn.version.title}>v${turn.version.number}</span>
            ${turn.version.number === store.latestVersion
              ? html`<span class="vcurrent">Current</span>`
              : html`<button class="btn sm ghost" type="button" title="Put the files back as they were after this reply" onClick=${() => store.restore(turn.version.number)}><${Icon} name="arrow-clockwise" size=${14} />Restore</button>`}`}
          ${reply && html`<${CopyButton} text=${withoutOpenUI(reply.text)} />`}
          ${!turn.fromHistory && html`<span class="usage">${usageNote(turn)}</span>`}
        </div>`}
    </article>`;
}

/** Self-check: what the preview reported after this build. */
function CheckResult({ turn, store }) {
  const { errors, fixing } = turn.check;
  if (!errors.length) {
    return html`<div class="check ok"><${Icon} name="check-circle" size=${14} />Preview checked: no errors</div>`;
  }
  return html`
    <div class="notice warn check-bad" role="status">
      <${Icon} name="warning-circle" />
      <div class="grow">
        <div>Preview: ${errors.length} problem${errors.length === 1 ? "" : "s"}</div>
        <ul>${errors.slice(0, 3).map((e) => html`<li>${e.message}</li>`)}</ul>
      </div>
      ${fixing ? html`<span class="usage">PRISM is fixing ${errors.length === 1 ? "it" : "them"}…</span>`
        : html`<button class="btn sm" type="button" onClick=${() => store.fixPreview(turn)}>Fix it</button>`}
    </div>`;
}

/** Re-renders a turn only when it changed (streaming touches just the newest one). */
class TurnView extends Component {
  shouldComponentUpdate(next) { return next.v !== this.props.v; }
  render(props) { return html`<${Turn} ...${props} />`; }
}

// ---------- composer: one row ( 📎 · text · ↑ ), files as chips above it ----------

const MAX_FILES = 10;

function Composer({ store }) {
  const [text, setText] = useState("");
  const [files, setFiles] = useState([]);
  const [sending, setSending] = useState(false);
  const [dragging, setDragging] = useState(false);
  const ref = useRef(null);
  const picker = useRef(null);
  const running = store.running;

  useLayoutEffect(() => {
    const ta = ref.current;
    ta.style.height = "auto";
    ta.style.height = `${Math.min(ta.scrollHeight, 144)}px`;
  }, [text]);
  useEffect(() => {
    const fill = (e) => { setText(e.detail); ref.current?.focus(); };
    window.addEventListener("prism:compose", fill);
    return () => window.removeEventListener("prism:compose", fill);
  }, []);
  // Ready to type in a newly opened chat, unless the user is typing somewhere else (e.g. renaming).
  useEffect(() => {
    const busy = document.activeElement && document.activeElement !== document.body && document.activeElement.matches("input, textarea, select");
    if (!busy) ref.current?.focus();
  }, [store.chatId]);

  const addFiles = (list) => {
    const incoming = [...list].filter((f) => f.size > 0);
    if (!incoming.length) return;
    setFiles((cur) => {
      const merged = [...cur, ...incoming].slice(0, MAX_FILES);
      if (cur.length + incoming.length > MAX_FILES) store.toast(`Up to ${MAX_FILES} files per message`);
      return merged;
    });
  };
  const canSend = (text.trim() || files.length) && !sending;
  useEffect(() => { if (store.pendingElement) ref.current?.focus(); }, [store.pendingElement]);
  const submit = async (urgent = false) => {
    if (!canSend) return;
    setSending(true);
    const ok = await store.send(text, { urgent, files });
    setSending(false);
    if (ok) { setText(""); setFiles([]); }
  };
  const onKey = (e) => {
    if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); submit(running && (e.ctrlKey || e.metaKey)); }
    if (e.key === "Escape" && running) { e.preventDefault(); store.stop(); }
  };
  const onPaste = (e) => { if (e.clipboardData?.files?.length) { e.preventDefault(); addFiles(e.clipboardData.files); } };
  const onDrop = (e) => { e.preventDefault(); setDragging(false); addFiles(e.dataTransfer.files); };
  const showStop = running && !canSend;

  return html`
    <div class="composer">
      <div class=${dragging ? "box dragging" : "box"}
        onDragOver=${(e) => { if (e.dataTransfer?.types?.includes("Files")) { e.preventDefault(); setDragging(true); } }}
        onDragLeave=${() => setDragging(false)} onDrop=${onDrop}>
        ${(files.length > 0 || store.pendingElement) && html`
          <div class="draft-files">
            ${store.pendingElement && html`<${ElementChip} el=${store.pendingElement} onRemove=${() => store.setPendingElement(null)} />`}
            ${files.map((f, i) => html`
              <span class="file-chip" title=${f.name}>
                <${Icon} name=${f.type.startsWith("image/") ? "image" : fileIcon(f.name)} size=${14} />
                <span class="fname">${f.name}</span>
                <button type="button" aria-label=${`Remove ${f.name}`} onClick=${() => setFiles(files.filter((_, j) => j !== i))}><${Icon} name="x" size=${12} /></button>
              </span>`)}
          </div>`}
        <div class="row-input">
          <button class="icon-btn" type="button" title="Attach files" aria-label="Attach files" onClick=${() => picker.current.click()}><${Icon} name="paperclip" /></button>
          <input ref=${picker} type="file" multiple hidden onChange=${(e) => { addFiles(e.currentTarget.files); e.currentTarget.value = ""; }} />
          <textarea ref=${ref} rows="1" value=${text} placeholder=${store.pendingElement ? "What should change about it?" : running ? "Add to what PRISM is doing…" : "Message PRISM…"}
            aria-label="Message PRISM" onInput=${(e) => setText(e.currentTarget.value)} onKeyDown=${onKey} onPaste=${onPaste}></textarea>
          ${showStop
            ? html`<button class="send stop" type="button" title="Stop (Esc)" aria-label="Stop PRISM" onClick=${() => store.stop()}><${Icon} name="stop" size=${14} /></button>`
            : html`<button class="send" type="button" title=${running ? "Send now (Ctrl+Enter: read right away)" : "Send (Enter)"} aria-label="Send" disabled=${!canSend} onClick=${() => submit(false)}>
                ${sending ? html`<span class="spinner light"></span>` : html`<${Icon} name="arrow-up" size=${14} />`}
              </button>`}
        </div>
      </div>
    </div>`;
}

// ---------- panel ----------

function EmptyState({ onPick }) {
  return html`
    <div class="empty">
      <img class="empty-logo only-dark" src="assets/brand/prism-logo-light.png" alt="PRISM · Code At Speed of Light" />
      <img class="empty-logo only-light" src="assets/brand/prism-logo-dark.png" alt="PRISM · Code At Speed of Light" />
      <h2>What should we build?</h2>
      <div class="suggestions templates">
        ${TEMPLATES.map((t) => html`
          <button type="button" onClick=${() => onPick(t.prompt)} title=${t.prompt}>
            <span class="t-icon"><${Icon} name=${t.icon} /></span>
            <span class="t-text"><span class="t-title">${t.title}</span><span class="t-desc">${t.text}</span></span>
          </button>`)}
      </div>
      <p class="empty-hint">Or describe any app in your own words below.</p>
    </div>`;
}

function ChatPanel({ store, onOpenFile }) {
  const [, setVersion] = useState(0);
  const scroller = useRef(null);
  const stick = useRef(true);
  const [away, setAway] = useState(false);

  useEffect(() => {
    const off = store.subscribe(() => setVersion((n) => n + 1));
    setVersion((n) => n + 1); // catch up on anything that changed before this subscription
    return off;
  }, [store]);
  const empty = !store.turns.length && !store.notice && !store.queue.length;
  // Follow new content only when its height actually changes (no layout read on every render).
  useEffect(() => {
    const el = scroller.current;
    const content = el?.firstElementChild;
    if (!content) return;
    const follow = () => { if (stick.current) el.scrollTop = el.scrollHeight; };
    const ro = new ResizeObserver(follow);
    ro.observe(content);
    ro.observe(el);
    follow();
    return () => ro.disconnect();
  }, [empty, store.chatId]);
  useEffect(() => { stick.current = true; const el = scroller.current; if (el) el.scrollTop = el.scrollHeight; }, [store.chatId]);

  const onScroll = () => {
    const el = scroller.current;
    const near = el.scrollHeight - el.scrollTop - el.clientHeight < 80;
    stick.current = near;
    if (away === near) setAway(!near);
  };
  const toBottom = () => { stick.current = true; scroller.current.scrollTo({ top: scroller.current.scrollHeight, behavior: "smooth" }); };

  return html`
    <div class="chat-scroll" ref=${scroller} onScroll=${onScroll}>
      ${empty
        ? html`<${EmptyState} onPick=${(s) => store.send(s)} />`
        : html`
          <div class="chat-col">
            ${store.notice && html`<div class="notice"><${Icon} name="clock" /><span class="grow">${store.notice}</span></div>`}
            ${store.turns.map((t) => html`<${TurnView} key=${t.id} v=${t.v} turn=${t} store=${store} onOpenFile=${onOpenFile} />`)}
            ${store.queue.map((q) => html`
              <div class="mid-reply">
                <${UserMessage} text=${q.text} attachments=${q.attachments} queued />
                <div class="mid-status"><span>Waiting</span><button class="link" type="button" onClick=${() => store.unqueue(q.id)}>Remove</button></div>
              </div>`)}
          </div>`}
      ${away && html`<button class="jump" type="button" aria-label="Scroll to the newest message" onClick=${toBottom}><${Icon} name="caret-down" /></button>`}
    </div>
    ${store.busyElsewhere && html`<div class="busy-bar"><span class="spinner"></span>PRISM is working in another chat of this project</div>`}
    <${Composer} store=${store} />`;
}

export function mountChat(container, store, { onOpenFile }) {
  render(html`<${ChatPanel} store=${store} onOpenFile=${onOpenFile} />`, container);
}
