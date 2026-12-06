/* ------------------------------------------------------------------ */
/* Page media: list the video/audio a web page links to                  */
/* ------------------------------------------------------------------ */
let GR = null;   // {mode: notmedia | scanning | results | empty | error, url, ...}
function closeGrab() { GR = null; $("grab-root").innerHTML = ""; }
function openGrab(url, mode = "notmedia", msg = "") { GR = {mode, url, msg, rows: [], sel: new Set(), filter: "", checks: {}, checking: false}; renderGrab(); if (mode === "scanning") runScan(); }
async function runScan() {
  const g = GR; g.mode = "scanning"; renderGrab();
  const r = await call("scan_page", g.url);
  if (GR !== g) return;
  if (!r?.ok) { g.mode = "error"; g.msg = r?.error || "Couldn't open the page."; }
  else if (!r.rows.length) g.mode = "empty";
  else { g.mode = "results"; g.rows = r.rows; g.page = r.page; g.at = Date.now(); r.rows.forEach(x => g.sel.add(x.i)); }
  renderGrab();
}
async function runCheck() {
  const g = GR, todo = g.rows.filter(x => g.sel.has(x.i) && !g.checks[x.i]).slice(0, 10);
  if (!todo.length || g.checking) return;
  g.checking = true; todo.forEach(x => g.checks[x.i] = {s: "checking"}); renderGrab();
  for (const x of todo) {
    const r = await call("check_media", x.url, g.page || g.url);
    if (GR !== g) return;
    g.checks[x.i] = r?.status === "playable" ? {s: "ok", h: r.height, d: r.duration} : {s: "bad"};
    renderGrab();
  }
  g.checking = false; renderGrab();
}
async function grabDownload() {
  const g = GR, picks = g.rows.filter(x => g.sel.has(x.i));
  let err = "";
  for (const x of picks) {
    const r = await call("add_url", x.url, {referer: g.page || g.url, audio_only: x.type === "audio"});
    if (r && !r.ok) err = r.error;
  }
  closeGrab();
  if (err) toast(err, true);
}
function renderGrab() {
  const root = $("grab-root");
  if (!GR) { root.innerHTML = ""; return; }
  const g = GR, disp = (() => { try { const u = new URL(g.url); return u.hostname.replace(/^www\./, "") + u.pathname.replace(/\/$/, ""); } catch { return g.url; } })();
  const head = (t) => `<div class="modal-head"><span class="eyebrow grow">${t}</span><button class="btn icon-btn" data-gr="close" aria-label="Close">${ICON.x}</button></div>`;
  const icon = (svg) => `<span style="color:var(--gold)">${svg}</span>`;
  let html = "";
  if (g.mode === "notmedia") {
    html = `<div class="modal ar" role="dialog" aria-label="This link is a web page">${head("Review before download")}
      <div class="ar-body"><div class="stack" style="gap:6px"><div class="small muted ellipsis">${esc(disp)}</div><div style="font-size:15px;font-weight:600">This link is a web page, not a video</div>
        <div style="color:var(--text2);font-size:12.5px;line-height:1.55">yt-dlp can't read media from it directly. Yanky can scan the page and list the video and audio files it links to. It fetches the page once and doesn't follow any links.</div></div></div>
      <div class="modal-foot" style="justify-content:flex-end"><button class="btn big" data-gr="close">Close</button><button class="btn big primary" data-gr="scan">Scan this page</button></div></div>`;
  } else if (g.mode === "scanning") {
    html = `<div class="modal ar">${head("Media on this page")}<div class="ar-body"><div class="row" style="gap:12px"><span class="spin"></span><div class="stack" style="gap:3px"><div style="font-weight:600">Reading ${esc(disp.split("/")[0])}…</div><div class="small muted">Fetching the page once. Nothing is followed.</div></div></div></div>
      <div class="modal-foot" style="justify-content:flex-end"><button class="btn big" data-gr="close">Cancel</button></div></div>`;
  } else if (g.mode === "empty") {
    html = `<div class="modal ar">${head("Media on this page")}<div class="ar-body"><div class="stack" style="gap:6px"><div style="font-size:15px;font-weight:600">No media found</div>
      <div style="color:var(--text2);font-size:12.5px;line-height:1.55">Some pages build their media list with scripts, which Yanky doesn't run. Try opening the page in your browser and copying the video's own link instead.</div></div></div>
      <div class="modal-foot" style="justify-content:flex-end"><button class="btn big primary" data-gr="close">Done</button></div></div>`;
  } else if (g.mode === "error") {
    html = `<div class="modal ar">${head("Media on this page")}<div class="ar-body"><div class="row" style="gap:12px;align-items:flex-start;color:var(--bad-text)">${ICON.warn}<div class="stack" style="gap:6px"><div style="font-size:15px;font-weight:600;color:var(--text)">Couldn't open the page</div>
      <div style="color:var(--text2);font-size:12.5px;line-height:1.55">${esc(g.msg)} Nothing was changed.</div></div></div></div>
      <div class="modal-foot" style="justify-content:flex-end"><button class="btn big" data-gr="close">Close</button><button class="btn big primary" data-gr="scan">Try again</button></div></div>`;
  } else {
    const q = g.filter.toLowerCase(), rows = g.rows.filter(x => !q || x.name.toLowerCase().includes(q) || x.host.includes(q));
    const n = g.sel.size, checkN = g.rows.filter(x => g.sel.has(x.i) && !g.checks[x.i]).length;
    const chip = (x) => { const c = g.checks[x.i];
      if (!c) return `<span class="have-chip" style="background:none;color:var(--muted);border-color:var(--line)">Not checked</span>`;
      if (c.s === "checking") return `<span class="have-chip" style="color:var(--gold-hi);background:#2A2416;border-color:#6B5427">Checking</span>`;
      if (c.s === "bad") return `<span class="have-chip" style="color:var(--bad-text);background:none;border-color:var(--bad-line)">Can't read</span>`;
      return `<span class="have-chip" style="color:var(--good, #7FD6A0);background:none;border-color:#2F4A38">${[c.h ? c.h + "p" : "Playable", c.d ? fmtDur(c.d) : ""].filter(Boolean).join(" · ")}</span>`; };
    html = `<div class="modal rv wide" role="dialog" aria-label="Media on this page">${head("Media on this page")}
      <div class="rv-body"><div><div style="font-size:15px;font-weight:600">${g.rows.length} found on this page</div><div class="small muted ellipsis" style="margin-top:3px">${esc(disp)} · scanned ${esc(ago2(g.at / 1000))} · found in the page's HTML</div></div>
        <div class="row small" style="gap:10px"><span style="color:var(--gold-hi);font-weight:600">${n} of ${g.rows.length} selected</span><div class="grow"></div>
          <a data-gr="all" role="button" tabindex="0" style="cursor:pointer">All</a><a data-gr="none" role="button" tabindex="0" style="cursor:pointer">None</a><a data-gr="invert" role="button" tabindex="0" style="cursor:pointer">Invert</a>
          <input id="gr-q" class="input" style="height:28px;width:130px;font-size:12px" placeholder="Filter…" value="${esc(g.filter)}" autocomplete="off" spellcheck="false"></div>
        <div class="rv-list">${rows.map(x => `<label class="rv-row ${g.sel.has(x.i) ? "" : "off"}"><input type="checkbox" data-gri="${x.i}" ${g.sel.has(x.i) ? "checked" : ""}>
          <span class="have-chip" style="min-width:42px;text-align:center">${x.type === "audio" ? "AUDIO" : "VIDEO"}</span><span class="t" title="${esc(x.url)}">${esc(x.name)}</span><span class="small muted ellipsis" style="max-width:150px">${esc(x.host)}</span>${chip(x)}</label>`).join("") || `<div class="ov-empty">Nothing matches.</div>`}</div>
        <div class="small muted">Rows are checked only when you ask. You can download without checking: anything that fails shows up in the queue.</div></div>
      <div class="modal-foot"><button class="btn big" data-gr="check" ${checkN && !g.checking ? "" : "disabled"}>Check selected (${Math.min(checkN, 10)})</button><div class="grow"></div>
        <button class="btn big" data-gr="close">Cancel</button><button class="btn big primary" data-gr="go" ${n ? "" : "disabled"}>Download ${n}</button></div></div>`;
  }
  const prev = root.querySelector(".rv-list")?.scrollTop || 0, hadF = document.activeElement?.id === "gr-q";
  const wasEmpty = !root.firstElementChild;
  root.innerHTML = `<div class="backdrop" style="z-index:30">${html}</div>`;
  enterOnce(root, wasEmpty);
  const nl = root.querySelector(".rv-list"); if (nl) nl.scrollTop = prev;
  if (hadF) { const f = $("gr-q"); f.focus(); f.setSelectionRange(f.value.length, f.value.length); }
  root.onclick = (e) => {
    const t = e.target.closest("[data-gr]"); if (!t) { if (e.target.classList.contains("backdrop") && g.mode !== "scanning") closeGrab(); return; }
    const d = t.dataset.gr;
    if (d === "close") closeGrab(); else if (d === "scan") runScan(); else if (d === "go") grabDownload(); else if (d === "check") runCheck();
    else if (d === "all") { g.rows.forEach(x => g.sel.add(x.i)); renderGrab(); }
    else if (d === "none") { g.sel.clear(); renderGrab(); }
    else if (d === "invert") { g.rows.forEach(x => g.sel.has(x.i) ? g.sel.delete(x.i) : g.sel.add(x.i)); renderGrab(); }
  };
  root.onchange = (e) => { const i = e.target.dataset?.gri; if (i) { e.target.checked ? g.sel.add(+i) : g.sel.delete(+i); renderGrab(); } };
  root.oninput = (e) => { if (e.target.id === "gr-q") { g.filter = e.target.value; renderGrab(); } };
}

