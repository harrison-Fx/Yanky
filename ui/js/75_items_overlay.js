/* ---- items overlay ---- */
const OV = {id: null, filter: "all", q: "", data: null, rows: new Map(), reason: new Set(), menu: null, last: 0};
const FILTERS = [["all", "All"], ["downloading", "Downloading"], ["pending", "Waiting"], ["done", "Saved"], ["failed", "Failed"], ["skipped", "Skipped"]];
const inFilter = (f, st) => f === "all" || (f === "downloading" ? st === "active" || st === "paused" : st === f);

function ring(st, p) {
  const R = 9.5, C = 2 * Math.PI * R, arc = (v, col) => `<circle cx="13" cy="13" r="${R}" fill="none" stroke="${col}" stroke-width="2.6" stroke-linecap="round" stroke-dasharray="${(C * v / 100).toFixed(1)} ${C.toFixed(1)}" transform="rotate(-90 13 13)"/>`;
  const base = (col, dash = "") => `<circle cx="13" cy="13" r="${R}" fill="none" stroke="${col}" stroke-width="2.6" ${dash ? `stroke-dasharray="${dash}"` : ""}/>`;
  const txt = (t, col, sz = 8.5) => `<text x="13" y="16" text-anchor="middle" font-size="${sz}" font-weight="600" fill="${col}" font-family="var(--mono)">${t}</text>`;
  let inner;
  if (st === "active") inner = base("#2E3138") + arc(Math.max(p, 3), "var(--gold)") + txt(Math.round(p), "var(--gold-hi)");
  else if (st === "paused") inner = base("#2E3138") + arc(Math.max(p, 3), "#6B7280") + `<path d="M11 9.5v7M15 9.5v7" stroke="var(--muted)" stroke-width="2" stroke-linecap="round"/>`;
  else if (st === "done") inner = base("var(--good)") + `<path d="M8.5 13.2l3.2 3.2 5.8-6.4" fill="none" stroke="var(--good)" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"/>`;
  else if (st === "failed") inner = base("var(--bad)") + txt("!", "var(--bad)", 13);
  else if (st === "skipped") inner = base("#3A3E47", "2 3") + `<path d="M9.5 13h7" stroke="var(--faint)" stroke-width="2" stroke-linecap="round"/>`;
  else inner = base("#3A3E47", "2 3.4");
  return `<svg class="ring" width="26" height="26" viewBox="0 0 26 26" role="img" aria-label="${st}">${inner}</svg>`;
}
const ib = (act, icon, label, cls = "") => `<button class="ibtn ${cls}" data-ia="${act}" aria-label="${label}" title="${label}">${icon}</button>`;
const archOn = () => S.settings?.archive_lookup !== false;
function rowActs(st, hasFile, gone, arch) {
  const more = ib("more", ICON.more, "More");
  if (st === "failed" && gone && archOn()) return `<button class="find" data-ia="arch">${ICON.archive}${arch ? "View copies" : "Find copies"}</button>` + ib("why", ICON.info, "Why it failed") + more;
  if (st === "pending") return ib("next", ICON.next, "Download next") + ib("skip", ICON.skip, "Skip item") + more;
  if (st === "active") return ib("pause", ICON.pause, "Pause item") + ib("cancel", ICON.x, "Cancel item") + more;
  if (st === "paused") return ib("resume", ICON.play, "Resume item", "gold") + ib("cancel", ICON.x, "Cancel item") + more;
  if (st === "done") return ib("play", ICON.play, "Play file") + ib("show", ICON.folder, "Show in folder") + more;
  if (st === "failed") return ib("retry", ICON.retry, "Retry item", "pri") + ib("why", ICON.info, "Why it failed") + more;
  return ib("unskip", ICON.dl, "Download this item", "gold") + more;   // skipped
}
function archChip(i, gone, arch) {
  if (!gone || !archOn()) return "";
  const b = OV.data?.bulk;
  if (arch) return arch[0] === "copy" ? `<span class="ar-chip g">Video copy · ${arch[1]}</span>` : arch[0] === "info" ? `<span class="ar-chip">Info only · ${arch[2]}</span>` : `<span class="ar-chip">Nothing found</span>`;
  if (b?.running) return `<span class="ar-chip">${b.cur === i ? "Checking…" : "Waiting"}</span>`;
  return "";
}
function rowHtml(r, job) {
  const [i, st, t, p, q, err, tries, hasFile, gone, arch] = r;
  const why = OV.reason.has(i) && st === "failed"
    ? `<div class="it-why"><span>${esc(err || "It failed, but yt-dlp gave no reason.")}${tries > 1 ? ` (tried ${tries} times)` : ""}</span>${job?.hint_cookies && job.signin_target?.target ? `<button class="btn" data-ia="signin" data-target="${esc(job.signin_target.target)}">Sign in to ${esc(job.signin_target.label)}</button>` : ""}</div>` : "";
  return `<div class="it-main"><span class="n">${i}</span>${ring(st, p)}<span class="t" title="${esc(t || "")}">${esc(t || "Item " + i)}</span>${q ? `<span class="tag" title="Saved at ${esc(q)}">${esc(q)}</span>` : ""}${archChip(i, gone, arch)}<span class="acts">${rowActs(st, hasFile, gone, arch)}</span></div>${why}`;
}
function openItems(id) {
  OV.id = id; OV.filter = "all"; OV.q = ""; OV.data = null; OV.rows.clear(); OV.reason.clear(); OV.menu = null;
  const ov = $("ov"); ov.classList.remove("hidden");
  ov.innerHTML = `<div class="ov-head"><button class="btn" id="ov-back">${ICON.back}Queue</button><div class="ov-title ellipsis" id="ov-title"></div><span id="ov-tags" class="row"></span></div>
    <div class="ov-sum" id="ov-sum"></div>
    <div class="ov-arch hidden" id="ov-arch"></div>
    <div class="ov-tools"><span class="row wrap" id="ov-pills"></span><div class="grow"></div><input id="ov-q" class="input" style="height:28px;width:200px;font-size:12px" placeholder="Search items…" autocomplete="off" spellcheck="false"></div>
    <div class="ov-list" id="ov-list"></div>`;
  $("ov-back").onclick = closeItems;
  $("ov-q").oninput = (e) => { OV.q = e.target.value.trim().toLowerCase(); renderItems(); };
  $("ov-pills").onclick = (e) => { const b = e.target.closest("[data-f]"); if (b) { OV.filter = b.dataset.f; renderItems(); } };
  $("ov-list").onclick = onItemClick;
  ov.onclick = (e) => { if (OV.menu && !e.target.closest(".menu") && !e.target.closest('[data-ia="more"]')) { OV.menu = null; renderMenu(); } };
  renderItems();
  refreshItems();
}
function closeItems() { OV.id = null; $("ov").classList.add("hidden"); $("ov").innerHTML = ""; OV.rows.clear(); }
async function refreshItems() {
  if (OV.id == null) return;
  const id = OV.id, r = await call("get_job_items", id);
  if (OV.id !== id) return;
  if (!r || !r.ok) { closeItems(); return; }
  OV.data = r; OV.last = Date.now(); renderItems();
}
function renderItems() {
  if (OV.id == null || !$("ov-list")) return;
  const job = S.jobs.find(j => j.id === OV.id), d = OV.data;
  if (!job) { closeItems(); return; }
  $("ov-title").textContent = job.title || job.url;
  $("ov-title").title = job.title || job.url;
  $("ov-tags").innerHTML = `<span class="tag">Playlist</span><span class="tag">${esc(tagLabel(job))}</span><span class="tag">${plTotal(job)} items</span>`;
  const c = job.counts || {done: 0, failed: 0, active: 0, pending: 0, paused: 0, skipped: 0};
  const wanted = plTotal(job) - c.skipped;
  $("ov-sum").innerHTML = `<span style="color:var(--gold-hi)">${c.done} of ${wanted} saved</span>${c.active ? `<span>${c.active} downloading</span>` : ""}${c.failed ? `<span style="color:var(--bad-text)">${c.failed} failed</span>` : ""}${job.speed ? `<span>${esc(job.speed)}</span>` : ""}${job.eta ? `<span>ETA ${esc(job.eta)}</span>` : ""}${job.pool_note ? `<span style="color:var(--bad-text)">${esc(job.pool_note)}</span>` : ""}<div class="bar ${job.state === "paused" ? "idle" : ""}"><div style="width:${job.overall}%"></div></div>`;
  renderOvArch(d);
  const counts = {all: plTotal(job), downloading: c.active + c.paused, pending: c.pending, done: c.done, failed: c.failed, skipped: c.skipped};
  $("ov-pills").innerHTML = FILTERS.filter(([k]) => k !== "skipped" || counts.skipped).map(([k, l]) =>
    `<button class="fpill ${OV.filter === k ? "on" : ""}" data-f="${k}">${l}<b>${counts[k]}</b></button>`).join("");
  const list = $("ov-list");
  if (!d) { if (!list.firstChild) list.innerHTML = `<div class="ov-empty">Loading items…</div>`; return; }
  list.querySelector(".ov-empty")?.remove();
  const rows = d.items.filter(r => inFilter(OV.filter, r[1]) && (!OV.q || (r[2] || "").toLowerCase().includes(OV.q) || String(r[0]) === OV.q));
  const keep = new Set(rows.map(r => r[0]));
  for (const [k, el] of OV.rows) if (!keep.has(k)) { el.remove(); OV.rows.delete(k); }
  let prev = null;
  for (const r of rows) {
    let el = OV.rows.get(r[0]);
    if (!el) { el = document.createElement("div"); OV.rows.set(r[0], el); el.dataset.i = r[0]; }
    const html = rowHtml(r, job);
    if (el._h !== html) { el.innerHTML = html; el._h = html; }
    el.className = `it s-${r[1]}${r[1] === "active" || r[1] === "failed" ? " always" : ""}`;
    const want = prev ? prev.nextSibling : list.firstChild;
    if (el !== want) list.insertBefore(el, want);
    prev = el;
  }
  if (!rows.length) { if (!list.querySelector(".ov-empty")) list.insertAdjacentHTML("beforeend", `<div class="ov-empty">${OV.q || OV.filter !== "all" ? "No items match." : "No items yet."}</div>`); }
  else list.querySelector(".ov-empty")?.remove();
  renderMenu();
}
function renderOvArch(d) {
  const el = $("ov-arch"); if (!el) return;
  const b = d?.bulk, n = d?.gone || 0;
  if (!archOn() || (!n && !b?.running)) { el.classList.add("hidden"); el.innerHTML = ""; return; }
  el.classList.remove("hidden");
  const html = b?.running
    ? `<span class="spin"></span><span class="grow">Checking archives: ${b.done} of ${b.total} · one at a time, with a short pause</span><button class="btn" data-ba="stop">Stop</button>`
    : `<span class="grow">${n} private or deleted ${n === 1 ? "video" : "videos"}${b?.note ? ` · <span style="color:var(--bad-text)">${esc(b.note)}</span>` : ""}</span><button class="find" data-ba="start">${ICON.archive}Find archived copies (${n})</button>`;
  if (el._h !== html) { el.innerHTML = html; el._h = html; }
  el.onclick = async (e) => {
    const t = e.target.closest("[data-ba]"); if (!t) return;
    if (t.dataset.ba === "stop") { await call("archive_bulk_stop"); refreshItems(); return; }
    archRun("archive_bulk_start", OV.id);
  };
}
function renderMenu() {
  $("ov").querySelector(".menu")?.remove();
  if (!OV.menu || !OV.data) return;
  const r = OV.data.items.find(x => x[0] === OV.menu.i), btn = $("ov-list").querySelector(`[data-i="${OV.menu.i}"] [data-ia="more"]`);
  if (!r || !btn) { OV.menu = null; return; }
  const items = [["copy_url", ICON.copy, "Copy link"]];
  if (r[1] === "done") items.push(["redownload", ICON.retry, "Re-download"]);
  if (r[1] === "failed" && r[8] && archOn()) items.unshift(["arch", ICON.archive, "Find archived copies"]);
  if (r[1] === "failed") items.push(["copy_error", ICON.copy, "Copy error text"]);
  if (r[1] !== "active") items.push(["remove", ICON.x, "Remove from list"]);
  const ob = $("ov").getBoundingClientRect(), bb = btn.getBoundingClientRect();
  const m = document.createElement("div");
  m.className = "menu";
  m.style.right = Math.max(8, ob.right - bb.right) + "px";
  const top = bb.bottom - ob.top + 4;
  m.style.top = (top + 150 > ob.height ? Math.max(8, bb.top - ob.top - 4 - items.length * 30 - 10) : top) + "px";
  m.innerHTML = items.map(([a, ic, l]) => `<button data-ma="${a}">${ic}${l}</button>`).join("");
  m.onclick = async (e) => {
    const b = e.target.closest("[data-ma]"); if (!b) return;
    const i = OV.menu.i; OV.menu = null; m.remove();
    await itemDo(i, b.dataset.ma);
  };
  $("ov").appendChild(m);
}
async function itemDo(i, act) {
  if (act === "arch") { archRun("find_archived_item", OV.id, i); return; }
  const r = await call("item_action", OV.id, i, act);
  if (act === "copy_url" || act === "copy_error") { if (r?.ok) toast(act === "copy_url" ? "Link copied" : "Error text copied"); }
  else if (r && !r.ok && r.error) toast(r.error, true);
  refreshItems();
}
async function onItemClick(e) {
  const b = e.target.closest("[data-ia]"); if (!b) return;
  const row = b.closest("[data-i]"), i = +row.dataset.i, a = b.dataset.ia;
  if (a === "more") { OV.menu = OV.menu?.i === i ? null : {i}; renderMenu(); return; }
  if (a === "why") { OV.reason.has(i) ? OV.reason.delete(i) : OV.reason.add(i); row._h = ""; renderItems(); return; }
  if (a === "signin") { const r = await call("sign_in", b.dataset.target, OV.id); if (r && !r.ok) toast(r.error, true); return; }
  await itemDo(i, a);
}

/* quality/format chips for a queue card: blue is video, yellow is audio */
function jobChips(j, size = "") {
  const sz = size ? chip("sz", size) : "";
  if (j.audio_only) {
    const [fmt, q] = String(j.tag).split(" · ");
    return chip("aud", fmt, ICON.music) + (q && q !== "Auto" ? chip("q", q) : "") + sz;
  }
  return (j.playlist ? chip("site", "Playlist") : "") + chip("vid", tagLabel(j), ICON.film) + sz;
}
const host = (u) => { try { return new URL(u).hostname.replace(/^www\./, ""); } catch { return ""; } };
function jobCard(j) {
  const title = esc(j.title || j.url);
  const tag = `${jobChips(j)}${j.dup_note && !j.already_downloaded ? `<span class="tag have-tag" title="${esc(j.dup_note)}">${esc(j.dup_note)}</span>` : ""}`;
  const btn = (action, label, cls = "") => `<button class="btn ${cls}" data-job="${j.id}" data-act="${action}">${label}</button>`;
  const ibtn = (action, icon, label) => `<button class="btn icon-btn" data-job="${j.id}" data-act="${action}" aria-label="${label}" title="${label}">${icon}</button>`;
  const item = j.playlist_total ? `Item ${j.playlist_current}/${j.playlist_total}` : "";

  if (j.state === "downloading" && j.seg) {
    return `<article class="job active seg st-${j.seg.stage}">
      <div class="row"><span class="job-title grow ellipsis" title="${title}">${title}</span>${tag}
        ${ibtn("pause", ICON.pause, "Pause")}${ibtn("cancel", ICON.x, "Cancel")}</div>
      ${segBarHtml(j)}
      <div class="job-meta">${segMeta(j)}</div>
    </article>`;
  }
  if (j.state === "downloading" || j.state === "resolving") {
    const plBar = j.playlist && plTotal(j) > 0 && j.state === "downloading";
    const indet = j.state === "resolving" || (j.percent === 0 && !j.size);
    const lead = j.state === "resolving" ? "Fetching info…" : j.status === "Processing" ? "Processing…" : j.parallel ? j.status : `${j.status} ${j.percent ? j.percent.toFixed(1) + "%" : ""}`;
    return `<article class="job active">
      <div class="row"><span class="job-title grow ellipsis" title="${title}">${title}</span>${tag}
        ${j.state === "downloading" ? ibtn("pause", ICON.pause, "Pause") : ""}${ibtn("cancel", ICON.x, "Cancel")}</div>
      <div class="bar ${(indet && !plBar) || j.status === "Processing" && !plBar ? "indet" : ""}"><div style="width:${plBar ? j.overall : j.percent}%"></div></div>
      <div class="job-meta"><span class="lead">${esc(lead)}</span>${plBar ? "" : item ? `<span>${item}</span>` : ""}${plBar ? `<span>${j.overall.toFixed(0)}% of playlist</span>` : ""}${j.pool_note ? `<span style="color:var(--bad-text)">${esc(j.pool_note)}</span>` : ""}${j.size ? `<span>of ${esc(j.size)}</span>` : ""}${j.speed ? `<span>${esc(j.speed)}</span>` : ""}${j.eta ? `<span>ETA ${esc(j.eta)}</span>` : ""}</div>
      ${plBtn(j)}
    </article>`;
  }
  if (j.state === "held") {
    const editing = S.holdEdit === j.id, aud = !!j.audio_only;
    const detail = !j.hold_ready ? "Fetching details…" : [host(j.url), j.hold_est ? "about " + j.hold_est : "", aud ? "audio" : "video"].filter(Boolean).join(" · ");
    const edit = !editing ? "" : `<div class="hold-edit"><div class="seg" role="group" aria-label="Download as"><button data-job="${j.id}" data-act="hold:mode:video" class="${aud ? "" : "on"}">${ICON.film}Video</button><button data-job="${j.id}" data-act="hold:mode:audio" class="${aud ? "on" : ""}">${ICON.music}Audio</button></div>
        <div class="row wrap" style="gap:6px">${aud ? S.state.audio_formats.map(([k, l]) => `<button class="pill ${j.audio_format === k ? "on" : ""}" data-job="${j.id}" data-act="hold:af:${k}">${l}</button>`).join("")
          : S.state.qualities.map(q => `<button class="pill ${j.quality === q ? "on" : ""}" data-job="${j.id}" data-act="hold:q:${q}">${q}</button>`).join("")}</div></div>`;
    return `<article class="job held"><div class="row">${ICON.clock}
      <div class="grow" style="min-width:0"><div class="job-title ellipsis" title="${title}">${title}</div><div class="small muted">${esc(detail)}</div></div>
      ${tag}<span class="tag hold-tag">On hold</span>${btn("start", "Start", "primary")}${btn("hold:edit", editing ? "Done" : "Change")}${ibtn("remove", ICON.x, "Remove from list")}</div>${edit}</article>`;
  }
  if (j.state === "queued") {
    return `<article class="job"><div class="row" style="color:var(--muted)">${ICON.clock}<span class="grow ellipsis" style="color:var(--text2)" title="${title}">${title}</span>${tag}<span class="small">Queued</span>${ibtn("cancel", ICON.x, "Cancel")}</div></article>`;
  }
  if (j.state === "paused") {
    return `<article class="job">
      <div class="row"><span class="job-title grow ellipsis" title="${title}">${title}</span>${tag}${btn("resume", ICON.play + "Resume")}${ibtn("cancel", ICON.x, "Cancel")}</div>
      ${j.playlist && j.overall ? `<div class="bar idle"><div style="width:${j.overall}%"></div></div>` : j.seg ? `<div class="bar idle"><div style="width:${j.seg.overall}%"></div></div>` : j.percent ? `<div class="bar idle"><div style="width:${j.percent}%"></div></div>` : ""}
      <div class="job-meta"><span>Paused${j.playlist && j.overall ? " at " + j.overall.toFixed(0) + "% of playlist" : j.seg ? " at " + Math.round(j.seg.overall) + "%" : j.percent ? " at " + j.percent.toFixed(0) + "%" : ""}</span>${item ? `<span>${item}</span>` : ""}${j.size ? `<span>${esc(j.size)}</span>` : ""}</div>
      ${plBtn(j)}
    </article>`;
  }
  if (j.state === "done") {
    const meta = j.already_downloaded ? `<span>${esc(["Already downloaded", j.dup_note].filter(Boolean).join(" · "))}</span>`
      : `<span>Done</span>${jobChips(j, j.final_size)}`;
    return `<article class="job"><div class="row">${ICON.ok}
      <div class="grow" style="min-width:0"><div class="job-title ellipsis" title="${title}">${title}</div><div class="small muted row" style="gap:6px;flex-wrap:wrap">${meta}</div></div>
      ${ibtn("copy_url", ICON.copy, "Copy link")}${btn("open", j.has_file ? "Show in folder" : "Open folder")}${ibtn("remove", ICON.x, "Remove from list")}</div>${plBtn(j)}</article>`;
  }
  if (j.state === "error") {
    return `<article class="job error"><div class="row">${ICON.err}
      <div class="grow" style="min-width:0"><div class="job-title ellipsis" title="${title}">${title}</div>
        <div class="small" style="color:var(--bad-text)">${esc(j.hint_text || j.status || "Error")}</div></div>
      ${["Solver missing", "ffmpeg missing"].includes(j.status) ? btn("check", "Fix it…", "bad") : ""}
      ${j.gone && archOn() ? btn("arch", ICON.archive + "Find archived copies", "find") : ""}${j.page ? btn("scan", "Scan this page", "find") : ""}${j.hint_cookies ? (j.signin_target?.target
          ? `<button class="btn bad" data-job="${j.id}" data-act="signin" data-target="${esc(j.signin_target.target)}">Sign in to ${esc(j.signin_target.label)}</button>`
          : btn("cookies", "Cookies…", "bad")) : ""}${btn("retry", "Retry", "bad")}${ibtn("copy_url", ICON.copy, "Copy link")}${ibtn("remove", ICON.x, "Remove from list")}</div>${plBtn(j)}</article>`;
  }
  // cancelled
  return `<article class="job"><div class="row" style="color:var(--muted)">${ICON.off}<span class="grow ellipsis" title="${title}">${title}</span><span class="small">Cancelled</span>${btn("retry", "Retry")}${ibtn("remove", ICON.x, "Remove from list")}</div></article>`;
}

/* The picture on a queue row: what the info lookup found, or YouTube's own for a YouTube link */
function queueThumb(j) {
  const m = /(?:[?&]v=|youtu\.be\/|\/shorts\/)([\w-]{11})/.exec(j.url || "");
  const src = j.thumb || (m ? `https://i.ytimg.com/vi/${m[1]}/mqdefault.jpg` : "");
  return `<div class="qth ${j.audio_only ? "aud" : ""}" aria-hidden="true">${j.audio_only ? ICON.music : ICON.film}${src ? `<img src="${esc(src)}" alt="" loading="lazy" referrerpolicy="no-referrer" onerror="this.remove()">` : ""}</div>`;
}
const DENSITY = {
  compact: '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><path d="M4 5h16M4 9.7h16M4 14.3h16M4 19h16"/></svg>',
  default: '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><path d="M4 6h16M4 12h16M4 18h16"/></svg>',
  comfy: '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><path d="M4 8h16M4 16h16"/></svg>',
};
function renderQueue() {
  const q = $("queue");
  const active = S.jobs.filter(j => ["downloading", "resolving"].includes(j.state)).length;
  const waiting = S.jobs.filter(j => j.state === "queued").length;
  const paused = S.jobs.filter(j => j.state === "paused").length;
  const held = S.jobs.filter(j => j.state === "held").length;
  $("start-held").classList.toggle("hidden", !held);
  $("start-held").textContent = `Start held (${held})`;
  $("queue-count").textContent = S.jobs.length
    ? [`${S.jobs.length} item${S.jobs.length === 1 ? "" : "s"}`, active && `${active} active`, waiting && `${waiting} waiting`, paused && `${paused} paused`, held && `${held} on hold`].filter(Boolean).join(" · ")
    : "";
  const anyRunning = S.jobs.some(j => ["downloading", "queued", "resolving"].includes(j.state));
  $("pause-all").textContent = anyRunning || !paused ? "Pause all" : "Resume all";
  $("pause-all").disabled = !anyRunning && !paused;
  $("clear-finished").disabled = !S.jobs.some(j => ["done", "cancelled"].includes(j.state));

  if (!S.jobs.length) {
    if (!q.querySelector(".empty")) { q.innerHTML = `<div class="empty"><div style="font-weight:600;color:var(--text2);margin-bottom:4px">Nothing in the queue</div>Paste a link on the left and press Add. Downloads run one at a time, newest at the top.</div>`; cardCache.clear(); }
    return;
  }
  q.querySelector(".empty")?.remove();
  const ids = S.jobs.map(j => String(j.id));
  // remove cards for jobs that are gone
  for (const el of [...q.children]) if (!ids.includes(el.dataset.id)) { el.remove(); cardCache.delete(el.dataset.id); }
  // insert/update in order
  const byId = new Map([...q.children].map(el => [el.dataset.id, el]));
  let prev = null;
  for (const j of S.jobs) {
    const id = String(j.id), html = jobCard(j);
    let el = byId.get(id);
    if (!el) { el = document.createElement("div"); el.dataset.id = id; }
    // a split-progress card only redraws when something besides its live numbers changes; the numbers are patched in place
    const th = queueThumb(j);
    const key = th + (j.state === "downloading" && j.seg
      ? jobCard({...j, speed: "", eta: "", percent: 0, seg: {...j.seg, stage: "video", v: 0, a: 0, wv: .94, overall: 0, merge_age: 0}}) : html);
    el.className = "qrow";
    if (cardCache.get(id) !== key) {
      el.innerHTML = th + html; cardCache.set(id, key);
    } else if (j.state === "downloading" && j.seg) patchSeg(el, j);
    const want = prev ? prev.nextSibling : q.firstChild;
    if (el !== want) q.insertBefore(el, want);
    prev = el;
  }
}

async function onQueueClick(e) {
  const b = e.target.closest("[data-act]");
  if (!b) return;
  const id = +b.dataset.job, act = b.dataset.act;
  if (act === "items") { openItems(id); return; }
  if (act.startsWith("hold:")) {
    const [, kind, val] = act.split(":");
    if (kind === "edit") { S.holdEdit = S.holdEdit === id ? null : id; renderQueue(); return; }
    const o = kind === "mode" ? {audio_only: val === "audio"} : kind === "q" ? {quality: val, audio_only: false} : {audio_format: val, audio_only: true};
    await call("hold_change", id, o);
    const r = await call("poll", S.logSeq, S.reqRev, S.settingsRev); if (r) { applyPoll(r); renderQueue(); }
    return;
  }
  if (act === "arch") { archRun("find_archived_job", id); return; }
  if (act === "scan") { const jb = S.jobs.find(x => x.id === id); if (jb) openGrab(jb.url, "scanning"); return; }
  if (act === "cookies") { S.section = "cookies"; openModal("settings"); return; }
  if (act === "check") { openModal("check"); return; }
  if (act === "signin") { const r = await call("sign_in", b.dataset.target, id); if (r && !r.ok) toast(r.error, true); return; }
  const r = await call("job_action", id, act);
  if (act === "copy_url" && r?.ok) toast("Link copied");
  else if (r && !r.ok && r.error) toast(r.error, true);
}


$("qsize").innerHTML = ["compact", "default", "comfy"].map(k => `<button data-qsize="${k}" aria-label="${k[0].toUpperCase() + k.slice(1)} rows" title="${k[0].toUpperCase() + k.slice(1)} rows">${DENSITY[k]}</button>`).join("");
$("qsize").addEventListener("click", async e => {
  const b = e.target.closest("[data-qsize]"); if (!b) return;
  const r = await call("set_setting", "library_size", b.dataset.qsize);
  if (r?.ok) { S.settings = r.settings; rerender(); } else if (r) toast(r.error, true);
});
