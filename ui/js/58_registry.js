/* ------------------------------------------------------------------ */
/* Settings registry: one list drives the Settings page, its search,  */
/* the "changed" dots, Reset this section, and per-setting pinning.    */
/* Every item's id is also what Quick options pins (yk_base CATEGORY_KEYS). */
/* ------------------------------------------------------------------ */
const SI = d => `<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${d}</svg>`;
const SECTIONS = [
  {key: "downloads", label: "Downloads", c: "#F0B454", ic: SI('<path d="M12 4v11M7 11l5 5 5-5M5 20h14"/>')},
  {key: "quality", label: "Quality & audio", c: "#6FA8DC", ic: SI('<path d="M4 7h10M18 7h2M4 17h2M10 17h10"/><circle cx="16" cy="7" r="2"/><circle cx="8" cy="17" r="2"/>')},
  {key: "subtitles", label: "Subtitles", c: "#A78BDA", ic: SI('<rect x="3" y="5" width="18" height="14" rx="3"/><path d="M7 11h4M13 11h4M7 15h7"/>')},
  {key: "network", label: "Network", c: "#7FD1A0", ic: SI('<circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3c3 3 3 15 0 18M12 3c-3 3-3 15 0 18"/>')},
  {key: "names", label: "File names", c: "#D8DBE0", ic: SI('<path d="M4 4h8l8 8-8 8-8-8z"/><circle cx="9" cy="9" r="1.2"/>')},
  {key: "links", label: "Links & clipboard", c: "#6FA8DC", ic: SI('<path d="M10 14a4 4 0 0 0 5.7 0l3-3a4 4 0 0 0-5.7-5.7l-1 1M14 10a4 4 0 0 0-5.7 0l-3 3a4 4 0 0 0 5.7 5.7l1-1"/>')},
  {key: "cookies", label: "Cookies & sign-in", c: "#F08A5D", ic: SI('<circle cx="8" cy="15" r="4"/><path d="M11 12l9-9M16 7l3 3M14 9l2 2"/>')},
  {key: "notifications", label: "Notifications & tray", c: "#E9B949", ic: SI('<path d="M6 17V11a6 6 0 0 1 12 0v6l2 2H4zM10 21h4"/>')},
  {key: "logging", label: "Logging", c: "#9EA3AC", ic: SI('<path d="M5 6h14M5 12h14M5 18h9"/>')},
  {key: "ytdlp", label: "yt-dlp & updates", c: "#7FD1A0", ic: SI('<path d="M3 12a9 9 0 0 1 15-6.7L21 8M21 4v4h-4M21 12a9 9 0 0 1-15 6.7L3 16M3 20v-4h4"/>')},
  {key: "appearance", label: "Appearance", c: "#A78BDA", ic: SI('<path d="M12 3a9 9 0 1 0 0 18c1.5 0 2-1 2-2 0-1.5-1-2 0-3s3 0 5-1a9 9 0 0 0-7-12z"/><circle cx="8" cy="10" r="1"/><circle cx="12" cy="7" r="1"/><circle cx="16" cy="10" r="1"/>')},
];
const secOf = k => SECTIONS.find(x => x.key === k);
const SEARCH_ICON = SI('<circle cx="11" cy="11" r="7"/><path d="M20 20l-4-4"/>');

function archiveControls(s, compact) {
  const off = s.archive_lookup ? "" : "disabled";
  return `<label class="check"><input type="checkbox" data-setting="archive_lookup" ${s.archive_lookup ? "checked" : ""}>Offer "Find archived copies" for private or deleted YouTube videos</label>
    ${compact ? "" : `<div class="small muted">Adds a button to videos that failed because they're gone. It only searches when you press it, and never downloads from an archive.</div>
    <label class="check"><input type="checkbox" data-setting="archive_ask" ${s.archive_ask ? "checked" : ""} ${off}>Explain what is sent before the first lookup of each session</label>
    <label class="check"><input type="checkbox" data-setting="archive_remember" ${s.archive_remember ? "checked" : ""} ${off}>Remember results between sessions <span class="muted">(found: 30 days, nothing found: 1 day)</span></label>
    <div class="row small muted g10"><span class="grow">Saved lookups are only video IDs and what the archives reported.</span><button class="btn" data-action="arch-clear">Clear saved lookups</button></div>`}`;
}

function outdirBody() {
  return `<div class="row"><input id="outdir" class="input grow" readonly value="${esc(S.settings.download_dir)}" aria-label="Save to"><button class="btn big" data-action="browse-folder">Browse…</button></div>`;
}

/* id, sec: section key, label, d: one line shown in search results, kw: extra search words,
   keys: the settings it owns (for the changed dot and Reset), pin:false = can't be pinned */
const REG = [
  {id: "outdir", sec: "downloads", label: "Save to", d: "The folder downloads go to", kw: "folder directory location path where browse", keys: [], pin: false, body: outdirBody},
  {id: "download", sec: "downloads", label: "Download options", d: "Video or audio, quality, format, playlists", kw: "video audio mode quality format bitrate mp3 mp4 playlist", keys: ["audio_format", "audio_quality"]},
  {id: "paste_flow", sec: "downloads", label: "When I paste a link", d: "Download now, review first, or wait in the queue", kw: "review start queue hold add automatically", keys: ["paste_flow"]},
  {id: "playlist_folders", sec: "downloads", label: "Playlist folders", d: "Each playlist in its own folder", kw: "playlist folder named numbers", keys: ["playlist_folders"]},
  {id: "playlist_workers", sec: "downloads", label: "Playlist items at once", d: "How many items download together", kw: "parallel simultaneous workers threads gentle", keys: ["playlist_workers"]},
  {id: "quality_override", sec: "quality", label: "Quality override", d: "Always max, or always your preferred quality", kw: "always max preferred resolution best 1080p 720p 4k", keys: ["always_max", "always_preferred", "preferred_quality"]},
  {id: "audio", sec: "quality", label: "Embed thumbnail in audio", d: "Cover art inside audio files", kw: "cover art album mp3 m4a picture", keys: ["embed_thumbnail"]},
  {id: "subtitles", sec: "subtitles", label: "Subtitles and chapters", d: "Captions and chapter markers", kw: "captions srt embed language auto-generated chapters", keys: ["subs_enabled", "subs_mode", "subs_langs", "subs_auto", "chapters_embed"]},
  {id: "speed_limit", sec: "network", label: "Speed limit", d: "Cap how fast downloads go", kw: "bandwidth throttle kb mb slow connection rate", keys: ["speed_limit_kbps"]},
  {id: "proxy", sec: "network", label: "Proxy", d: "System, none, or your own proxy", kw: "vpn socks http https tunnel", keys: ["proxy_mode", "proxy_url"]},
  {id: "name_template", sec: "names", label: "File name pattern", d: "What single-video files are called", kw: "template rename title uploader date id quality", keys: ["name_template"]},
  {id: "clip_watch", sec: "links", label: "Collect links from the clipboard", d: "Gather copied links to review together", kw: "copy paste watcher clipboard", keys: ["clip_watch"]},
  {id: "archive", sec: "links", label: "Archive lookup", d: "Find copies of private or deleted videos", kw: "wayback deleted private removed lookup", keys: ["archive_lookup", "archive_ask", "archive_remember"]},
  {id: "cookies", sec: "cookies", label: "Sign-ins and cookies", d: "Saved sign-ins, cookies.txt import", kw: "login account cookies.txt youtube age restricted members browser", keys: ["cookies_browser", "cookies_path"]},
  {id: "notifications", sec: "notifications", label: "Notifications and tray", d: "Toasts and the tray icon", kw: "toast winotify tray minimize close hide done", keys: ["notifications_enabled", "minimize_to_tray"]},
  {id: "logging", sec: "logging", label: "Log detail", d: "What the log shows", kw: "verbose command debug states cookies output", keys: ["log_ytdlp_verbose", "log_show_command", "log_show_cookies", "log_show_states"]},
  {id: "ytdlp", sec: "ytdlp", label: "yt-dlp updates", d: "Check or update yt-dlp", kw: "update version install broken", keys: []},
  {id: "show_thumbs", sec: "appearance", label: "Thumbnails", d: "Pictures on queue items and Library cards", kw: "pictures images preview covers", keys: ["show_thumbs"], pin: false},
  {id: "legend", sec: "appearance", label: "Colour guide", d: "What the colours mean", kw: "blue yellow orange green purple meaning legend chips", keys: [], pin: false},
  {id: "library_size", sec: "appearance", label: "Row size", d: "Compact or default queue items and Library cards", kw: "density compact library thumbnails size", keys: ["library_size"]},
];
const regItem = id => REG.find(r => r.id === id);
const itemBody = it => it.body ? it.body() : controls(it.id, false);

const sameVal = (a, b) => JSON.stringify(a) === JSON.stringify(b);
const itemChanged = it => (it.keys || []).some(k => S.settings.defaults && !sameVal(S.settings[k], S.settings.defaults[k]));
const secChanged = key => REG.some(it => it.sec === key && itemChanged(it));
const secKeys = key => REG.filter(it => it.sec === key).flatMap(it => it.keys || []);
const secPinned = key => REG.some(it => it.sec === key && it.pin !== false && it.id !== "download" && S.settings.pinned_categories.includes(it.id));

function searchHits(q) {
  const words = String(q || "").toLowerCase().split(/\s+/).filter(Boolean);
  if (!words.length) return null;
  return REG.filter(it => { const hay = `${it.label} ${it.d} ${it.kw} ${secOf(it.sec).label}`.toLowerCase(); return words.every(w => hay.includes(w)); });
}

function pinBtn(it, text) {
  if (it.pin === false) return "";
  const on = S.settings.pinned_categories.includes(it.id), locked = it.id === "download";
  return `<button class="pin ${on ? "on" : ""}" data-pin="${it.id}" aria-pressed="${on}" ${locked ? "disabled title=\"The Download block is always in Quick options\"" : ""}>${ICON.pin}${text ? (on ? "Pinned" : "Pin to Quick options") : ""}</button>`;
}

function itemHtml(it) {
  return `<section class="section sitem ${S.hl === it.id ? "flash" : ""}" data-item="${it.id}"><div class="section-head"><span class="section-title">${esc(it.label)}</span>${pinBtn(it, true)}</div>${itemBody(it)}</section>`;
}

function resultsHtml(hits) {
  if (!hits.length) return `<div class="sempty">Nothing matches “${esc(S.setQ)}”.<div class="small muted">Try a shorter word, like “proxy”, “folder” or “subtitles”.</div></div>`;
  return SECTIONS.map(sec => {
    const rows = hits.filter(h => h.sec === sec.key);
    if (!rows.length) return "";
    return `<div class="sgroup"><div class="sgroup-head"><span class="sic" style="color:${sec.c}">${sec.ic}</span>${esc(sec.label)}<span class="scount">${rows.length}</span></div>
      ${rows.map(h => `<div class="srow"><div class="grow minw0"><div class="srow-t">${esc(h.label)}</div><div class="small muted ellipsis">${esc(h.d)}</div></div>${pinBtn(h, false)}<button class="btn" data-sgo="${h.id}">Go</button></div>`).join("")}</div>`;
  }).join("");
}

function settingsNav(hits) {
  const reqDot = S.req && S.req.overall !== "ok" ? `<span class="dot" style="background:${S.req.overall === "error" ? "var(--bad)" : "var(--gold)"}"></span>` : "";
  const btn = sec => {
    const n = hits ? hits.filter(h => h.sec === sec.key).length : 0;
    return `<button data-section="${sec.key}" class="${!hits && S.section === sec.key ? "on" : ""} ${hits && !n ? "dim" : ""}">
      <span class="sic" style="color:${sec.c}">${sec.ic}</span><span class="grow ellipsis">${esc(sec.label)}</span>
      ${hits ? (n ? `<span class="scount">${n}</span>` : "") : `${secPinned(sec.key) ? `<span class="npin" title="Has pinned settings">${ICON.pin}</span>` : ""}${secChanged(sec.key) ? `<span class="cdot" title="Changed from the default"></span>` : ""}`}</button>`;
  };
  return `<div class="sq"><span class="sq-ic">${SEARCH_ICON}</span><input id="setq" class="input" type="search" placeholder="Search settings" value="${esc(S.setQ)}" aria-label="Search settings" autocomplete="off" spellcheck="false"><kbd class="sq-key">/</kbd></div>
    ${SECTIONS.map(btn).join("")}
    <button data-section="requirements" class="${!hits && S.section === "requirements" ? "on" : ""}"><span class="sic" style="color:#9EA3AC">${SI('<path d="M5 13l4 4L19 7"/>')}</span><span class="grow">Requirements</span>${reqDot}</button>
    <div class="grow"></div><button data-section="about" class="${!hits && S.section === "about" ? "on" : ""}"><span class="sic" style="color:#9EA3AC">${SI('<circle cx="12" cy="12" r="9"/><path d="M12 11v5M12 8v.5"/>')}</span><span class="grow">About &amp; changelog</span></button>`;
}

function sectionPage(key) {
  const sec = secOf(key), items = REG.filter(it => it.sec === key);
  const changed = secChanged(key);
  return `<div class="shead"><span class="sic big" style="color:${sec.c}">${sec.ic}</span><h2>${esc(sec.label)}</h2><div class="grow"></div>
      ${changed ? `<a class="small reset" data-reset="${key}" role="button" tabindex="0">Reset this section</a>` : ""}</div>
    ${items.map(itemHtml).join("")}${key === "ytdlp" ? `<div class="small muted">yt-dlp breaks when sites change, so updating usually fixes sudden download errors.</div>` : ""}`;
}

/* Wires the search box, section reset, "Go" jumps and per-setting pins on the Settings page */
function bindSettingsPage(root) {
  const q = root.querySelector("#setq");
  if (q) {
    q.oninput = () => { S.setQ = q.value; S.back = ""; S.setList = true; renderModal(); const n = $("setq"); if (n) { n.focus(); n.setSelectionRange(n.value.length, n.value.length); } };
    q.onkeydown = e => { if (e.key === "Escape" && q.value) { e.stopPropagation(); S.setQ = ""; renderModal(); $("setq")?.focus(); } };
  }
  root.querySelectorAll("[data-sgo]").forEach(b => b.onclick = () => {
    const it = regItem(b.dataset.sgo); if (!it) return;
    S.back = S.setQ; S.setQ = ""; S.section = it.sec; S.setList = false; S.hl = it.id; renderModal();
    const el = root.querySelector(`[data-item="${it.id}"]`) || document.querySelector(`[data-item="${it.id}"]`);
    el?.scrollIntoView({block: "center"});
    clearTimeout(bindSettingsPage._t); bindSettingsPage._t = setTimeout(() => { S.hl = ""; document.querySelector(".sitem.flash")?.classList.remove("flash"); }, 1800);
  });
  root.querySelector("[data-backres]")?.addEventListener("click", () => { S.setQ = S.back; S.back = ""; S.hl = ""; S.setList = true; renderModal(); });
  root.querySelectorAll("[data-reset]").forEach(b => {
    b.onclick = () => {
      const key = b.dataset.reset, sec = secOf(key), keys = secKeys(key);
      askConfirm(`Reset ${sec.label}?`, "These settings go back to how Yanky starts out. Your sign-ins, folders and pins are not touched.", "Reset", async () => {
        const r = await call("reset_settings", keys);
        if (r?.ok) { S.settings = r.settings; NET.custom = false; NET.test = ""; rerender(); toast(`${sec.label} reset`); }
      });
    };
    b.onkeydown = e => { if (e.key === "Enter") b.click(); };
  });
}

/* "/" jumps to the search box while Settings is open */
document.addEventListener("keydown", e => {
  if (e.key !== "/" || S.modal !== "settings" || S.confirm) return;
  const t = e.target; if (t && (t.tagName === "INPUT" || t.tagName === "TEXTAREA" || t.tagName === "SELECT")) return;
  e.preventDefault();
  if (!S.setList) { S.setList = true; renderModal(); }
  $("setq")?.focus();
});
