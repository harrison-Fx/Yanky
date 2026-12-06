/* ------------------------------------------------------------------ */
/* Add links: several links at once, pasted, dragged in, or a .txt file */
/* Nothing starts until you have looked them over and pressed Add.      */
/* ------------------------------------------------------------------ */
const INTAKE_SHOW = 6;     // rows shown per group before "Show N more"
let IN = null;

const linksFromText = (text) => (String(text || "").match(/https?:\/\/[^\s<>"'`]+/gi) || []).map(u => u.replace(/[),.;]+$/, ""));
const linesFromFile = (text) => String(text || "").split(/\r?\n/).map(l => l.trim()).filter(l => l && !l.startsWith("#"));
function batchName(src) {
  const stem = /\.txt$/i.test(src || "") ? src.replace(/\.txt$/i, "") : "";
  return stem || "Batch " + new Date().toLocaleDateString("en-GB", {day: "numeric", month: "short"});
}

async function openIntake(items, src) {
  if (!api) return "";
  const r = await call("intake_check", items);
  if (!r?.ok) return "Couldn't look those links over.";
  const ss = S.session, st = S.settings;
  const rows = r.rows.map((x, i) => ({...x, line: i + 1, on: !x.bad && !x.dup && !x.have}));
  const valid = rows.filter(x => !x.bad).length;
  IN = {rows, src: src || "your links", truncated: r.truncated, mode: ss.audio_only ? "audio" : "video", quality: ss.quality,
    aformat: st.audio_format, aquality: st.audio_quality, thumb: st.embed_thumbnail, folder: valid >= 4, fname: batchName(src),
    start: false, filter: "", closed: new Set(), more: new Set(), busy: false};
  const groups = intakeGroups();
  if (rows.length > 30 && groups.length > 1) groups.slice(1).forEach(g => IN.closed.add(g.name));
  renderIntake();
  return "";
}
function closeIntake() { IN = null; $("intake-root").innerHTML = ""; }

function intakeGroups() {
  const q = IN.filter.trim().toLowerCase(), map = new Map(), bad = [];
  IN.rows.forEach(r => {
    if (q && !r.url.toLowerCase().includes(q)) return;
    if (r.bad) { bad.push(r); return; }
    if (!map.has(r.host)) map.set(r.host, []);
    map.get(r.host).push(r);
  });
  const out = [...map].map(([name, rows]) => ({name, rows}));
  if (bad.length) out.push({name: "Needs attention", rows: bad, attention: true});
  return out;
}

function intakeTag(r) {
  if (r.bad) return `<span class="in-tag bad">Not a link</span>`;
  return (r.playlist ? `<span class="in-tag pl">Playlist</span>` : "") +
    (r.dup ? `<span class="in-tag">Same as link ${r.dup}</span>` : "") +
    (r.have ? `<span class="in-tag ok">Already in your folder</span>` : "") +
    (r.known === false ? `<span class="in-tag" title="yt-dlp has no site-specific support for this address. It may still work.">Not recognised</span>` : "");
}

function renderIntake() {
  const root = $("intake-root");
  if (!IN) { root.innerHTML = ""; return; }
  const s = S.settings, st = S.state, audio = IN.mode === "audio", locked = s.always_max || s.always_preferred;
  const prevList = root.querySelector(".rv-list")?.scrollTop || 0, hadFilter = document.activeElement?.id === "in-q";
  const hadName = document.activeElement?.id === "in-fname";
  const picked = IN.rows.filter(r => r.on), n = picked.length, total = IN.rows.length;
  const dups = IN.rows.filter(r => r.dup).length, haves = IN.rows.filter(r => r.have && r.on).length;
  const pls = picked.filter(r => r.playlist).length;
  const groups = intakeGroups(), filtering = !!IN.filter.trim();
  const list = groups.map(g => {
    const closed = IN.closed.has(g.name) && !filtering;
    const sel = g.rows.filter(r => r.on).length, can = g.rows.filter(r => !r.bad).length;
    const pl = g.rows.filter(r => r.playlist).length;
    const shown = closed ? [] : (IN.more.has(g.name) || filtering ? g.rows : g.rows.slice(0, INTAKE_SHOW));
    const hidden = closed ? 0 : g.rows.length - shown.length;
    return `<div class="in-grp"><button class="in-chev" data-in="fold" data-g="${esc(g.name)}" aria-expanded="${!closed}" aria-label="${closed ? "Show" : "Hide"} ${esc(g.name)}">${closed ? "▸" : "▾"}</button>
      ${g.attention ? "" : `<input type="checkbox" data-ing="${esc(g.name)}" ${sel === can && can ? "checked" : ""} ${sel && sel < can ? 'data-part="1"' : ""} aria-label="Select all from ${esc(g.name)}">`}
      <b>${esc(g.name)}</b><span class="muted small">${g.rows.length} ${g.rows.length === 1 ? "link" : "links"}${pl ? ` · ${pl} ${pl === 1 ? "playlist" : "playlists"}` : ""}</span></div>` +
      shown.map(r => `<label class="rv-row in-row ${r.on ? "" : "off"}"><input type="checkbox" data-inr="${r.line}" ${r.on ? "checked" : ""} ${r.bad ? "disabled" : ""} aria-label="Include link ${r.line}">
        <span class="t mono" title="${esc(r.url)}">${esc(r.url)}</span>${intakeTag(r)}</label>`).join("") +
      (hidden ? `<div class="in-more"><a data-in="more" data-g="${esc(g.name)}" role="button" tabindex="0">Show ${hidden} more</a></div>` : "");
  }).join("") || `<div class="in-empty small muted">No links match "${esc(IN.filter)}".</div>`;
  let opts = `<div class="seg" role="group" aria-label="Download as" style="align-self:flex-start"><button data-inmode="video" class="${audio ? "" : "on"}">${ICON.film}Video</button><button data-inmode="audio" class="${audio ? "on" : ""}">${ICON.music}Audio</button></div>`;
  if (!audio) opts += `<div class="row wrap" style="gap:6px" role="group" aria-label="Quality">${st.qualities.map(x => `<button class="pill ${IN.quality === x ? "on" : ""}" data-inq="${x}" ${locked ? "disabled" : ""}>${x}</button>`).join("")}</div>` +
    (locked ? `<div class="small muted">Override: ${s.always_max ? "always max" : "always " + esc(s.preferred_quality)} (Settings → Quality override).</div>` : "");
  else {
    opts += `<div class="row wrap" style="gap:6px">${st.audio_formats.map(([k, l]) => `<button class="pill ${IN.aformat === k ? "on" : ""}" data-inaf="${k}">${l}</button>`).join("")}</div>`;
    if (IN.aformat !== "original") opts += `<div class="row wrap" style="gap:6px">${st.audio_qualities.map(x => `<button class="pill ${IN.aquality === x ? "on" : ""}" data-inaq="${x}">${x === "auto" ? "Auto" : x + "k"}</button>`).join("")}</div>`;
    opts += `<label class="check"><input type="checkbox" id="in-thumb" ${IN.thumb ? "checked" : ""}>Embed thumbnail</label>`;
  }
  const wasEmpty = !root.firstElementChild;
  root.innerHTML = `<div class="backdrop"><div class="modal rv wide in-modal" role="dialog" aria-label="Add links">
    <div class="modal-head"><div class="grow"><div style="font-size:15px;font-weight:600">Add ${total} ${total === 1 ? "link" : "links"}</div><div class="small muted">From ${esc(IN.src)} · nothing has started${IN.truncated ? " · only the first 500 are shown" : ""}</div></div>
      <button class="btn icon-btn" data-in="close" aria-label="Close">${ICON.x}</button></div>
    <div class="rv-body">
      <div class="row small wrap" style="gap:8px"><span style="color:var(--gold-hi);font-weight:600">${n} of ${total} selected</span>
        <input id="in-q" class="input" style="height:28px;width:150px;font-size:12px" placeholder="Filter…" value="${esc(IN.filter)}" autocomplete="off" spellcheck="false">
        <div class="grow"></div>
        ${dups ? `<button class="pill" data-in="nodup">Remove duplicates (${dups})</button>` : ""}${haves ? `<button class="pill" data-in="nohave">Skip already downloaded (${haves})</button>` : ""}
        <a data-in="all" role="button" tabindex="0" style="cursor:pointer">All</a><a data-in="none" role="button" tabindex="0" style="cursor:pointer">None</a></div>
      <div class="rv-list in-list">${list}</div>
      <div class="stack in-preset" style="gap:10px"><div class="small muted">Same for all ${n}</div>${opts}
        ${pls ? `<div class="small muted">${pls} ${pls === 1 ? "playlist downloads" : "playlists download"} whole.</div>` : ""}
        <div class="row wrap" style="gap:10px"><label class="check"><input type="checkbox" id="in-folder" ${IN.folder ? "checked" : ""}>Put these in one folder</label>
          <input id="in-fname" class="input" style="height:28px;width:200px;font-size:12px" value="${esc(IN.fname)}" ${IN.folder ? "" : "disabled"} aria-label="Folder name" autocomplete="off" spellcheck="false"></div>
        <div class="row small muted" style="gap:8px">${ICON.folder}<span class="grow ellipsis">${esc(s.download_dir)}${IN.folder && IN.fname.trim() ? "\\" + esc(IN.fname.trim()) : ""}</span></div></div>
    </div>
    <div class="modal-foot"><label class="check small"><input type="checkbox" id="in-start" ${IN.start ? "checked" : ""}>Start downloading right away</label><div class="grow"></div>
      <button class="btn big" data-in="close">Cancel</button><button class="btn big primary" data-in="add" ${n && !IN.busy ? "" : "disabled"}>Add ${n} ${n === 1 ? "link" : "links"}</button></div>
  </div></div>`;
  enterOnce(root, wasEmpty);
  root.querySelectorAll("input[data-part]").forEach(c => { c.indeterminate = true; });
  const nl = root.querySelector(".rv-list"); if (nl) nl.scrollTop = prevList;
  if (hadFilter) { const f = $("in-q"); f.focus(); f.setSelectionRange(f.value.length, f.value.length); }
  if (hadName) { const f = $("in-fname"); f.focus(); f.setSelectionRange(f.value.length, f.value.length); }
  root.onclick = async (e) => {
    const t = e.target.closest("[data-in],[data-inmode],[data-inq],[data-inaf],[data-inaq]"); if (!t) return;
    const d = t.dataset;
    if (d.inmode) IN.mode = d.inmode;
    else if (d.inq) IN.quality = d.inq;
    else if (d.inaf) IN.aformat = d.inaf;
    else if (d.inaq) IN.aquality = d.inaq;
    else if (d.in === "close") return closeIntake();
    else if (d.in === "fold") IN.closed.has(d.g) ? IN.closed.delete(d.g) : IN.closed.add(d.g);
    else if (d.in === "more") IN.more.add(d.g);
    else if (d.in === "all") IN.rows.forEach(r => { if (!r.bad) r.on = true; });
    else if (d.in === "none") IN.rows.forEach(r => { r.on = false; });
    else if (d.in === "nodup") IN.rows = IN.rows.filter(r => !r.dup);
    else if (d.in === "nohave") IN.rows.forEach(r => { if (r.have) r.on = false; });
    else if (d.in === "add") return await confirmIntake();
    renderIntake();
  };
  root.onchange = (e) => {
    const t = e.target, line = t.dataset?.inr, g = t.dataset?.ing;
    if (line) { const r = IN.rows.find(x => x.line === +line); if (r) r.on = t.checked; }
    else if (g !== undefined) IN.rows.forEach(r => { if (!r.bad && r.host === g) r.on = t.checked; });
    else if (t.id === "in-thumb") { IN.thumb = t.checked; return; }
    else if (t.id === "in-start") { IN.start = t.checked; return; }
    else if (t.id === "in-folder") IN.folder = t.checked;
    else return;
    renderIntake();
  };
  root.oninput = (e) => {
    if (e.target.id === "in-q") { IN.filter = e.target.value; renderIntake(); }
    else if (e.target.id === "in-fname") { IN.fname = e.target.value; renderIntake(); }
  };
}

async function confirmIntake() {
  const picked = IN.rows.filter(r => r.on);
  if (!picked.length || IN.busy) return;
  IN.busy = true; renderIntake();
  const opts = {audio_only: IN.mode === "audio", quality: IN.quality, audio_format: IN.aformat, audio_quality: IN.aquality,
    embed_thumbnail: IN.thumb, start: IN.start, playlist_urls: picked.filter(r => r.playlist).map(r => r.url)};
  if (IN.folder && IN.fname.trim()) opts.subfolder = IN.fname.trim();
  const res = await call("add_batch", picked.map(r => r.url), opts);
  const src = IN.src;
  closeIntake();
  if (!res) { toast("Couldn't add those links.", true); return; }
  if (res.errors?.length) toast(`Added ${res.added}. ${res.errors.length} couldn't be added: ${res.errors[0].error}`, true);
  else toast(IN_toast(res.added, opts.start));
  if (src === "the box" || src === "your paste") $("url").value = "";
  if (res.subs_intro) maybeSubsIntro();
  const p = await call("poll", S.logSeq, S.reqRev, S.settingsRev); if (p) { applyPoll(p); renderQueue(); }
}
const IN_toast = (n, start) => `${n} ${n === 1 ? "link" : "links"} added${start ? "" : ". Press Start all when you're ready."}`;

/* ---- drag a link, several links, or a .txt file onto the window ---- */
async function handleDrop(dt) {
  const file = [...(dt.files || [])].find(f => /\.txt$/i.test(f.name) || f.type === "text/plain");
  if (dt.files?.length && !file) { toast("Only links or a .txt file can be dropped here.", true); return; }
  let items, src;
  if (file) { items = linesFromFile(await file.text()); src = file.name; }
  else { items = linksFromText(dt.getData("text/uri-list") || dt.getData("text/plain")); src = "your drop"; }
  if (!items.length) { toast("No links found in what you dropped.", true); return; }
  if (items.length === 1 && !file) { $("url").value = items[0]; $("url").focus(); toast("Link put in the box. Press Add when you're ready."); return; }
  const err = await openIntake(items, src);
  if (err) toast(err, true);
}
(function initDrop() {
  let depth = 0;
  const veil = () => $("drop-veil"), has = (e) => { const t = [...(e.dataTransfer?.types || [])]; return t.includes("Files") || t.includes("text/plain") || t.includes("text/uri-list"); };
  const busy = () => S.modal || S.review || IN;
  window.addEventListener("dragenter", (e) => { if (!has(e) || busy()) return; e.preventDefault(); depth++; veil().classList.remove("hidden"); });
  window.addEventListener("dragover", (e) => { if (has(e)) e.preventDefault(); });
  window.addEventListener("dragleave", (e) => { if (!has(e)) return; depth = Math.max(0, depth - 1); if (!depth) veil().classList.add("hidden"); });
  window.addEventListener("drop", async (e) => {
    if (!has(e)) return;
    e.preventDefault(); depth = 0; veil().classList.add("hidden");
    if (!busy()) await handleDrop(e.dataTransfer);
  });
})();
