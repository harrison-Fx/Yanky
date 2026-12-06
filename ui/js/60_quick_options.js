/* ------------------------------------------------------------------ */
/* Quick options (pinned categories)                                   */
/* ------------------------------------------------------------------ */
function overrideMode() { return S.settings.always_max ? "max" : S.settings.always_preferred ? "preferred" : "off"; }


/* Single settings that used to live inside the Download block (each can be pinned on its own) */
/* Quick options keeps the controls but drops the explanatory paragraphs */
const lean = (html, compact) => compact ? html.replace(/<div class="small muted" style="line-height:1\.5">[\s\S]*?<\/div>/g, "") : html;
function singleControls(key, compact) {
  const s = S.settings;
  switch (key) {
    case "paste_flow": return `<div class="stack" style="gap:8px">
          <label class="opt ${s.paste_flow === "now" ? "on" : ""}"><input type="radio" name="pf" data-setting="paste_flow" value="now" ${s.paste_flow === "now" ? "checked" : ""}><div><b>Download now</b><span>Starts right away with the options on the main screen. Best for videos you just want.</span></div></label>
          <label class="opt ${s.paste_flow === "review" ? "on" : ""}"><input type="radio" name="pf" data-setting="paste_flow" value="review" ${s.paste_flow === "review" ? "checked" : ""}><div><b>Review first</b><span>Shows the quality, format and playlist items before anything downloads. Best when you need to choose.</span></div></label>
          <label class="opt ${s.paste_flow === "hold" ? "on" : ""}"><input type="radio" name="pf" data-setting="paste_flow" value="hold" ${s.paste_flow === "hold" ? "checked" : ""}><div><b>Add to the queue and wait</b><span>Fetches the details, then waits. Set the format on the card and press Start.</span></div></label>
          <div class="small muted">Playlists always get an item list in Review first. In Download now they download everything, and you can skip items afterwards from the queue.</div></div>`;
    case "playlist_folders": return `<label class="check"><input type="checkbox" data-setting="playlist_folders" ${s.playlist_folders ? "checked" : ""}>Put each playlist in its own folder <span class="muted">(named after the playlist; items keep their numbers)</span></label>`;
    case "playlist_workers": return `<label class="row small muted" style="gap:8px">Playlist items at once
          <select class="select" style="height:28px" data-setting="playlist_workers" aria-label="Playlist items at once">${[1, 2, 3, 4].map(n => `<option ${s.playlist_workers === n ? "selected" : ""}>${n}</option>`).join("")}</select>
          <span>Fewer is gentler on the site; 3 is a good balance.</span></label>`;
    case "subtitles": return subsControls(s);
    case "speed_limit": return lean(netSpeed(s), compact);
    case "proxy": return lean(netProxy(s), compact);
    case "name_template": return lean(netNames(s), compact);
    case "clip_watch": return `<label class="check"><input type="checkbox" data-setting="clip_watch" ${s.clip_watch ? "checked" : ""}>Collect links as I copy them</label>${compact ? "" : `<div class="small muted" style="line-height:1.5">While Yanky is open, links you copy gather in a note above the queue so you can review and add them together. Nothing downloads on its own, and Yanky only looks at clipboard text that contains web links.</div>`}`;
    case "archive": return archiveControls(s, compact);
    case "show_thumbs": return `<label class="check"><input type="checkbox" data-setting="show_thumbs" ${s.show_thumbs ? "checked" : ""}>Show pictures on queue and Library rows</label>${compact ? "" : `<div class="small muted">Turn off to save space. Compact rows never show pictures.</div>`}`;
    case "legend": return `<div class="row wrap" style="gap:8px">${chip("vid", "Video", ICON.film)}${chip("aud", "Audio", ICON.music)}${chip("site", "Site")}${chip("q", "1080p")}${chip("sz", "48 MB")}${chip("bad", "Problem")}</div><div class="small muted" style="line-height:1.5">Blue is video and yellow is audio. Orange only ever means something went wrong. Purple is a merge in progress, and green is done.</div>`;
    case "library_size": return `<div class="stack" style="gap:8px"><div class="seg" role="group" aria-label="Row size">${[["compact", "Compact"], ["default", "Default"], ["comfy", "Comfy"]].map(([k, l]) => `<button data-sizeset="${k}" class="${s.library_size === k ? "on" : ""}">${l}</button>`).join("")}</div>${compact ? "" : `<div class="small muted">Applies to the queue, the Library and long lists like playlist items.</div>`}</div>`;
  }
  return "";
}

function controls(key, compact) {
  const one = singleControls(key, compact);
  if (one) return one;
  const s = S.settings, ss = S.session, st = S.state;
  const mode = overrideMode();
  switch (key) {
    case "download": {
      const parts = new Set(compact ? s.quick_parts : st.quick_parts);
      const audio = ss.audio_only;
      const locked = mode !== "off";
      const note = mode === "max" ? "Override: always max" : mode === "preferred" ? `Override: always ${s.preferred_quality}` : "";
      let h = "";
      if (parts.has("mode") || audio) h += `<div class="seg" role="group" aria-label="Download as">
          <button data-session-mode="video" class="${audio ? "" : "on"}">${ICON.film}Video</button>
          <button data-session-mode="audio" class="${audio ? "on" : ""}">${ICON.music}Audio</button></div>`;
      if (!audio && parts.has("quality")) h += `<div class="row wrap" role="group" aria-label="Quality" style="gap:6px">
          ${st.qualities.map(q => `<button class="pill ${ss.quality === q ? "on" : ""}" data-session-quality="${q}" ${locked ? "disabled" : ""}>${q}</button>`).join("")}
        </div>${note ? `<div class="small muted">${esc(note)}: per-item quality is ignored.</div>` : ""}`;
      if (audio && parts.has("audio_format")) {
        const conv = s.audio_format !== "original";
        h += `<div class="stack" style="gap:6px"><div class="eyebrow">Format</div>
          <div class="row wrap" role="group" aria-label="Audio format" style="gap:6px">
            ${st.audio_formats.map(([k, l]) => `<button class="pill ${s.audio_format === k ? "on" : ""}" data-audio-format="${k}">${l}</button>`).join("")}</div>
          ${conv ? `<div class="eyebrow" style="margin-top:4px">Bitrate</div><div class="row wrap" role="group" aria-label="Audio bitrate" style="gap:6px">
            ${st.audio_qualities.map(q => `<button class="pill ${s.audio_quality === q ? "on" : ""}" data-audio-quality="${q}">${q === "auto" ? "Auto" : q + "k"}</button>`).join("")}</div>` : ""}
          <div class="small muted">${conv ? "Converted from the site's audio, which is usually 128-160k: a higher bitrate can't add quality that isn't there." : "Saved exactly as the site served it: nothing is re-encoded, so nothing is lost."}</div></div>`;
      }
      if (audio && !parts.has("audio_format")) h += `<div class="small muted">Saving as ${esc((st.audio_formats.find(f => f[0] === s.audio_format) || [0, s.audio_format])[1])}${s.audio_format === "original" ? "" : " · " + (s.audio_quality === "auto" ? "Auto" : s.audio_quality + "k")}. Show format options with Customize.</div>`;
      if (parts.has("playlist")) h += `<label class="check"><input type="checkbox" data-session="playlist" ${ss.playlist ? "checked" : ""}>Include playlist</label>`;
      return `<div class="stack">${h}</div>`;
    }
    case "quality_override":
      return `<div class="row wrap">
          <div class="seg" role="group" aria-label="Quality override">
            <button data-override="off" class="${mode === "off" ? "on" : ""}">Off</button>
            <button data-override="max" class="${mode === "max" ? "on" : ""}">Always max</button>
            <button data-override="preferred" class="${mode === "preferred" ? "on" : ""}">Always preferred</button>
          </div>
          <select class="select" style="height:30px" data-setting="preferred_quality" aria-label="Preferred quality" ${mode === "preferred" ? "" : "disabled"}>
            ${st.qualities.slice(1).map(q => `<option ${s.preferred_quality === q ? "selected" : ""}>${q}</option>`).join("")}
          </select>
        </div>
        ${compact ? "" : `<div class="small muted">Off uses whatever quality you pick when adding a link.</div>`}`;
    case "audio":
      return `<label class="check"><input type="checkbox" data-setting="embed_thumbnail" ${s.embed_thumbnail ? "checked" : ""}>Embed thumbnail in audio downloads</label>`;
    case "cookies":
      if (compact) {
        return `<div class="stack" style="gap:6px">${profileRows(true)}</div>
          <div class="row wrap">${(st.signin_sites || []).map(x => `<button class="btn" data-action="signin" data-target="${esc(x.key)}">Sign in to ${esc(x.label)}</button>`).join("")}
            <button class="btn" data-goto="cookies">More…</button></div>`;
      }
      return cookiesFull();
    case "ytdlp": {
      const item = S.req?.items.find(i => i.id === "yt-dlp");
      const t = S.tasks["yt-dlp"];
      return `<div class="row wrap">
          <span class="small ${item && item.level !== "ok" ? "" : "muted"}" style="${item?.level === "warn" ? "color:var(--gold-hi)" : item?.level === "error" ? "color:var(--bad-text)" : ""}">${esc(S.ytdlpStatus || (item ? item.detail : ""))}</span>
          <div class="grow"></div>
          ${t?.running ? `<span class="spin"></span><span class="small muted">Updating…</span>` :
            `<button class="btn" data-action="check-update">Check for updates</button>
             ${item?.level !== "ok" && S.req?.can_pip ? `<button class="btn primary" data-action="install" data-pkg="yt-dlp">${item?.level === "error" ? "Install" : "Update"}</button>` : ""}`}
        </div>`;
    }
    case "notifications": {
      const t = S.tasks["winotify"];
      const tray = S.state.tray;
      const toastPart = st.winotify
        ? `<label class="check"><input type="checkbox" data-setting="notifications_enabled" ${s.notifications_enabled ? "checked" : ""}>Toast when a download finishes</label>`
        : `<div class="row wrap small"><span class="muted">Toasts need winotify, which isn't installed.</span>
             ${t?.running ? `<span class="spin"></span>` : (S.req?.can_pip ? `<button class="btn" data-action="install" data-pkg="winotify">Install winotify</button>` : "")}</div>`;
      if (compact) return toastPart;
      return `${toastPart}
        <label class="check ${tray ? "" : "dim"}"><input type="checkbox" data-setting="minimize_to_tray" ${s.minimize_to_tray ? "checked" : ""} ${tray ? "" : "disabled"}>Close button hides Yanky to the tray</label>
        ${tray ? "" : `<div class="small muted">The tray needs pystray + Pillow (see Requirements), then a restart.</div>`}
        ${st.winotify && !t?.running && S.req?.can_pip ? `<div><button class="btn" data-action="uninstall-winotify">Uninstall winotify</button></div>` : ""}`;
    }
    case "logging":
      return [["log_ytdlp_verbose", "yt-dlp verbose output (-v)"], ["log_show_command", "Show the command before each download"],
              ["log_show_cookies", "Show which cookies were used"], ["log_show_states", "Show state changes"]]
        .map(([k, l]) => `<label class="check"><input type="checkbox" data-setting="${k}" ${s[k] ? "checked" : ""}>${l}</label>`).join("");
  }
  return "";
}

function renderQuick() {
  syncAddBtn();
  const size = S.settings.library_size || "default";
  document.body.dataset.size = size; document.body.dataset.thumbs = S.settings.show_thumbs === false ? "off" : "on";
  document.querySelectorAll("#qsize [data-qsize]").forEach(b => b.classList.toggle("on", b.dataset.qsize === size));
  const pins = S.settings.pinned_categories;
  let html = `<div class="row" style="justify-content:space-between">
      <span class="eyebrow">Quick options</span>
      <div style="position:relative"><a class="small" data-custom="toggle" role="button" tabindex="0" aria-expanded="${!!S.custom}" style="cursor:pointer;text-decoration:none">Customize</a>${S.custom ? customizePop() : ""}</div>
    </div>`;
  const nd = S.settings.nudge;
  if (nd) html += `<div class="nudge"><span class="grow">You've changed ${esc(CATEGORY_LABELS[nd].toLowerCase())} settings a few times. Keep them here?</span>
      <button class="btn" data-nudge="pin" data-sec="${nd}">Pin it</button><button class="btn" data-nudge="no" data-sec="${nd}">No thanks</button></div>`;
  if (!pins.length) html += `<div class="small muted">Nothing pinned. Pin sections from Settings to keep them here.</div>`;
  pins.forEach((k, i) => {
    if (i === 0 && k === "download") { html += controls(k, true); return; }
    html += `<div class="quick-sub"><div class="quick-sub-title">${ICON.pin}${esc(CATEGORY_LABELS[k])}</div>${controls(k, true)}</div>`;
  });
  $("quick").innerHTML = html;
  bindControls($("quick"));
  bindNetwork($("quick"));
  const q = $("quick");
  q.querySelectorAll("[data-custom]").forEach(b => b.onclick = () => { S.custom = !S.custom; renderQuick(); });
  const pop = q.querySelector(".pop"), anchor = q.querySelector("[data-custom]");
  if (pop && anchor) {
    const r = anchor.getBoundingClientRect(), vh = innerHeight;
    pop.style.maxHeight = (vh - 16) + "px"; pop.style.overflowY = "auto";
    const h = pop.offsetHeight; let top = r.bottom + 6;
    if (top + h > vh - 8) top = (r.top - 6 - h >= 8) ? r.top - 6 - h : Math.max(8, vh - 8 - h);
    pop.style.top = top + "px"; pop.style.left = Math.max(8, Math.min(r.right - 280, innerWidth - 288)) + "px";
  }
  q.querySelectorAll("[data-part]").forEach(b => b.onchange = async () => { const r = await call("toggle_quick_part", b.dataset.part); if (r?.ok) { S.settings = r.settings; rerender(); } });
  q.querySelectorAll("[data-cpin]").forEach(b => b.onchange = async () => { const r = await call("toggle_pin", b.dataset.cpin); if (r?.ok) { S.settings = r.settings; rerender(); } });
  q.querySelectorAll("[data-nudge]").forEach(b => b.onclick = async () => {
    const r = await call("answer_nudge", b.dataset.sec, b.dataset.nudge === "pin");
    if (r?.ok) { S.state = r.state; S.settings = r.state.settings; rerender(); }
  });
}
document.addEventListener("mousedown", e => { if (S.custom && !e.target.closest(".pop,[data-custom]")) { S.custom = false; renderQuick(); } });
document.addEventListener("keydown", e => { if (e.key === "Escape" && S.custom) { S.custom = false; renderQuick(); } });
function customizePop() {
  const s = S.settings, parts = [["mode", "Video | Audio switch"], ["quality", "Quality"], ["audio_format", "Audio format and bitrate"], ["playlist", "Include playlist"]];
  const secs = ["quality_override", "audio", "cookies", "ytdlp", "notifications", "logging"];
  return `<div class="pop" role="dialog" aria-label="Customize quick options"><div class="eyebrow">Download options</div>
    ${parts.map(([k, l]) => `<label class="check"><input type="checkbox" data-part="${k}" ${s.quick_parts.includes(k) ? "checked" : ""}>${l}</label>`).join("")}
    <div class="eyebrow" style="margin-top:4px">Pin a Settings section</div>
    ${secs.map(k => `<label class="check"><input type="checkbox" data-cpin="${k}" ${s.pinned_categories.includes(k) ? "checked" : ""}>${esc(CATEGORY_LABELS[k])}</label>`).join("")}
    <a class="small" data-goto="downloads" role="button" tabindex="0" style="cursor:pointer">More in Settings</a></div>`;
}

/* Shared handlers for any rendered control block */
function bindControls(root) {
  root.querySelectorAll("[data-session-quality]").forEach(b => b.onclick = async () => {
    S.session = await call("set_session", "quality", b.dataset.sessionQuality) || S.session; rerender();
  });
  root.querySelectorAll("[data-session-mode]").forEach(b => b.onclick = async () => {
    S.session = await call("set_session", "audio_only", b.dataset.sessionMode === "audio") || S.session; rerender();
  });
  root.querySelectorAll("[data-audio-format]").forEach(b => b.onclick = async () => {
    const r = await call("set_setting", "audio_format", b.dataset.audioFormat);
    if (r?.ok) { S.settings = r.settings; rerender(); } else if (r) toast(r.error, true);
  });
  root.querySelectorAll("[data-audio-quality]").forEach(b => b.onclick = async () => {
    const r = await call("set_setting", "audio_quality", b.dataset.audioQuality);
    if (r?.ok) { S.settings = r.settings; rerender(); } else if (r) toast(r.error, true);
  });
  root.querySelectorAll("input[data-session]").forEach(i => i.onchange = async () => {
    S.session = await call("set_session", i.dataset.session, i.checked) || S.session; rerender();
  });
  root.querySelectorAll("[data-setting]").forEach(el => el.onchange = async () => {
    const v = el.type === "checkbox" ? el.checked : el.value;
    const r = await call("set_setting", el.dataset.setting, v);
    if (r?.ok) { S.settings = r.settings; rerender(); } else if (r) toast(r.error, true);
  });
  root.querySelectorAll("[data-sizeset]").forEach(b => b.onclick = async () => {
    const r = await call("set_setting", "library_size", b.dataset.sizeset);
    if (r?.ok) { S.settings = r.settings; rerender(); } else if (r) toast(r.error, true);
  });
  root.querySelectorAll("[data-override]").forEach(b => b.onclick = async () => {
    const r = await call("set_quality_override", b.dataset.override);
    if (r?.ok) { S.settings = r.settings; rerender(); }
  });
  root.querySelectorAll("[data-goto]").forEach(b => {
    b.onclick = () => { S.section = b.dataset.goto; openModal("settings"); };
    b.onkeydown = e => { if (e.key === "Enter") b.click(); };
  });
  root.querySelectorAll("[data-action]").forEach(b => b.onclick = () => onAction(b));
}

function rerender() { renderQuick(); renderHeader(); if (S.modal) renderModal(); }

async function onAction(b) {
  const a = b.dataset.action;
  if (a === "check-update") {
    S.ytdlpStatus = "Checking…"; rerender();
    const r = await call("check_ytdlp_update");
    S.ytdlpStatus = !r ? "" : !r.ok ? `Check failed: ${r.error}` : r.update_available ? `${r.installed} · ${r.latest} is available` : `${r.installed} · up to date`;
    rerender();
  } else if (a === "install") {
    const r = await call("install_package", b.dataset.pkg);
    if (r && !r.ok) toast(r.error, true);
    rerender();
  } else if (a === "upd-check") {
    S.updBusy = "check"; S.updMsg = ""; renderModal();
    const r = await call("check_update", true);
    S.updBusy = ""; if (r?.update) S.settings.update = r.update;
    S.updMsg = r && !r.ok ? r.error : ""; renderModal(); renderUpdChip();
  } else if (a === "arch-clear") {
    const r = await call("archive_clear"); if (r?.ok) toast("Saved lookups cleared");
  } else if (a === "upd-install") {
    askConfirm("Update Yanky to v" + S.settings.update.latest + "?", "Yanky downloads the new version, checks it, then restarts. Downloads in progress pause and carry on afterwards.", "Update and restart", installUpdateNow);
  } else if (a === "upd-restore") {
    askConfirm("Go back to v" + S.settings.update.backup + "?", "Yanky restores the files it had before the last update and restarts.", "Restore and restart", async () => {
      const r = await call("restore_previous");
      if (r?.ok) document.body.insertAdjacentHTML("beforeend", `<div class="backdrop" style="z-index:50"><div class="modal confirm"><div class="pad row" style="padding:20px"><span class="spin"></span>Restarting Yanky…</div></div></div>`);
      else toast(r?.error || "Couldn't restore.", true);
    });
  } else if (a === "welcome") {
    S.wel = {step: 1, details: false, busy: false, style: ""}; S.firstRun = false; openModal("welcome");
  } else if (a === "uninstall-winotify") {
    askConfirm("Uninstall winotify?", "Toast notifications stop working until it's installed again.", "Uninstall",
      async () => { await call("uninstall_package", "winotify"); });
  } else if (a === "req") {
    const id = b.dataset.req;
    if (id === "open_cookies") { S.section = "cookies"; openModal("settings"); return; }
    const r = await call("run_action", id);
    if (r && !r.ok && !r.cancelled) toast(r.error, true);
    if (id === "locate_ffmpeg" && r?.ok) toast("ffmpeg location saved");
  } else if (a === "signin") {
    const r = await call("sign_in", b.dataset.target, 0);
    if (r && !r.ok) toast(r.error, true);
  } else if (a === "signin-other-toggle") {
    readProfileForm(); S.showOther = !S.showOther; renderModal(); $("pf-other")?.focus();
  } else if (a === "signin-other") {
    readProfileForm();
    if (!S.otherSite.trim()) { toast("Type the site's address first.", true); return; }
    const r = await call("sign_in", S.otherSite.trim(), 0);
    if (r && !r.ok) toast(r.error, true);
  } else if (a === "refresh-profile") {
    const r = await call("refresh_profile", +b.dataset.index);
    if (r && !r.ok) toast(r.error, true);
  } else if (a === "browse-import") {
    const p = await call("browse_cookie_file");
    if (!p) return;
    const r = await call("inspect_cookie_file", p);
    if (r && !r.ok) { toast(r.error, true); return; }
    if (r) { S.importPreview = r; S.profileError = ""; renderModal(); }
  } else if (a === "import-cancel") {
    S.importPreview = null; S.profileError = ""; renderModal();
  } else if (a === "import-add") {
    readProfileForm();
    const pv = S.importPreview;
    const r = pv.path ? await call("add_cookie_profile", pv.name, pv.domains_text, pv.path)
                      : await call("add_cookie_profile_text", pv.name, pv.domains_text, pv.text);
    if (!r) return;
    if (!r.ok) { S.profileError = r.error; renderModal(); return; }
    S.settings = r.settings; S.importPreview = null; S.profileError = "";
    if (r.can_delete) S.lastImport = {path: pv.path, name: r.name};
    toast(`${r.replaced ? "Updated" : "Added"} ${r.name}`);
    await refreshPlaintextList(); rerender();
  } else if (a === "import-plain") {
    const path = b.dataset.path;
    const r = await call("import_plaintext_file", path);
    if (!r) return;
    if (!r.ok) { toast(r.error, true); return; }
    S.settings = r.settings; S.imported[path] = r.name;
    toast(r.warning ? `Imported as ${r.name}. ${r.warning}` : `Imported as ${r.name}`, !!r.warning);
    rerender();
  } else if (a === "delete-txt") {
    const path = b.dataset.path, fname = path.split(/[\\/]/).pop();
    askConfirm(`Delete ${fname}?`, "It's the unencrypted copy. Yanky keeps its own encrypted one, so downloads keep working.", "Delete", async () => {
      const r = await call("delete_cookie_txt", path);
      if (r && !r.ok) { toast(r.error, true); return; }
      delete S.imported[path]; if (S.lastImport?.path === path) S.lastImport = null;
      toast(`Deleted ${fname}`);
      await refreshPlaintextList(); rerender();
    });
  } else if (a === "dismiss-last") {
    S.lastImport = null; renderModal();
  } else if (a === "remove-profile") {
    const i = +b.dataset.index, p = S.settings.cookie_profiles[i];
    askConfirm(`Remove "${p.name}"?`, "Downloads from " + p.domains + " will stop using it. Its encrypted copy is deleted too.", "Remove", async () => {
      const r = await call("remove_cookie_profile", i); if (r?.ok) { S.settings = r.settings; rerender(); }
    });
  } else if (a === "clear-profiles") {
    askConfirm("Remove all saved sign-ins?", `All ${S.settings.cookie_profiles.length} of them and their encrypted copies will be deleted.`, "Remove all", async () => {
      const r = await call("clear_cookie_profiles"); if (r?.ok) { S.settings = r.settings; rerender(); }
    });
  } else if (a === "browse-fallback") {
    const p = await call("browse_cookie_file");
    if (p) { const r = await call("set_setting", "cookies_path", p); if (r?.ok) { S.settings = r.settings; rerender(); } }
  } else if (a === "clear-fallback") {
    const r = await call("set_setting", "cookies_path", ""); if (r?.ok) { S.settings = r.settings; rerender(); }
  } else if (a === "browse-folder") {
    const p = await call("browse_folder"); if (p) { S.settings.download_dir = p; rerender(); }
  } else if (a === "create-shortcut") {
    const r = await call("create_shortcut");
    if (r) toast(r.ok ? "Shortcut added to your desktop" : r.error, !r.ok);
  } else if (a === "open-app-folder") {
    call("open_app_folder");
  }
}

