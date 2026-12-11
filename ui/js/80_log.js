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

// ---- Grouping: lines about the same thing sit under one heading, with plain-language wording ----
const TAG_NAMES = {download: "Download", youtube: "YouTube", info: "Info", metadata: "Metadata", merger: "Merge",
  extractaudio: "Audio", thumbnailsconvertor: "Thumbnail", embedthumbnail: "Thumbnail", fixupm3u8: "Fix-up",
  fixupm4a: "Fix-up", fixupstretched: "Fix-up", movefiles: "Move", sponsorblock: "SponsorBlock", generic: "Page"};
const baseName = p => String(p).replace(/^"|"$/g, "").split(/[\\/]/).pop();
const PLAIN = [   // [pattern, rewrite]: the raw line stays in the tooltip
  [/^Deleting original file .* \(pass -k to keep\)$/, () => "Removed a temporary file after joining"],
  [/^There isn't any metadata to add$/, () => "No extra metadata to add"],
  [/^Merging formats into (.*)$/, m => `Joining video and audio into ${baseName(m[1])}`],
  [/^Destination: (.*)$/, m => `Saving to ${baseName(m[1])}`],
  [/^Downloading (\d+) format\(s\): (.*)$/, m => `Fetching ${m[1]} stream${m[1] === "1" ? "" : "s"} (${m[2].replace(/\+/g, " + ")})`],
  [/^\s*([\d.]+)% of\s+~?\s*(\S+)(?:\s+at\s+(\S+))?(?:\s+ETA\s+(\S+))?/, m => `${m[1]}% of ${m[2]}${m[3] ? ` (${m[3]})` : ""}${m[4] && m[4] !== "00:00" ? `, about ${m[4]} left` : ""}`],
  [/^Downloading webpage$/, () => "Reading the page"],
  [/^Extracting URL: (.*)$/, m => `Looking up ${m[1]}`],
  [/^Solving JS challenges using (.*)$/, m => `Solving YouTube's script check with ${m[1]}`],
  [/^Downloading (.*?) player API JSON$/, m => `Asking YouTube for the ${m[1]} player data`],
  [/^Downloading player (\S+)/, () => "Fetching the YouTube player"],
];
function logSplit(e) {       // -> {sec, text}: heading name and the line without its [tag]
  let text = (e.job ? e.text.replace(/^#\d+ /, "") : e.text).replace(/^⚠\s*/, "");
  let sec = "";
  const m = text.match(/^\[([^\]]+)\]\s*(.*)$/s);
  if (m) {
    const tag = m[1].split(":")[0], low = tag.toLowerCase();
    sec = TAG_NAMES[low] || (tag.charAt(0).toUpperCase() + tag.slice(1));
    text = m[2];
    const nested = text.match(/^\[([^\]]+)\]\s*(.*)$/s);          // e.g. [youtube] [jsc:node] ...
    if (nested) text = nested[2];
  } else if (/^cmd:/.test(text)) { sec = "Command"; text = text.replace(/^cmd:\s*/, ""); }
  else if (/^Deleting original file/.test(text)) sec = "Clean-up";
  else if (/^Done: /.test(text)) { sec = "Result"; text = text.replace(/^Done: /, ""); }
  else if (/^Updated /.test(text) || /^-{3,}/.test(text)) sec = "App";
  else sec = "General";
  if (sec === "YouTube" || sec === "Info") text = text.replace(/^[\w-]{11}: /, "");            // yt-dlp prefixes lines with the video id
  const raw = text;
  for (const [re, fn] of PLAIN) { const pm = text.match(re); if (pm) { text = fn(pm); break; } }
  return {sec, text, raw};
}
// ---- Two views of the same lines: By item (one folded card per download) and Timeline (everything in time order) ----
const LOGV_KEY = "yk_logview";
LOG.view = {mini: "item", full: "time"};
try { Object.assign(LOG.view, JSON.parse(localStorage.getItem(LOGV_KEY) || "{}")); } catch (_) {}
LOG.ev = new Set();            // items whose card is unfolded
const logViewOf = box => box.id === "log-full" ? LOG.view.full : LOG.view.mini;
const GLYPH = {ok: "&#10003;", bad: "!", run: "&#9679;", dim: "&bull;"};

function logRun(rows, desc = false) {        // rows chronological: [{e, sp}]. Category label only on the first row of a run; a run of progress lines keeps the latest
  const keep = [];
  for (const r of rows) {
    const last = keep[keep.length - 1];
    if (r.e.kind === "progress" && last && last.e.kind === "progress" && last.e.job === r.e.job) { if (!desc) keep[keep.length - 1] = r; continue; }
    keep.push(r);
  }
  let prev = null;
  return keep.map(r => {
    const bad = r.e.kind === "error", cat = bad ? "Problem" : r.sp.sec, first = cat !== prev; prev = cat;
    const tip = r.sp.raw !== r.sp.text ? ` title="${esc(r.sp.raw)}"` : "";
    return `<div class="tr${bad ? " e" : r.e.kind === "warn" ? " w" : ""}${r.e.history ? " hist" : ""}"><span class="tm">${esc((r.e.ts || "").slice(0, 8))}</span><span class="cat${bad ? " p" : ""}">${first ? esc(cat) : ""}</span><span class="rail${first ? " first" : ""}"><i></i></span><span class="tx"${tip}>${esc(r.sp.text)}</span></div>`;
  }).join("");
}
function logItems(entries) {   // entries newest first -> events newest-activity first
  const byJob = new Map(), out = [];
  for (const e of entries) {
    if (!e.job) { out.push({job: 0, rows: [e], last: e.seq}); continue; }
    let ev = byJob.get(e.job);
    if (!ev) { ev = {job: e.job, rows: [], last: e.seq}; byJob.set(e.job, ev); out.push(ev); }
    ev.rows.unshift(e);        // oldest first inside an item
  }
  for (const ev of out) {
    ev.split = ev.rows.map(e => ({e, sp: logSplit(e)}));
    ev.cats = new Set(ev.split.map(r => r.e.kind === "error" ? "Problem" : r.sp.sec));
    ev.problem = ev.rows.some(isProblem);
    ev.ts = (ev.rows[ev.rows.length - 1].ts || "").slice(0, 5);
    if (!ev.job) { ev.title = ev.split[0].sp.text; ev.st = "dim"; ev.meta = ""; continue; }
    const j = S.jobs.find(x => x.id === ev.job);
    let t = j?.title;
    if (!t) for (const r of ev.split) {
      const m = r.sp.raw.match(/^(?:Resolved title|Retrying|Started from hold|Fetching info for): (.+)$/) || r.sp.raw.match(/^Fetching info for (.+)$/);
      if (m) t = m[1]; else if (r.e.kind === "done") t = r.sp.raw.replace(/ \(\d+ items\)$/, "");
    }
    ev.title = t || `Item ${ev.job}`;
    const done = ev.rows.some(e => e.kind === "done"), cancelled = ev.rows.some(e => /^Cancelled/.test(e.text.replace(/^#\d+ /, "")));
    if (j && ["downloading", "resolving"].includes(j.state)) { ev.st = "run"; ev.meta = j.state === "resolving" ? "looking it up" : `downloading${j.percent ? " " + Math.round(j.percent) + "%" : ""}`; }
    else if (j && j.state === "error" || (!j || j.state !== "done") && ev.problem && !done) { ev.st = "bad"; ev.meta = "failed"; }
    else if (j?.state === "done" || done) { ev.st = "ok"; ev.meta = ""; }
    else if (j) { ev.st = "dim"; ev.meta = j.state === "queued" ? "waiting" : j.state === "held" ? "on hold" : j.state; }
    else { ev.st = "dim"; ev.meta = cancelled ? "cancelled" : "ended"; }
  }
  return out;
}
const showLink = ev => ev.job && S.jobs.some(j => j.id === ev.job) ? `<a class="lshow" data-show="${ev.job}" role="button" tabindex="0">Show</a>` : "";
function logBandHtml(ev) {
  return `<div class="lgi"><span class="${ev.st}">${GLYPH[ev.st]}</span><span class="nm">${esc(ev.title)}</span><span class="meta">${esc(ev.meta)}</span>${showLink(ev)}</div>`;
}
function logByItem(list) {
  const evs = logItems(list).filter(ev => LOG.filter === "all" || ev.problem);
  return evs.map(ev => {
    if (!ev.job) return `<div class="ev app"><div class="eh static"><span class="tm">${esc(ev.ts)}</span><span class="chev"></span><span class="st dim">&bull;</span><span class="nm">${esc(ev.title)}</span></div></div>`;
    const open = LOG.ev.has(ev.job), when = ev.st === "run" ? "now" : ev.ts;
    return `<div class="ev${open ? " open" : ""}" data-ev="${ev.job}"><div class="eh" role="button" tabindex="0" aria-expanded="${open}"><span class="tm">${esc(when)}</span><span class="chev">&#9656;</span><span class="st ${ev.st}">${GLYPH[ev.st]}</span><span class="nm">${esc(ev.title)}</span><span class="meta">${esc(ev.meta)}</span>${showLink(ev)}<span class="cn${ev.problem ? " p" : ""}" title="${ev.cats.size} categor${ev.cats.size === 1 ? "y" : "ies"}">${ev.cats.size}</span></div><div class="eb">${logRun(ev.split)}</div></div>`;
  }).join("");
}
function logTimeline(list) {     // list newest first; an item band whenever the item changes
  const evs = new Map(logItems(LOG.entries.slice()).filter(ev => ev.job).map(ev => [ev.job, ev]));
  let html = "", cur = null, buf = [];
  const flush = () => { if (!buf.length) return; html += (cur ? (evs.get(cur) ? logBandHtml(evs.get(cur)) : "") : `<div class="lgi"><span class="dim">&bull;</span><span class="nm">App</span></div>`) + logRun(buf, true); buf = []; };
  for (const e of list) { if (e.job !== cur) { flush(); cur = e.job; } buf.push({e, sp: logSplit(e)}); }
  flush();
  return html;
}
const logBoxes = () => [$("log"), LOG.full ? $("log-full") : null].filter(Boolean);

function renderLog() {
  const list = LOG.entries.filter(logShown);
  for (const box of logBoxes()) {
    const view = logViewOf(box);
    box.dataset.view = view;
    const html = !list.length ? "" : view === "item" ? logByItem(LOG.entries) : logTimeline(list);
    box.innerHTML = html || (LOG.filter === "problems" ? `<div class="log-empty">No problems. Everything that ran went fine.</div>` : "");
  }
  document.querySelectorAll("[data-lfilter]").forEach(b => b.classList.toggle("on", b.dataset.lfilter === LOG.filter));
  document.querySelectorAll("[data-lview]").forEach(b => b.classList.toggle("on", LOG.view.full === b.dataset.lview));
  const mv = $("log-view"); if (mv) mv.title = LOG.view.mini === "item" ? "Showing by item. Switch to timeline" : "Showing the timeline. Switch to by item";
  renderLogNote();
}

function renderLogNote() {
  const n = LOG.entries.filter(e => e.kind === "error" && !e.history && e.seq > LOG.seen).length;
  const note = $("log-note");
  note.classList.toggle("hidden", !n);
  note.innerHTML = n ? `<span class="pdot"></span>${n}` : ""; note.title = n ? `${n} problem${n === 1 ? "" : "s"}` : "";
  $("log-panel")?.classList.toggle("has-problem", !!n);
}

let logRedraw = 0;
function appendLogs(entries) {
  if (!entries.length) return;
  for (const e of entries) { S.logSeq = Math.max(S.logSeq, e.seq); LOG.entries.unshift(e); }
  LOG.entries.length = Math.min(LOG.entries.length, 500);
  if (LOG.open || LOG.full) LOG.seen = S.logSeq;
  if (!entries.some(logShown) && LOG.view.mini !== "item" && LOG.view.full !== "item") { renderLogNote(); return; }
  if (!logRedraw) logRedraw = requestAnimationFrame(() => { logRedraw = 0; renderLog(); });
}

function logText() { return LOG.entries.filter(logShown).reverse().map(e => `${e.ts ? e.ts + " " : ""}${e.text}`); }

function setLogFull(on) {
  LOG.full = on; LOG.seen = S.logSeq;
  $("logfull").classList.toggle("hidden", !on);
  $("queue-panel").classList.toggle("hidden", on);
  $("log-panel").classList.toggle("hidden", on);     // the small log makes way for the big one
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
  el.classList.remove("flash-row"); void el.offsetWidth; el.classList.add("flash-row");
}

$("log-expand").innerHTML = LI.expand;
$("log-expand").onclick = () => setLogFull(true);
$("logfull-back").onclick = () => setLogFull(false);
const saveLogView = () => { try { localStorage.setItem(LOGV_KEY, JSON.stringify(LOG.view)); } catch (_) {} renderLog(); };
$("log-view").onclick = e => { e.stopPropagation(); LOG.view.mini = LOG.view.mini === "item" ? "time" : "item"; saveLogView(); };
document.querySelectorAll("[data-lview]").forEach(b => b.onclick = () => { LOG.view.full = b.dataset.lview; saveLogView(); });
document.addEventListener("click", e => {
  const h = e.target.closest(".log .eh:not(.static)"); if (!h || e.target.closest("[data-show]")) return;
  const id = +h.parentElement.dataset.ev; LOG.ev.has(id) ? LOG.ev.delete(id) : LOG.ev.add(id);
  h.parentElement.classList.toggle("open"); h.setAttribute("aria-expanded", LOG.ev.has(id));
});
document.addEventListener("keydown", e => {
  if ((e.key === "Enter" || e.key === " ") && e.target.matches?.(".log .eh:not(.static)")) { e.preventDefault(); e.target.click(); }
});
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
