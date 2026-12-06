/* ------------------------------------------------------------------ */
/* Archive lookup: private or deleted YouTube videos                    */
/* ------------------------------------------------------------------ */
let AR = null;   // {mode: consent | loading | result | error | gone, ...}
const GONE_TEXT = {private: "This video is private", removed: "This video was removed", terminated: "This channel was terminated"};
function closeArch() { AR = null; $("arch-root").innerHTML = ""; }
async function archRun(fn, ...args) {
  const retry = () => archRun(fn, ...args);
  const bulk = fn === "archive_bulk_start";
  if (!bulk) { AR = {mode: "loading"}; renderArch(); }
  const r = await call(fn, ...args);
  if (r?.need_consent) { AR = {mode: "consent", retry, never: false}; renderArch(); return; }
  if (bulk) { if (r && !r.ok) toast(r.error, true); else refreshItems(); return; }
  if (!r || !r.ok) { AR = {mode: "error", msg: r?.error || "Couldn't reach the lookup service.", retry}; renderArch(); return; }
  AR = {mode: "result", r, retry: () => archRun(fn, ...args, true)};
  renderArch();
  if (OV.id != null) refreshItems();
}
function openGoneSheet(url, r) {
  AR = {mode: "gone", url, r};
  renderArch();
}
function ago2(t) {
  const m = Math.max(0, Math.round((Date.now() / 1000 - t) / 60));
  return m < 2 ? "just now" : m < 90 ? `${m} minutes ago` : m < 36 * 60 ? `${Math.round(m / 60)} hours ago` : `${Math.round(m / 1440)} days ago`;
}
function renderArch() {
  const root = $("arch-root");
  if (!AR) { root.innerHTML = ""; return; }
  const close = `<button class="btn icon-btn" data-ar="close" aria-label="Close">${ICON.x}</button>`;
  const head = (t) => `<div class="modal-head"><span class="eyebrow grow">${t}</span>${close}</div>`;
  const credit = `<span class="small muted">Nothing is downloaded. Results from <a data-ar="site" role="button" tabindex="0" style="cursor:pointer">Find YouTube Video</a> by TheTechRobo.</span>`;
  let html = "";
  if (AR.mode === "loading") {
    html = `<div class="modal ar">${head("Archived copies")}<div class="ar-body"><div class="row" style="gap:12px"><span class="spin"></span>Asking the archives…</div></div></div>`;
  } else if (AR.mode === "consent") {
    html = `<div class="modal ar" role="dialog" aria-label="Look this video up?">${head("Look this video up?")}
      <div class="ar-body">
        <div class="row" style="gap:14px;align-items:flex-start"><span style="color:var(--gold)">${ICON.archive.replace(/width="14" height="14"/, 'width="26" height="26"')}</span>
          <div class="stack" style="gap:8px"><div style="font-size:15px;font-weight:600">Search public archives for this video</div>
          <div style="color:var(--text2);font-size:12.5px;line-height:1.55">Yanky asks <b style="color:var(--text)">Find YouTube Video</b>, a free service run by TheTechRobo, which checks archive sites such as the Internet Archive for copies of videos that were removed or made private.</div></div></div>
        <label class="ar-opt"><input type="checkbox" id="ar-never" ${AR.never ? "checked" : ""}><div><div style="font-size:12.5px;font-weight:600">Never ask again, look up straight away</div><div class="small muted" style="margin-top:2px">Skips this screen from now on. You can switch it back in Settings → Downloads.</div></div></label>
        <div class="stack" style="gap:8px;background:#22252B;border-radius:8px;padding:12px 14px;font-size:12.5px;color:var(--text2)">
          <div><b style="color:var(--text)">Sent:</b> the video ID only</div>
          <div><b style="color:var(--text)">Not sent:</b> your downloads, folder names, cookies or account</div>
          <div class="muted">The service sees your IP address, like any website you visit.</div></div>
        <div class="small muted">This only looks. Nothing is downloaded, and Yanky never does this on its own.</div>
      </div>
      <div class="modal-foot" style="justify-content:flex-end"><button class="btn big" data-ar="close">Cancel</button><button class="btn big primary" data-ar="consent">Look it up</button></div></div>`;
  } else if (AR.mode === "error") {
    html = `<div class="modal ar">${head("Archived copies")}<div class="ar-body"><div class="row" style="gap:12px;align-items:flex-start;color:var(--bad-text)">${ICON.warn}
      <div class="stack" style="gap:6px"><div style="font-size:14px;font-weight:600;color:var(--text)">Couldn't look it up</div><div style="color:var(--text2);font-size:12.5px;line-height:1.55">${esc(AR.msg)} Nothing was changed.</div></div></div></div>
      <div class="modal-foot" style="justify-content:flex-end"><button class="btn big" data-ar="close">Close</button>${AR.retry ? `<button class="btn big primary" data-ar="retry">Try again</button>` : ""}</div></div>`;
  } else if (AR.mode === "gone") {
    const t = GONE_TEXT[AR.r.gone] || "This video is gone";
    html = `<div class="modal ar" role="dialog" aria-label="Video unavailable">${head("Review before download")}
      <div class="ar-body"><div class="row" style="gap:14px;align-items:flex-start"><div class="rv-thumb" style="display:flex;align-items:center;justify-content:center;border:1px solid var(--bad-line);background:var(--bad-bg);color:var(--bad-text)">${ICON.warn}</div>
        <div class="stack" style="gap:5px;min-width:0"><div style="font-size:15px;font-weight:600">${esc(t)}</div><div class="small muted ellipsis">${esc(AR.url)}</div>
        <div style="color:var(--text2);font-size:12.5px;line-height:1.5;margin-top:2px">YouTube says it can't be played or downloaded. It may have been made private or removed.</div></div></div></div>
      <div class="modal-foot" style="justify-content:flex-end"><button class="btn big" data-ar="close">Close</button><button class="find" style="height:36px;padding:0 16px;font-size:13px" data-ar="gonelookup">${ICON.archive}Find archived copies</button></div></div>`;
  } else if (AR.mode === "result") {
    const x = AR.r, res = x.result, svcs = res.services;
    const banner = res.state === "copy" ? `<div class="ar-found">Possibly archived: a video copy was reported on ${res.copies} ${res.copies === 1 ? "service" : "services"}</div>`
      : res.state === "info" ? `<div class="ar-found" style="background:#22252B;border-color:var(--line2);color:var(--text2)">Only page details were reported, with no video copy</div>` : "";
    const rows = svcs.map(sv => `<div class="ar-svc"><div class="grow stack" style="gap:6px;min-width:0"><div style="font-weight:600;font-size:13px">${esc(sv.name)}</div>
        <div class="row wrap" style="gap:6px">${sv.tags.map(t => `<span class="ar-tag ${t === "Video copy" ? "g" : t === "Comments" ? "b" : ""}">${esc(t)}</span>`).join("")}</div>
        ${sv.note ? `<div class="small muted">${esc(sv.note)}</div>` : ""}
        ${sv.links.slice(1).map(l => `<div class="small"><a data-ar="open" data-u="${esc(l.url)}" role="button" tabindex="0" style="cursor:pointer">${esc(l.title || l.url)}</a></div>`).join("")}</div>
        <div class="stack" style="gap:8px;align-items:flex-end">${sv.updated ? `<span class="small muted">${esc(sv.updated)}</span>` : ""}
          ${sv.links[0] ? `<div class="row" style="gap:6px"><button class="find" data-ar="open" data-u="${esc(sv.links[0].url)}">Open${ICON.ext}</button><button class="btn icon-btn" style="height:26px;width:26px" data-ar="copy" data-u="${esc(sv.links[0].url)}" aria-label="Copy link" title="Copy link">${ICON.copy}</button></div>` : ""}</div></div>`).join("");
    const none = res.nothing + res.errors;
    const foot = none ? `<div class="ar-svc"><div class="grow stack" style="gap:4px"><div class="row wrap" style="gap:6px"><span style="font-weight:600;font-size:13px">${svcs.length ? "Other services" : "Services checked"} (${none})</span><span class="ar-tag">Nothing found</span></div>${res.errors ? `<div class="small muted">${res.errors} couldn't be checked.</div>` : ""}</div></div>` : "";
    const wide = svcs.length > 0;
    html = `<div class="modal ar ${wide ? "wide" : ""}" role="dialog" aria-label="Archived copies">${head("Archived copies")}
      <div class="ar-body"><div class="stack" style="gap:4px"><div style="font-size:15px;font-weight:600">${esc(x.label)}</div>
        <div class="small muted">${x.kind ? `YouTube said: <span style="color:var(--bad-text)">${esc((GONE_TEXT[x.kind] || "Unavailable").replace("This ", "").replace(/^./, c => c.toUpperCase()))}</span> · ` : ""}<span style="font-family:var(--mono)">${esc(res.id)}</span> · checked ${esc(ago2(x.checked_at))}</div></div>
        ${banner}
        ${svcs.length || none ? `<div class="ar-box">${rows}${foot}</div>` : ""}
        ${!svcs.length ? `<div class="small" style="color:var(--text2);line-height:1.55">That doesn't prove no copy exists: archives are incomplete, and private or very new videos are often missed.</div>` : ""}
        <div class="ar-note"><span style="color:var(--gold)">${ICON.warn}</span><div class="stack" style="gap:6px"><div style="font-weight:600;color:var(--gold-hi);font-size:13px">Check before you trust a copy</div>
          <div>A video can vanish because its channel was <b style="color:var(--text)">hijacked or renamed</b>, not only because the owner deleted it, and a copy can be of a different upload.</div>
          <div>Anyone can archive anything. Yanky can't confirm a copy is the original, so look at the title, channel and date first.</div></div></div></div>
      <div class="modal-foot">${credit}<div class="grow"></div><a data-ar="again" role="button" tabindex="0" class="small" style="cursor:pointer;white-space:nowrap">Check again</a><button class="btn big primary" data-ar="close">Done</button></div></div>`;
  }
  const wasEmpty = !root.firstElementChild;
  root.innerHTML = `<div class="backdrop" style="z-index:30">${html}</div>`;
  enterOnce(root, wasEmpty);
  root.onclick = async (e) => {
    const t = e.target.closest("[data-ar]"); if (!t) { if (e.target.classList.contains("backdrop") && AR?.mode !== "loading") closeArch(); return; }
    const d = t.dataset;
    if (d.ar === "close") closeArch();
    else if (d.ar === "consent") {
      const never = !!$("ar-never")?.checked, retry = AR.retry;
      const r = await call("archive_consent", never);
      if (r?.settings) S.settings = r.settings;
      retry ? retry() : closeArch();
    }
    else if (d.ar === "retry" || d.ar === "again") AR.retry?.();
    else if (d.ar === "gonelookup") archRun("find_archived_url", AR.url);
    else if (d.ar === "open") { const r = await call("archive_open", d.u); if (r && !r.ok) toast(r.error, true); }
    else if (d.ar === "copy") { const r = await call("archive_copy", d.u); if (r?.ok) toast("Link copied"); }
    else if (d.ar === "site") call("archive_site");
  };
  root.onchange = (e) => { if (e.target.id === "ar-never" && AR) AR.never = e.target.checked; };
}

async function openReview(url, again = false) {
  const btn = $("add-btn"), label = btn.textContent;
  btn.disabled = true; btn.textContent = "Looking…";
  const r = await call("preview_url", url);
  btn.disabled = false; btn.textContent = label;
  if (!r) return "Couldn't look that link up.";
  if (!r.ok && r.gone && archOn()) { openGoneSheet(url, r); return ""; }
  if (!r.ok && r.page) { openGrab(url, "notmedia"); return ""; }
  if (!r.ok) return r.error;
  const ss = S.session, st = S.settings;
  const rv = S.review = {info: r, mode: ss.audio_only ? "audio" : "video", quality: ss.quality,
    aformat: st.audio_format, aquality: st.audio_quality, thumb: st.embed_thumbnail, filter: "", sel: new Set(), again};
  if (r.kind === "playlist") r.entries.forEach(e => { if (!e[3]) rv.sel.add(e[0]); });
  else rv.quality = nearestOffered(r.heights, ss.quality);
  renderReview();
  return "";
}
function offered(h, q) { if (q === "Best") return true; const n = parseInt(q); return h.some(x => x >= n * 0.7 && x <= n); }
function nearestOffered(heights, q) {
  if (q === "Best" || !heights.length) return q;
  if (offered(heights, q)) return q;
  const n = parseInt(q), below = heights.filter(x => x <= n), pick = below.length ? Math.max(...below) : Math.min(...heights);
  const hit = S.state.qualities.find(x => x !== "Best" && Math.abs(parseInt(x) - pick) < pick * 0.3 && offered(heights, x));
  return hit || "Best";
}
const fmtDur = (sec) => { sec = Math.round(sec || 0); const h = Math.floor(sec / 3600), m = Math.floor(sec % 3600 / 60), s = sec % 60;
  return h ? `${h}:${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}` : `${m}:${String(s).padStart(2, "0")}`; };
const fmtLong = (sec) => { const h = Math.floor(sec / 3600), m = Math.round(sec % 3600 / 60); return h ? `${h} h ${m} min` : `${m} min`; };
const fmtMB = (b) => b >= 1e9 ? (b / 1e9).toFixed(1) + " GB" : Math.round(b / 1e6) + " MB";
function closeReview() { S.review = null; $("review-root").innerHTML = ""; }
function renderReview() {
  const rv = S.review, root = $("review-root");
  if (!rv) { root.innerHTML = ""; return; }
  const r = rv.info, st = S.state, s = S.settings, pl = r.kind === "playlist", audio = rv.mode === "audio";
  const locked = s.always_max || s.always_preferred;
  const prevList = root.querySelector(".rv-list")?.scrollTop || 0, hadFilter = document.activeElement?.id === "rv-q";
  const q = rv.filter.toLowerCase();
  const rows = pl ? r.entries.filter(e => !q || e[1].toLowerCase().includes(q)) : [];
  const haveCnt = pl ? r.entries.filter(e => e[3]).length : 0;
  const selCount = rv.sel.size, selDur = pl ? r.entries.filter(e => rv.sel.has(e[0])).reduce((a, e) => a + (e[2] || 0), 0) : 0;
  let head;
  if (pl) head = `<div><div style="font-size:15px;font-weight:600">${esc(r.title)}</div><div class="small muted" style="margin-top:3px">Playlist · ${r.count} videos${r.total_duration ? " · " + fmtLong(r.total_duration) : ""}</div></div>`;
  else head = `<div class="row" style="gap:14px;align-items:flex-start">${r.thumb ? `<img class="rv-thumb" src="${esc(r.thumb)}" alt="" referrerpolicy="no-referrer">` : `<div class="rv-thumb"></div>`}
      <div style="min-width:0"><div style="font-size:15px;font-weight:600;line-height:1.3">${esc(r.title)}</div>
      <div class="small muted row wrap" style="margin-top:6px;gap:6px">${host(r.url) ? chip("site", host(r.url)) : ""}<span>${esc([r.uploader, r.duration ? fmtDur(r.duration) : ""].filter(Boolean).join(" · "))}</span></div></div></div>`;
  const list = pl ? `<div class="row small" style="gap:10px"><span style="color:var(--gold-hi);font-weight:600">${selCount} of ${r.count} selected</span>${selDur ? `<span class="muted">${fmtLong(selDur)}</span>` : ""}${haveCnt ? `<span class="muted">· ${haveCnt} already in your folder, left unticked</span>` : ""}
      <div class="grow"></div><a data-rv="all" role="button" tabindex="0" style="cursor:pointer">All</a><a data-rv="none" role="button" tabindex="0" style="cursor:pointer">None</a><a data-rv="invert" role="button" tabindex="0" style="cursor:pointer">Invert</a>
      <input id="rv-q" class="input" style="height:28px;width:130px;font-size:12px" placeholder="Filter…" value="${esc(rv.filter)}" autocomplete="off" spellcheck="false"></div>
    <div class="rv-list">${rows.map(e => `<label class="rv-row ${rv.sel.has(e[0]) ? "" : "off"}"><input type="checkbox" data-rvi="${e[0]}" ${rv.sel.has(e[0]) ? "checked" : ""}><span class="n">${String(e[0]).padStart(2, "0")}</span><span class="t" title="${esc(e[1])}">${esc(e[1])}</span>${e[3] ? `<span class="have-chip">In folder</span>` : ""}<span class="d">${e[2] ? fmtDur(e[2]) : ""}</span></label>`).join("") || `<div class="ov-empty">No items match.</div>`}</div>` : "";
  const hs = r.heights || [];
  let opts = `<div class="seg" role="group" aria-label="Download as" style="align-self:flex-start"><button data-rvmode="video" class="${audio ? "" : "on"}">${ICON.film}Video</button><button data-rvmode="audio" class="${audio ? "on" : ""}">${ICON.music}Audio</button></div>`;
  if (!audio) {
    opts += `<div class="row wrap" style="gap:6px" role="group" aria-label="Quality">${st.qualities.map(x => {
        const na = !pl && !offered(hs, x);
        return `<button class="pill ${rv.quality === x ? "on" : ""} ${na ? "na" : ""}" data-rvq="${x}" ${locked || na ? "disabled" : ""} ${na ? `title="Not offered by this video"` : ""}>${x}</button>`; }).join("")}</div>
      ${!pl && hs.length ? `<div class="small muted">Offered: ${hs.map(h => h + "p").join(", ")}</div>` : ""}
      ${locked ? `<div class="small muted">Override: ${s.always_max ? "always max" : "always " + esc(s.preferred_quality)} (Settings → Quality override).</div>` : ""}`;
  } else {
    const conv = rv.aformat !== "original";
    opts += `<div class="row wrap" style="gap:6px">${st.audio_formats.map(([k, l]) => `<button class="pill ${rv.aformat === k ? "on" : ""}" data-rvaf="${k}">${l}</button>`).join("")}</div>
      ${conv ? `<div class="row wrap" style="gap:6px">${st.audio_qualities.map(x => `<button class="pill ${rv.aquality === x ? "on" : ""}" data-rvaq="${x}">${x === "auto" ? "Auto" : x + "k"}</button>`).join("")}</div>` : ""}
      <label class="check"><input type="checkbox" id="rv-thumb" ${rv.thumb ? "checked" : ""}>Embed thumbnail</label>`;
  }
  const est = !pl && !audio && r.sizes ? r.sizes[String(hs.find(h => rv.quality === "Best" ? true : h >= parseInt(rv.quality) * 0.7 && h <= parseInt(rv.quality)))] : 0;
  const hv = !pl ? r.have : null;
  const hvSame = hv && (audio ? hv.audio && (rv.aformat === "original" || !hv.fmt || hv.fmt === rv.aformat)
                              : !hv.audio && (rv.quality === "Best" || !hv.height || parseInt(rv.quality) === hv.height));
  const hvBox = !hv ? "" : hvSame
    ? `<div class="have-box"><b>Already in your folder</b><span class="small muted ellipsis" title="${esc(hv.name)}">${esc(hv.name)} · saved ${new Date(hv.at * 1000).toLocaleDateString(undefined, {day: "numeric", month: "short"})}</span><div class="row" style="gap:8px"><button class="btn" data-rv="reveal">Show in folder</button><span class="small muted">Pick another quality or format to get a different copy.</span></div></div>`
    : `<div class="have-box other"><b>Also in your folder as ${esc(hv.label)}</b><span class="small muted">This one would be a separate file.</span></div>`;
  const can = pl ? selCount > 0 : !hvSame;
  const wasEmpty = !root.firstElementChild;
  root.innerHTML = `<div class="backdrop"><div class="modal rv ${pl ? "wide" : ""}" role="dialog" aria-label="Review before download">
    <div class="modal-head"><span class="eyebrow grow">Review before download</span><button class="btn icon-btn" data-rv="close" aria-label="Close">${ICON.x}</button></div>
    <div class="rv-body">${head}${hvBox}${list}<div class="stack" style="gap:10px">${opts}</div>
      <div class="row small" style="background:var(--card);padding:9px 12px;border-radius:8px;color:var(--text2);gap:10px">${ICON.folder}<span class="grow ellipsis">${esc(s.download_dir)}${pl && s.playlist_folders && r.folder ? esc((/\\/.test(s.download_dir) ? "\\" : "/") + r.folder) : ""}</span>${est ? `<span class="muted">≈ ${fmtMB(est)}</span>` : ""}</div></div>
    <div class="modal-foot"><a data-rv="never" role="button" tabindex="0" class="small muted" style="cursor:pointer;text-decoration:underline">Don't ask again</a><div class="grow"></div>
      <button class="btn big" data-rv="close">Cancel</button><button class="btn big" data-rv="hold" ${can ? "" : "disabled"}>Add to queue</button><button class="btn big primary" data-rv="go" ${can ? "" : "disabled"}>${pl ? `Download ${selCount}` : "Download"}</button></div>
  </div></div>`;
  enterOnce(root, wasEmpty);
  const nl = root.querySelector(".rv-list"); if (nl) nl.scrollTop = prevList;
  if (hadFilter) { const f = $("rv-q"); f.focus(); f.setSelectionRange(f.value.length, f.value.length); }
  root.onclick = async (e) => {
    const t = e.target.closest("[data-rv],[data-rvmode],[data-rvq],[data-rvaf],[data-rvaq]"); if (!t) return;
    const d = t.dataset;
    if (d.rvmode) { rv.mode = d.rvmode; renderReview(); }
    else if (d.rvq) { rv.quality = d.rvq; renderReview(); }
    else if (d.rvaf) { rv.aformat = d.rvaf; renderReview(); }
    else if (d.rvaq) { rv.aquality = d.rvaq; renderReview(); }
    else if (d.rv === "close") closeReview();
    else if (d.rv === "reveal") { const x = await call("reveal_saved", r.url); if (x && !x.ok) toast(x.error, true); }
    else if (d.rv === "all") { r.entries.forEach(x => rv.sel.add(x[0])); renderReview(); }
    else if (d.rv === "none") { rv.sel.clear(); renderReview(); }
    else if (d.rv === "invert") { r.entries.forEach(x => rv.sel.has(x[0]) ? rv.sel.delete(x[0]) : rv.sel.add(x[0])); renderReview(); }
    else if (d.rv === "never") { const x = await call("set_setting", "paste_flow", "now"); if (x?.ok) { S.settings = x.settings; syncAddBtn(); toast("Links will download right away. Change this in Settings → Downloads."); } }
    else if (d.rv === "go") await confirmReview();
    else if (d.rv === "hold") await confirmReview(true);
  };
  root.onchange = (e) => {
    const i = e.target.dataset?.rvi;
    if (i) { e.target.checked ? rv.sel.add(+i) : rv.sel.delete(+i); renderReview(); }
    else if (e.target.id === "rv-thumb") rv.thumb = e.target.checked;
  };
  root.oninput = (e) => { if (e.target.id === "rv-q") { rv.filter = e.target.value; renderReview(); } };
}
async function confirmReview(hold = false) {
  const rv = S.review, r = rv.info, pl = r.kind === "playlist";
  const opts = {audio_only: rv.mode === "audio", quality: rv.quality, audio_format: rv.aformat, audio_quality: rv.aquality,
    embed_thumbnail: rv.thumb, playlist: pl};
  if (rv.again) opts.again = true;
  if (pl) opts.skip = r.entries.map(e => e[0]).filter(i => !rv.sel.has(i));
  if (hold) { opts.hold = true; opts.title = r.title; }
  const res = await call("add_url", r.url, opts);
  if (res && !res.ok) { toast(res.error, true); return; }
  closeReview();
  if (res?.subs_intro) maybeSubsIntro();
  if ($("url").value.trim() === r.url) $("url").value = "";
  hideClip(r.url);
}
function syncAddBtn() { const b = $("add-btn"); if (b && !b.disabled) b.textContent = reviewFlow() ? "Review" : "Add"; }

function showUrlError(msg) { const e = $("url-error"); e.textContent = msg; e.classList.remove("hidden"); }

async function checkClipboard() {
  if (!api || S.modal || $("url").value.trim() || S.settings?.clip_watch) return;
  const u = await call("clipboard_url");
  if (!u || S.clipDismissed.has(u)) return;
  $("clip").dataset.url = u;
  $("clip-text").textContent = "From clipboard: " + u.replace(/^https?:\/\/(www\.)?/, "");
  $("clip-add").textContent = "Add it";
  $("clip").classList.remove("hidden");
}

/* Clipboard watcher (off by default): links you copy gather in the note; Review opens the Add links sheet. */
const CW = {last: "", links: new Map()};
async function watchClipboard() {
  try {
    if (api && S.settings?.clip_watch && !IN && !S.review) {
      const r = await call("clip_links");
      const links = r?.links || [], sig = links.map(l => l.url).join("\n");
      if (sig !== CW.last) {
        CW.last = sig;
        links.forEach(l => CW.links.set(l.url, l.known));
        renderClipNote();
      }
    } else if (!S.settings?.clip_watch && CW.links.size) { CW.links.clear(); renderClipNote(); }
  } catch (e) { /* the next tick tries again */ }
  setTimeout(watchClipboard, document.hidden ? 3000 : 1500);
}
function renderClipNote() {
  const n = CW.links.size, el = $("clip");
  if (!S.settings?.clip_watch || !n) { if (el.dataset.watch) { el.classList.add("hidden"); el.dataset.watch = ""; } return; }
  const unk = [...CW.links.values()].filter(k => k === false).length;
  el.dataset.watch = "1";
  el.dataset.url = n === 1 ? [...CW.links.keys()][0] : "";
  $("clip-text").textContent = n === 1 ? "From clipboard: " + [...CW.links.keys()][0].replace(/^https?:\/\/(www\.)?/, "")
    : `${n} links copied${unk ? ` · ${unk} not recognised` : ""}`;
  $("clip-add").textContent = n === 1 ? "Add it" : "Review";
  el.classList.remove("hidden");
}
async function clipNoteAction() {
  const el = $("clip");
  if (!el.dataset.watch) { const u = el.dataset.url; hideClip(u); const err = await addUrls([u]); if (err) toast(err, true); return; }
  const urls = [...CW.links.keys()];
  clearClipNote();
  if (urls.length === 1) { const err = await addUrls(urls); if (err) toast(err, true); }
  else { const err = await openIntake(urls, "your clipboard"); if (err) toast(err, true); }
}
function clearClipNote() { CW.links.clear(); $("clip").dataset.watch = ""; $("clip").classList.add("hidden"); }
function hideClip(u) { if (u) S.clipDismissed.add(u); $("clip").classList.add("hidden"); }

