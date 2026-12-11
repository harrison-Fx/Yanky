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
function logGroups(entries) {  // entries newest first; consecutive lines with the same heading and item share a group
  const groups = [];
  for (const e of entries) {
    const sp = logSplit(e);
    let g = groups[groups.length - 1];
    if (!g || g.sec !== sp.sec || g.job !== e.job) { g = {sec: sp.sec, job: e.job, items: []}; groups.push(g); }
    const last = g.items[g.items.length - 1];
    if (e.kind === "progress" && last && last.e.kind === "progress") { last.more++; continue; }   // keep the latest of a run
    g.items.push({e, sp, more: 0});
  }
  return groups;
}
function logItemHtml(it, fresh) {
  const {e, sp} = it;
  const ic = e.kind === "done" ? LI.ok : e.kind === "warn" ? LI.warn : e.kind === "error" ? LI.err : "";
  const show = e.job && (isProblem(e) || e.kind === "done") && S.jobs.some(j => j.id === e.job) ? `<a class="lshow" data-show="${e.job}" role="button" tabindex="0">Show</a>` : "";
  const cls = "lg-i" + (e.history ? " hist" : "") + (fresh && !e.history && e.kind !== "progress" ? " fresh" : "");
  const tip = sp.raw !== sp.text ? ` title="${esc(sp.raw)}"` : "";
  return `<div class="${cls}">${e.ts ? `<span class="ts">${esc(e.ts)}</span>` : ""}<span class="lic k-${e.kind}">${ic}</span><span class="lt k-${e.kind}"${tip}>${esc(sp.text)}</span>${show}</div>`;
}
function logGroupsHtml(entries, freshAfter) {
  return logGroups(entries).map(g =>
    `<section class="lg"><h4 class="lg-h">${esc(g.sec)}${g.job ? `<span class="lg-j">item ${g.job}</span>` : ""}</h4>${
      g.items.map(it => logItemHtml(it, it.e.seq > freshAfter)).join("")}</section>`).join("");
}
const logBoxes = () => [$("log"), LOG.full ? $("log-full") : null].filter(Boolean);

function renderLog(freshAfter = Infinity) {
  const list = LOG.entries.filter(logShown);
  for (const box of logBoxes()) {
    if (!list.length) box.innerHTML = LOG.filter === "problems" ? `<div class="log-empty">No problems. Everything that ran went fine.</div>` : "";
    else box.innerHTML = logGroupsHtml(list, freshAfter);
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

let logRedraw = 0;
function appendLogs(entries) {
  if (!entries.length) return;
  const before = S.logSeq;
  for (const e of entries) { S.logSeq = Math.max(S.logSeq, e.seq); LOG.entries.unshift(e); }
  LOG.entries.length = Math.min(LOG.entries.length, 500);
  if (LOG.open || LOG.full) LOG.seen = S.logSeq;
  if (!entries.some(logShown)) { renderLogNote(); return; }
  LOG.freshAfter = Math.min(LOG.freshAfter ?? Infinity, before);
  if (!logRedraw) logRedraw = requestAnimationFrame(() => { logRedraw = 0; const f = LOG.freshAfter; LOG.freshAfter = undefined; renderLog(f); });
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
document.addEventListener("keydown", e => { if (e.key === "Escape" && LOG.full && !document.querySelector(".backdrop") && !e.target.matches?.("input,select,textarea")) setLogFull(false); });
addEventListener("resize", () => { if (!narrowLayout() && LOG.open) setLogOpen(false); });
