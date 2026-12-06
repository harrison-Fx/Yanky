/* ------------------------------------------------------------------ */
/* Library: what Yanky has saved, with small thumbnails.               */
/* "Remove from list" only forgets the row. Files are never deleted.   */
/* ------------------------------------------------------------------ */
const LIB_PAGE = 120;       // rows drawn at a time
let LB = null;

/* chips shared with the queue cards and the Review sheet */
const fmtBytes = (b) => !b ? "" : b >= 1e9 ? (b / 1e9).toFixed(1) + " GB" : b >= 1e6 ? (b >= 1e8 ? Math.round(b / 1e6) : (b / 1e6).toFixed(1)) + " MB" : Math.max(1, Math.round(b / 1e3)) + " KB";
const chip = (cls, text, icon = "") => `<span class="ch ${cls}">${icon}${esc(text)}</span>`;
function chipsHtml(c, small = false) {
  const out = [c.site && chip("site", c.site), c.q && chip("q", c.q),
    c.fmt && chip(c.audio ? "aud" : "vid", c.fmt, c.audio ? ICON.music : ICON.film), c.size && chip("sz", c.size)].filter(Boolean).join("");
  return small ? out.replace(/class="ch /g, 'class="ch sm ') : out;
}

const libSize = () => window.innerWidth <= 760 ? "default" : (LB?.size || "default");

async function openLibrary() {
  if (!api || LB) return;
  const r = await call("library_list");
  if (!r?.ok) { toast("Couldn't open the Library.", true); return; }
  LB = {rows: r.rows, missing: r.missing, size: S.settings.library_size || r.size || "default", info: r.thumbs || {count: 0, bytes: 0},
    q: "", kind: "all", site: "", sort: "new", limit: LIB_PAGE, menu: null, thumbs: {}, asked: new Set(), loading: false, confirmClear: false};
  renderLibrary();
}
function closeLibrary() { LB = null; $("lib-root").innerHTML = ""; }

function libFiltered() {
  const q = LB.q.trim().toLowerCase();
  let rows = LB.rows.filter(r => (LB.kind === "all" || (LB.kind === "audio") === r.audio) && (!LB.site || r.site === LB.site) &&
    (!q || r.title.toLowerCase().includes(q) || r.site.includes(q) || r.name.toLowerCase().includes(q)));
  const by = {old: (a, b) => a.at - b.at, big: (a, b) => b.size - a.size, name: (a, b) => a.title.localeCompare(b.title)}[LB.sort];
  if (by) rows = rows.slice().sort(by);
  return rows;
}
function dayLabel(ts) {
  const d = new Date(ts * 1000), n = new Date();
  const diff = Math.round((new Date(n.getFullYear(), n.getMonth(), n.getDate()) - new Date(d.getFullYear(), d.getMonth(), d.getDate())) / 864e5);
  if (diff <= 0) return "Today";
  if (diff === 1) return "Yesterday";
  if (diff < 7) return d.toLocaleDateString(undefined, {weekday: "long"});
  return d.toLocaleDateString(undefined, {day: "numeric", month: "short", year: d.getFullYear() === n.getFullYear() ? undefined : "numeric"});
}
const libTime = (ts) => new Date(ts * 1000).toLocaleTimeString(undefined, {hour: "numeric", minute: "2-digit"});

function libRow(r, size) {
  const chips = chipsHtml({site: r.site, q: r.q, fmt: r.fmt, audio: r.audio, size: r.here ? fmtBytes(r.size) : ""}, size === "compact") + (r.here ? "" : chip("bad", "File not found"));
  const th = `<div class="lb-th" data-k="${esc(r.key)}">${LB.thumbs[r.key] ? `<img src="${LB.thumbs[r.key]}" alt="">` : (r.audio ? ICON.music : ICON.film)}</div>`;
  const more = `<button class="btn icon-btn" data-lb="menu" data-k="${esc(r.key)}" aria-label="More" title="More">${ICON.more}</button>`;
  const act = !r.here ? `<button class="btn" data-lb="forget" data-k="${esc(r.key)}">Forget</button>`
    : size === "comfy" ? `<button class="btn" data-lb="open" data-k="${esc(r.key)}">Open</button><button class="btn lb-wide" data-lb="show" data-k="${esc(r.key)}">Show in folder</button>${more}`
    : `<span class="lb-hov row" style="gap:6px"><button class="btn" data-lb="open" data-k="${esc(r.key)}">Open</button><button class="btn icon-btn lb-wide" data-lb="show" data-k="${esc(r.key)}" aria-label="Show in folder" title="Show in folder">${ICON.folder}</button></span>${more}`;
  const main = size === "compact"
    ? `<div class="lb-main"><span class="lb-t" title="${esc(r.title)}">${esc(r.title)}</span><div class="chips">${chips}</div></div>`
    : `<div class="lb-main"><span class="lb-t" title="${esc(r.title)}">${esc(r.title)}</span><div class="chips">${chips}</div>${size === "comfy" ? `<span class="lb-meta">${esc(libTime(r.at))}${r.here ? "" : ""}</span>` : ""}</div>`;
  return `<div class="lb-row ${size} ${r.here ? "" : "gone"}" data-k="${esc(r.key)}">${size === "compact" || S.settings.show_thumbs === false ? "" : th}${main}<div class="lb-act">${act}</div></div>`;
}

function libListHtml() {
  const size = libSize(), rows = libFiltered();
  if (!LB.rows.length) return `<div class="lb-empty"><b>Nothing saved yet</b><span>Finished downloads show up here, so you can find them again.</span></div>`;
  if (!rows.length) return `<div class="lb-empty"><b>No matches</b><span>Nothing in the Library fits that. Try fewer words or another filter.</span></div>`;
  const shown = rows.slice(0, LB.limit);
  let html = "", day = null;
  for (const r of shown) {
    if (LB.sort === "new") { const d = dayLabel(r.at); if (d !== day) { day = d; html += `<div class="lb-day">${esc(d)}</div>`; } }
    html += libRow(r, size);
  }
  if (rows.length > shown.length) html += `<div class="lb-more"><button class="btn" data-lb="more">Show ${Math.min(LB_PAGE_N(), rows.length - shown.length)} more</button> <span class="small muted">${rows.length - shown.length} not shown</span></div>`;
  return html;
}
const LB_PAGE_N = () => LIB_PAGE;

function libFootHtml() {
  const t = LB.info, bits = [`<span>${LB.rows.length} ${LB.rows.length === 1 ? "item" : "items"}</span>`];
  bits.push(`<span>Thumbnails: ${t.bytes ? fmtBytes(t.bytes) : "none yet"}${t.count ? ` · <a data-lb="clearth" role="button" tabindex="0">Clear</a>` : ""}</span>`);
  if (LB.missing) bits.push(`<a data-lb="clean" role="button" tabindex="0">Clean up ${LB.missing} missing ${LB.missing === 1 ? "file" : "files"}</a>`);
  return bits.join("");
}

function renderLibList() {
  const list = $("lb-list"); if (!list) return;
  const top = list.scrollTop;
  list.innerHTML = libListHtml();
  list.scrollTop = top;
  $("lb-foot").innerHTML = libFootHtml();
  renderLibMenu();
  loadLibThumbs();
}

function renderLibrary() {
  const root = $("lib-root");
  if (!LB) { root.innerHTML = ""; return; }
  const wasEmpty = !root.firstElementChild;
  const sites = [...LB.rows.reduce((m, r) => (r.site && m.set(r.site, (m.get(r.site) || 0) + 1), m), new Map())].sort((a, b) => b[1] - a[1]);
  const sz = LB.size, narrow = window.innerWidth <= 760;
  root.innerHTML = `<div class="backdrop"><div class="modal lb-modal" role="dialog" aria-label="Library">
    <div class="modal-head"><div class="grow"><div style="font-size:15px;font-weight:600">Library</div><div class="small muted">What Yanky has saved. Removing a row never deletes the file.</div></div>
      <button class="btn icon-btn" data-lb="close" aria-label="Close">${ICON.x}</button></div>
    <div class="lb-bar">
      <input id="lb-q" class="input" placeholder="Search titles and sites…" value="${esc(LB.q)}" autocomplete="off" spellcheck="false" aria-label="Search the Library">
      <div class="seg sm" role="group" aria-label="Show">${[["all", "All"], ["video", "Video"], ["audio", "Audio"]].map(([k, l]) => `<button data-lbkind="${k}" class="${LB.kind === k ? "on" : ""}">${l}</button>`).join("")}</div>
      ${sites.length > 1 ? `<select id="lb-site" class="select" aria-label="Site"><option value="">All sites</option>${sites.map(([s, n]) => `<option value="${esc(s)}" ${LB.site === s ? "selected" : ""}>${esc(s)} (${n})</option>`).join("")}</select>` : ""}
      <select id="lb-sort" class="select" aria-label="Sort">${[["new", "Newest first"], ["old", "Oldest first"], ["big", "Largest first"], ["name", "Name"]].map(([k, l]) => `<option value="${k}" ${LB.sort === k ? "selected" : ""}>${l}</option>`).join("")}</select>
      <div class="grow"></div>
      ${narrow ? "" : `<div class="seg sm" role="group" aria-label="Row size">${[["compact", "Compact"], ["default", "Default"], ["comfy", "Comfy"]].map(([k, l]) => `<button data-lbsize="${k}" class="${sz === k ? "on" : ""}">${l}</button>`).join("")}</div>`}
    </div>
    <div class="lb-list" id="lb-list"></div>
    <div class="lb-foot" id="lb-foot"></div>
  </div></div><div id="lb-menu-root"></div>`;
  enterOnce(root, wasEmpty);
  $("lb-list").innerHTML = libListHtml();
  $("lb-foot").innerHTML = libFootHtml();
  const prevQ = $("lb-q");
  root.onclick = onLibClick;
  root.onchange = (e) => {
    if (e.target.id === "lb-site") LB.site = e.target.value;
    else if (e.target.id === "lb-sort") LB.sort = e.target.value;
    else return;
    LB.limit = LIB_PAGE; renderLibList();
  };
  root.oninput = (e) => { if (e.target.id === "lb-q") { LB.q = e.target.value; LB.limit = LIB_PAGE; renderLibList(); } };
  $("lb-list").onscroll = () => { if (LB.menu) { LB.menu = null; renderLibMenu(); } };
  if (prevQ && LB.q) { /* focus stays where the user left it */ }
  loadLibThumbs();
}

function renderLibMenu() {
  const box = $("lb-menu-root"); if (!box) return;
  if (!LB?.menu) { box.innerHTML = ""; return; }
  const r = LB.rows.find(x => x.key === LB.menu.key), btn = [...document.querySelectorAll('[data-lb="menu"]')].find(b => b.dataset.k === LB.menu.key);
  if (!r || !btn) { box.innerHTML = ""; LB.menu = null; return; }
  const rc = btn.getBoundingClientRect(), h = 5 * 30 + 24, below = rc.bottom + 4 + h < window.innerHeight;
  box.innerHTML = `<div class="lb-menu" style="left:${Math.max(8, rc.right - 200)}px;top:${below ? rc.bottom + 4 : rc.top - 4 - h}px" role="menu">
    ${r.here ? `<button data-lb="show" data-k="${esc(r.key)}" role="menuitem">${ICON.folder}Show in folder</button>` : ""}
    ${r.url ? `<button data-lb="again" data-k="${esc(r.key)}" role="menuitem">${ICON.dl}Download again…</button><button data-lb="copy" data-k="${esc(r.key)}" role="menuitem">${ICON.copy}Copy link</button><button data-lb="page" data-k="${esc(r.key)}" role="menuitem">${ICON.ext}Open the page</button>` : ""}<hr>
    <button data-lb="forget" data-k="${esc(r.key)}" role="menuitem" title="The file stays where it is">${ICON.x}Remove from list</button></div>`;
}

async function onLibClick(e) {
  const kind = e.target.closest("[data-lbkind]"), size = e.target.closest("[data-lbsize]"), t = e.target.closest("[data-lb]");
  if (kind) { LB.kind = kind.dataset.lbkind; LB.limit = LIB_PAGE; return renderLibrary(); }
  if (size) {
    LB.size = size.dataset.lbsize; S.settings.library_size = LB.size; call("set_setting", "library_size", LB.size);
    return renderLibrary();
  }
  if (!t) {
    if (LB.menu && !e.target.closest(".lb-menu")) { LB.menu = null; renderLibMenu(); }
    else if (e.target.classList.contains("backdrop")) closeLibrary();
    return;
  }
  const a = t.dataset.lb, key = t.dataset.k;
  if (a !== "menu" && LB.menu) { LB.menu = null; renderLibMenu(); }
  if (a === "close") return closeLibrary();
  if (a === "menu") { LB.menu = LB.menu?.key === key ? null : {key}; return renderLibMenu(); }
  if (a === "more") { LB.limit += LIB_PAGE; return renderLibList(); }
  const row = LB.rows.find(x => x.key === key);
  if (a === "open" || a === "show") {
    const r = await call(a === "open" ? "library_open" : "library_show", key);
    if (r && !r.ok) { toast(r.error, true); if (row) { row.here = false; LB.missing = LB.rows.filter(x => !x.here).length; renderLibList(); } }
  } else if (a === "copy") { const r = await call("library_copy", key); toast(r?.ok ? "Link copied" : "Couldn't copy the link.", !r?.ok); }
  else if (a === "page") { const r = await call("library_page", key); if (r && !r.ok) toast(r.error, true); }
  else if (a === "again") {
    if (!row) return;
    closeLibrary();
    const err = await openReview(row.url, true);
    if (err) toast(err, true);
  } else if (a === "forget") {
    const r = await call("library_forget", [key]);
    if (r?.ok) { LB.rows = LB.rows.filter(x => x.key !== key); LB.missing = LB.rows.filter(x => !x.here).length; renderLibrary(); }
  } else if (a === "clean") {
    const r = await call("library_clean");
    if (r?.ok) { LB.rows = LB.rows.filter(x => x.here); LB.missing = 0; renderLibrary(); toast(r.n ? `Cleaned up ${r.n} ${r.n === 1 ? "row" : "rows"}` : "Nothing to clean up"); }
  } else if (a === "clearth") {
    const r = await call("library_thumb_clear");
    if (r?.ok) { LB.info = r.thumbs; LB.thumbs = {}; LB.asked = new Set(); renderLibList(); toast("Thumbnails cleared. They come back as you scroll."); }
  }
}

/* pictures for the rows on screen: asked for in batches, patched in without redrawing */
async function loadLibThumbs() {
  if (!LB || LB.loading || libSize() === "compact") return;
  const visible = [...document.querySelectorAll("#lb-list .lb-row")].map(el => el.dataset.k);
  const byKey = new Map(LB.rows.map(r => [r.key, r]));
  const want = visible.filter(k => !(k in LB.thumbs) && !LB.asked.has(k) && byKey.get(k)?.can_thumb && byKey.get(k)?.here);
  if (!want.length) return;
  LB.loading = true;
  const mine = LB;
  try {
    for (let i = 0; i < want.length && LB === mine; i += 30) {
      const batch = want.slice(i, i + 30);
      batch.forEach(k => mine.asked.add(k));
      const r = await call("library_thumbs", batch);
      if (LB !== mine) return;
      if (r?.info) { mine.info = r.info; $("lb-foot") && ($("lb-foot").innerHTML = libFootHtml()); }
      for (const k of batch) {
        const uri = r?.thumbs?.[k] || "";
        mine.thumbs[k] = uri;
        if (!uri) { const row = byKey.get(k); if (row) row.can_thumb = false; continue; }
        document.querySelectorAll("#lb-list .lb-th").forEach(el => { if (el.dataset.k === k) el.innerHTML = `<img src="${uri}" alt="">`; });
      }
    }
  } finally { mine.loading = false; }
}

window.addEventListener("resize", () => { if (LB) { renderLibrary(); } });
