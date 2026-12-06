function settingsModal() {
  const s = S.settings;
  const reqDot = S.req && S.req.overall !== "ok" ? `<span class="dot" style="background:${S.req.overall === "error" ? "var(--bad)" : "var(--gold)"}"></span>` : "";
  const navItem = (k, label, extra = "") => `<button data-section="${k}" class="${S.section === k ? "on" : ""}">${label}${extra}</button>`;
  let content = "";
  switch (S.section) {
    case "downloads":
      content = `<div class="stack" style="gap:6px"><label for="outdir" class="eyebrow">Save to</label>
          <div class="row"><input id="outdir" class="input grow" readonly value="${esc(s.download_dir)}"><button class="btn big" data-action="browse-folder">Browse…</button></div></div>
        ${section("download", controls("download", false))}
        ${netSettings(s)}
        <div class="section"><div class="section-head"><span class="section-title">Clipboard</span></div>
          <label class="check"><input type="checkbox" data-setting="clip_watch" ${s.clip_watch ? "checked" : ""}>Collect links as I copy them</label>
          <div class="small muted" style="line-height:1.5">While Yanky is open, links you copy gather in a note above the queue so you can review and add them together. Nothing downloads on its own, and Yanky only looks at clipboard text that contains web links.</div></div>
        <div class="section"><div class="section-head"><span class="section-title">Archive lookup</span></div>
          <label class="check"><input type="checkbox" data-setting="archive_lookup" ${s.archive_lookup ? "checked" : ""}>Offer "Find archived copies" for private or deleted YouTube videos</label>
          <div class="small muted">Adds a button to videos that failed because they're gone. It only searches when you press it, and never downloads from an archive.</div>
          <label class="check"><input type="checkbox" data-setting="archive_ask" ${s.archive_ask ? "checked" : ""} ${s.archive_lookup ? "" : "disabled"}>Explain what is sent before the first lookup of each session</label>
          <label class="check"><input type="checkbox" data-setting="archive_remember" ${s.archive_remember ? "checked" : ""} ${s.archive_lookup ? "" : "disabled"}>Remember results between sessions <span class="muted">(found: 30 days, nothing found: 1 day)</span></label>
          <div class="row small muted" style="gap:10px"><span class="grow">Saved lookups are only video IDs and what the archives reported.</span><button class="btn" data-action="arch-clear">Clear saved lookups</button></div></div>
        ${section("quality_override", controls("quality_override", false))}
        ${section("audio", controls("audio", false))}
        <div class="section"><div class="section-head"><span class="section-title">Subtitles and chapters</span></div>${subsControls(s)}</div>`;
      break;
    case "cookies": content = section("cookies", controls("cookies", false)); break;
    case "notifications": content = section("notifications", controls("notifications", false), "Notifications & tray"); break;
    case "logging": content = section("logging", controls("logging", false)); break;
    case "ytdlp": content = section("ytdlp", controls("ytdlp", false), "yt-dlp & updates") +
      `<div class="small muted">yt-dlp breaks when sites change, so updating usually fixes sudden download errors.</div>`; break;
    case "about": {
      const u = s.update || {}, ub = S.updBusy;
      const status = ub === "check" ? `<span class="spin"></span>Looking…` : S.updMsg
        ? esc(S.updMsg) : u.available ? `<b style="color:var(--gold-hi)">v${esc(u.latest)} is available</b>`
        : u.checked_at ? `You're up to date · checked ${esc(ago(u.checked_at))}` : "Not checked yet";
      const updCard = `<div class="section"><div class="section-head"><span class="section-title">Yanky updates</span></div>
        <div class="row wrap" style="gap:10px"><span class="grow small muted" style="display:flex;gap:8px;align-items:center">${status}</span>
          <button class="btn" data-action="upd-check" ${ub ? "disabled" : ""}>Check for updates</button>
          ${u.available && u.can_self_update ? `<button class="btn primary" data-action="upd-install" ${ub ? "disabled" : ""}>${ub === "install" ? `<span class="spin"></span>Updating…` : "Update now"}</button>` : ""}</div>
        ${u.available ? `<ul style="margin:6px 0 0;padding-left:18px;color:var(--text2);display:flex;flex-direction:column;gap:4px">${(u.notes || []).map(n => `<li>${esc(n)}</li>`).join("")}</ul>
          ${u.can_self_update ? `<div class="small muted">Yanky restarts after updating. Downloads in progress pause and carry on afterwards.</div>` : `<div class="small muted">This copy updates through its installer. Download the new one from the project's releases page.</div>`}` : ""}
        <label class="check"><input type="checkbox" data-setting="auto_update_check" ${s.auto_update_check ? "checked" : ""}>Look for updates once a day <span class="muted">(only looks, never installs by itself)</span></label>
        ${u.backup && u.can_self_update ? `<div class="small muted">Before the last update this was v${esc(u.backup)}. <a data-action="upd-restore" role="button" tabindex="0" style="cursor:pointer">Go back to it</a></div>` : ""}</div>`;
      content = updCard + `<div class="section"><div class="row"><div class="logo big" aria-hidden="true"></div><div><div style="font-weight:700">Yanky v${esc(S.state.version)}</div><div class="small muted">yt-dlp with a queue and a face</div></div></div>
          <div class="row wrap small muted"><span class="selectable">Data folder: ${esc(S.state.app_dir)}</span><button class="btn" data-action="open-app-folder">Open</button></div>
          <div class="row wrap small muted"><span class="grow">Put Yanky on your desktop with its icon, instead of starting it from the .bat or .py.</span><button class="btn" data-action="create-shortcut">Create desktop shortcut</button></div>
          <div class="small muted">Archive lookup uses the free Find YouTube Video service by TheTechRobo (Apache 2.0). Yanky only calls its public web API and includes none of its code.</div>
          <div class="row wrap small muted"><span class="grow">Run the welcome steps again.</span><button class="btn" data-action="welcome">Show welcome again</button></div></div>
        ${S.state.changelog.map(c => `<div class="section"><div class="row"><span class="section-title">v${esc(c.version)}</span><span class="small muted">${esc(c.date)}</span></div>
          <ul style="margin:0;padding-left:18px;color:var(--text2);display:flex;flex-direction:column;gap:4px">${c.notes.map(n => `<li>${esc(n)}</li>`).join("")}</ul></div>`).join("")}`;
      break; }
  }
  if (s.tip_open && S.section !== "about") content = `<div class="tip">${ICON.pin}<span class="grow">Tip: pin the sections you use often. They show up under Quick options on the main screen. Use Customize there to pick more.</span><button class="btn" data-dismiss-tip>Got it</button></div>` + content;
  return `<div class="backdrop"><div class="modal settings ${S.setList ? "list" : "detail"}" role="dialog" aria-label="Settings">
    <div class="modal-head"><button class="btn icon-btn back-btn" data-setback aria-label="Back to settings list" style="width:32px;height:32px">&#8249;</button><span class="modal-title">Settings</span><button class="btn icon-btn" data-close aria-label="Close" style="width:32px;height:32px">${ICON.x}</button></div>
    <div class="settings-body">
      <nav class="nav" aria-label="Settings sections">
        ${navItem("downloads", "Downloads")}${navItem("cookies", "Cookies")}${navItem("notifications", "Notifications &amp; tray")}
        ${navItem("logging", "Logging")}${navItem("ytdlp", "yt-dlp &amp; updates")}${navItem("requirements", "Requirements", reqDot)}
        <div class="grow"></div>${navItem("about", "About &amp; changelog")}
      </nav>
      <div class="content">${content}</div>
    </div>
    <div class="modal-foot small muted"><span class="grow">Changes save to yanky_settings.json as you make them.</span><button class="btn big primary" data-close>Done</button></div>
  </div></div>`;
}

function readProfileForm() {
  if ($("pf-name") && S.importPreview) { S.importPreview.name = $("pf-name").value; S.importPreview.domains_text = $("pf-domains").value; }
  if ($("pf-other")) S.otherSite = $("pf-other").value;
  if ($("cookie-advanced")) S.advancedOpen = $("cookie-advanced").open;
}

function profileStatus(p) {
  const now = Date.now() / 1000;
  if (!p.exists) return ["bad", "File missing"];
  if (p.refreshing) return ["", "Refreshing…"];
  if (p.auth === false) return ["bad", "Signed out"];
  if (p.expires_at && p.expires_at < now) return ["bad", "Expired"];
  if (p.expires_at && p.expires_at - now < 7 * 86400) return ["warn", `Expires in ${Math.max(1, Math.ceil((p.expires_at - now) / 86400))} d`];
  if (p.auth === true) return ["good", "Signed in"];
  return ["", "Saved"];
}

function profileRows(compact) {
  const s = S.settings;
  if (!s.cookie_profiles.length) return `<div class="small muted">${compact ? "No sign-ins yet." : "Nothing saved yet. Sign in above, or import a cookies.txt below."}</div>`;
  return s.cookie_profiles.map((p, i) => {
    const [cls, label] = profileStatus(p);
    const needsSignin = p.auth === false || label === "Expired";
    const target = p.site || (p.domains.split(",")[0] || "").trim();
    const actions = compact ? "" : `
      ${p.source === "signin" && !needsSignin ? `<button class="btn" data-action="refresh-profile" data-index="${i}" ${p.refreshing ? "disabled" : ""} title="Re-read the cookies from Yanky's saved session">Refresh</button>` : ""}
      ${needsSignin && target ? `<button class="btn primary" data-action="signin" data-target="${esc(target)}">Sign in again</button>` : ""}
      <button class="btn icon-btn" data-action="remove-profile" data-index="${i}" aria-label="Remove ${esc(p.name)}">${ICON.x}</button>`;
    return `<div class="profile">
      <div class="grow" style="min-width:0"><div class="row" style="gap:8px"><span style="font-weight:600" class="ellipsis">${esc(p.name)}</span><span class="badge ${cls}">${p.refreshing ? `<span class="spin" style="width:10px;height:10px;border-width:2px"></span>` : ""}${esc(label)}</span></div>
        ${compact ? "" : `<div class="small muted ellipsis">${esc(p.domains)} · ${p.source === "signin" ? "signed in with Yanky" : "imported"}${p.captured_at ? " " + ago(p.captured_at) : ""}</div>`}</div>
      ${actions}</div>`;
  }).join("");
}

function cookiesFull() {
  const s = S.settings, plain = S.state.plaintext_cookies || [], pv = S.importPreview;
  const sites = S.state.signin_sites || [];
  const busy = S.signin && ["open", "saving"].includes(S.signin.status);
  let html = `<div class="signin-card">
      <div style="font-weight:600">Sign in</div>
      <div class="small muted">Log in once in a Yanky window. Yanky saves the cookies and encrypts them for you. No extension, no exporting, and your browser can stay open.</div>
      <div class="row wrap">
        ${sites.map(x => `<button class="btn big" data-action="signin" data-target="${esc(x.key)}" ${busy ? "disabled" : ""}>Sign in to ${esc(x.label)}</button>`).join("")}
        <button class="btn big" data-action="signin-other-toggle" ${busy ? "disabled" : ""} aria-expanded="${S.showOther}">Other site…</button>
      </div>
      ${S.showOther ? `<div class="row"><input id="pf-other" class="input grow" placeholder="Site address, e.g. vimeo.com" value="${esc(S.otherSite)}" aria-label="Site to sign in to"><button class="btn big primary" data-action="signin-other" ${busy ? "disabled" : ""}>Open sign-in</button></div>
        <div class="small muted">For other sites, log in, then press "I'm signed in" in the bar at the top of Yanky.</div>` : ""}
    </div>

    <div class="row"><span style="font-weight:600" class="grow">Saved sign-ins</span>${s.cookie_profiles.length > 1 ? `<button class="btn" data-action="clear-profiles">Remove all</button>` : ""}</div>
    <div class="small muted" style="margin-top:-4px">Used by themselves when a link's site matches (youtu.be counts as YouTube, twitter.com as X). If a download says you're signed out, Yanky refreshes a Yanky sign-in and retries once.</div>
    <div class="stack" style="gap:6px">${profileRows(false)}</div>`;

  // --- import
  html += `<div class="row" style="margin-top:6px"><span style="font-weight:600">Import a cookies.txt</span><span class="small muted">if you already have one</span></div>`;
  if (pv) {
    html += `<div class="section" style="gap:8px">
      <div class="small" style="color:var(--text2)">${esc(pv.file || "Dropped file")}: ${pv.count} cookie${pv.count === 1 ? "" : "s"} for ${esc(pv.domains.slice(0, 3).join(", "))}${pv.domains.length > 3 ? "…" : ""}</div>
      ${pv.warning ? `<div class="small" style="color:var(--gold-hi)">${esc(pv.warning)}</div>` : pv.auth ? `<div class="small" style="color:var(--good)">Looks signed in.</div>` : ""}
      <div class="field">
        <label for="pf-name" class="small muted">Name</label><input id="pf-name" class="input" value="${esc(pv.name)}">
        <label for="pf-domains" class="small muted">Used for</label><input id="pf-domains" class="input" value="${esc(pv.domains_text)}">
      </div>
      ${S.profileError ? `<div class="form-error">${esc(S.profileError)}</div>` : ""}
      <div class="row" style="justify-content:flex-end"><button class="btn big" data-action="import-cancel">Cancel</button><button class="btn big primary" data-action="import-add">Encrypt and add</button></div>
    </div>`;
  } else {
    html += `<div class="dropzone">Drop a cookies.txt anywhere on Yanky, or <button class="btn" data-action="browse-import">choose a file…</button>
      <div class="small muted" style="margin-top:4px">The name and sites are filled in from the file.</div></div>`;
  }
  if (S.lastImport) {
    html += `<div class="section" style="background:var(--gold-bg2);border-color:#6B5427;gap:6px;flex-direction:row;align-items:center">
      <span class="grow small" style="color:var(--gold-hi)">Added ${esc(S.lastImport.name)}. The original ${esc(S.lastImport.path.split(/[\\/]/).pop())} still holds your login in plain text.</span>
      <button class="btn" data-action="delete-txt" data-path="${esc(S.lastImport.path)}">Delete it</button><button class="btn icon-btn" data-action="dismiss-last" aria-label="Keep it">${ICON.x}</button></div>`;
  }
  if (plain.length) {
    html += `<div class="section" style="background:var(--gold-bg2);border-color:#6B5427;gap:6px">
      <div class="small" style="color:var(--gold-hi)">Unencrypted cookie files next to Yanky. Import each one, then delete it:</div>
      ${plain.map(p => {
        const done = S.imported[p];
        return `<div class="row small"><span class="grow ellipsis selectable" style="color:var(--text2)">${esc(p.split(/[\\/]/).pop())}</span>
          ${done ? `<span style="color:var(--good)">Imported as ${esc(done)}</span><button class="btn" data-action="delete-txt" data-path="${esc(p)}">Delete .txt</button>`
                 : `<button class="btn" data-action="import-plain" data-path="${esc(p)}">Import</button>`}</div>`;
      }).join("")}</div>`;
  }

  // --- advanced
  html += `<details class="guide" ${S.advancedOpen ? "open" : ""} id="cookie-advanced"><summary>Advanced: fallback browser or file</summary>
      <div class="stack" style="margin-top:10px">
        <div class="small muted">Only used when no saved sign-in matches the link.</div>
        <div class="row wrap"><label class="row small muted">Browser
          <select class="select" style="height:30px" data-setting="cookies_browser">${S.state.browsers.map(b => `<option ${s.cookies_browser === b ? "selected" : ""}>${b}</option>`).join("")}</select></label>
          <span class="small muted">Chrome/Edge 127+ usually fail here, and the browser must be closed.</span></div>
        <div class="row"><input class="input grow" readonly placeholder="No fallback file" value="${esc(s.cookies_path)}" aria-label="Fallback cookies file"><button class="btn big" data-action="browse-fallback">Browse…</button>${s.cookies_path ? `<button class="btn big" data-action="clear-fallback">Clear</button>` : ""}</div>
        <div class="small muted">Getting a cookies.txt by hand: install "Get cookies.txt LOCALLY" or "Cookie-Editor" (export as Netscape, not JSON), log in to the site, export while on it, then import it above.</div>
      </div></details>`;
  return html;
}

