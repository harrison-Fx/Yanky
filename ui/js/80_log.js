/* ------------------------------------------------------------------ */
/* Log: coloured lines, All / Problems, Copy, Show, expanded view      */
/* ------------------------------------------------------------------ */
const LOG = {entries: [], filter: "all", full: false, open: false, seen: 0};   // entries: newest first
const LI = {
  ok: '<svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M5 13l4 4L19 7"/></svg>',
  warn: '<svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 4l9 16H3z"/><path d="M12 10v4"/></svg>',
  err: '<svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="M12 7v6M12 16.5v.5"/></svg>',
  expand: '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 9V4h5M20 15v5h-5M4 4l6 6M20 20l-6-6"/></svg>',
};
const isProblem = e => e.kind === "error" || e.kind === "warn";
const logShown = e => LOG.filter === "all" || isProblem(e);
const narrowLayout = () => matchMedia("(max-width:760px)").matches;

function logLine(e) {
  const ic = e.kind === "done" ? LI.ok : e.kind === "warn" ? LI.warn : e.kind === "error" ? LI.err : "";
  const show = e.job && (isProblem(e) || e.kind === "done") && S.jobs.some(j => j.id === e.job) ? `<a class="lshow" data-show="${e.job}" role="button" tabindex="0">Show</a>` : "";
  return `${e.ts ? `<span class="ts">${esc(e.ts)}</span>` : ""}<span class="lic k-${e.kind}">${ic}</span><span class="lt k-${e.kind}">${esc((e.job ? e.text.replace(/^#\d+ /, "") : e.text).replace(/^\u26a0\s*/, ""))}</span>${show}`;
}
function logNode(e) {
  const d = document.createElement("div");
  d.className = (e.history ? "hist " : "") + (e.kind === "progress" || e.history ? "" : "fresh");
  d.innerHTML = logLine(e);
  return d;
}
const logBoxes = () => [$("log"), LOG.full ? $("log-full") : null].filter(Boolean);

function renderLog() {
  for (const box of logBoxes()) {
    const frag = document.createDocumentFragment();
    for (const e of LOG.entries) if (logShown(e)) { const d = logNode(e); d.classList.remove("fresh"); frag.append(d); }
    const none = !frag.childNodes.length;
    box.replaceChildren(frag);
    if (none && LOG.filter === "problems") box.innerHTML = `<div class="log-empty">No problems. Everything that ran went fine.</div>`;
  }
  document.querySelectorAll("[data-lfilter]").forEach(b => b.classList.toggle("on", b.dataset.lfilter === LOG.filter));
  renderLogNote();
}

function renderLogNote() {
  const n = LOG.entries.filter(e => e.kind === "error" && !e.history && e.seq > LOG.seen).length;
  const note = $("log-note");
  note.classList.toggle("hidden", !n);
  note.innerHTML = n ? `<span class="pdot"></span>${n} problem${n === 1 ? "" : "s"}` : "";
  $("log-panel")?.classList.toggle("has-problem", !!n);
}

function appendLogs(entries) {
  if (!entries.length) return;
  const fresh = [];
  for (const e of entries) { S.logSeq = Math.max(S.logSeq, e.seq); LOG.entries.unshift(e); fresh.unshift(e); }
  LOG.entries.length = Math.min(LOG.entries.length, 500);
  if (LOG.open || LOG.full) LOG.seen = S.logSeq;
  const shown = fresh.filter(logShown);
  if (shown.length) {
    for (const box of logBoxes()) {
      box.querySelector(".log-empty")?.remove();
      const frag = document.createDocumentFragment();
      for (const e of shown) frag.append(logNode(e));
      box.prepend(frag);
      while (box.children.length > 500) box.lastChild.remove();
    }
  }
  renderLogNote();
}

function logText() { return LOG.entries.filter(logShown).reverse().map(e => `${e.ts ? e.ts + " " : ""}${e.text}`); }

function setLogFull(on) {
  LOG.full = on; LOG.seen = S.logSeq;
  $("logfull").classList.toggle("hidden", !on);
  $("queue-panel").classList.toggle("hidden", on);
  renderLog();
}
function setLogOpen(on) {          // narrow window: the log folds under the queue
  LOG.open = on; if (on) LOG.seen = S.logSeq;
  $("log-panel").classList.toggle("open", on);
  renderLogNote();
  if (on) $("log-panel").scrollIntoView({block: "nearest", behavior: "smooth"});
}
function showJob(id) {
  if (LOG.full) setLogFull(false);
  const el = document.querySelector(`#queue [data-id="${id}"]`);
  if (!el) { toast("That item is no longer in the queue."); return; }
  el.scrollIntoView({block: "center", behavior: "smooth"});
  const card = el.querySelector(".job"); card?.classList.remove("flash-row"); void card?.offsetWidth; card?.classList.add("flash-row");
}

$("log-expand").innerHTML = LI.expand;
$("log-expand").onclick = () => setLogFull(true);
$("logfull-back").onclick = () => setLogFull(false);
document.querySelectorAll("[data-lfilter]").forEach(b => b.onclick = () => { LOG.filter = b.dataset.lfilter; renderLog(); });
const copyLog = async () => { const r = await call("log_copy", logText()); toast(r?.ok ? "Log copied" : "Couldn't copy the log.", !r?.ok); };
$("log-copy").onclick = copyLog; $("logfull-copy").onclick = copyLog;
$("logfull-save").onclick = async () => {
  const r = await call("log_save", logText());
  if (r?.ok) toast("Log saved"); else if (r && !r.cancelled) toast(r.error || "Couldn't save the log.", true);
};
const clearLogs = async () => { await call("clear_log"); LOG.entries = []; LOG.seen = S.logSeq; renderLog(); };
$("clear-log").onclick = clearLogs; $("logfull-clear").onclick = clearLogs;
$("log-head").addEventListener("click", e => { if (narrowLayout() && !e.target.closest("button")) setLogOpen(!LOG.open); });
document.addEventListener("click", e => { const a = e.target.closest("[data-show]"); if (a) showJob(+a.dataset.show); });
document.addEventListener("keydown", e => { if (e.key === "Enter" && e.target.matches?.("[data-show]")) showJob(+e.target.dataset.show); });
addEventListener("resize", () => { if (!narrowLayout() && LOG.open) setLogOpen(false); });
