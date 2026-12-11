function welcomeModal() {
  const W = S.wel || (S.wel = {step: 1, details: false, busy: false, style: ""});
  const r = S.req, req = r ? r.items.filter(i => i.group === "required") : [];
  const missing = req.filter(i => i.level === "error");
  const dots = `<div class="dots" aria-label="Step ${W.step} of 3">${[1, 2, 3].map(n => `<i class="${n === W.step ? "on" : ""}"></i>`).join("")}</div>`;
  let title, sub, body, primary;
  if (W.step === 1) {
    title = "Welcome to Yanky"; sub = "First, a quick look at what Yanky needs to download things.";
    body = !r ? `<div class="row"><span class="spin"></span>Checking…</div>` : `<div class="welcome-steps" style="padding:0">${req.map(i => `<span class="step ${i.level === "error" ? "bad" : "good"}">${i.level === "error" ? ICON.bad : ICON.ok}${esc(i.name)}</span>`).join("")}</div>
      <div class="small muted">${missing.length ? `${missing.length} of ${req.length} required pieces missing. Yanky can fetch them for you.` : "Everything required is ready."}</div>
      ${missing.length ? `<div class="row"><button class="btn big primary" data-wel="setup" ${W.busy ? "disabled" : ""}>${W.busy ? `<span class="spin"></span>Setting up…` : "Set up everything"}</button></div>` : ""}
      <a role="button" tabindex="0" data-wel="details" class="small">${W.details ? "Hide details" : "Show details"}</a>
      ${W.details && r ? r.items.filter(i => !i.dismissed).map(i => `<div class="req-row ${i.level === "error" || i.level === "warn" ? i.level : ""}">${{ok: ICON.ok, error: ICON.bad, warn: ICON.warn, off: ICON.off}[i.level]}<span class="req-name">${esc(i.name)}</span><span class="req-detail selectable">${esc(i.detail)}</span></div>`).join("") : ""}`;
    primary = missing.length ? "Continue anyway" : "Next";
  } else if (W.step === 2) {
    title = "How do you like to work?"; sub = "A starting point only. Everything is changeable later in Settings.";
    body = `<div class="row" style="gap:14px;align-items:stretch" role="radiogroup" aria-label="How do you like to work?">
      <button class="card-pick grow ${W.style === "simple" ? "on" : ""}" role="radio" aria-checked="${W.style === "simple"}" data-wel="style" data-style="simple"><span class="tick">${ICON.tick}</span><span class="ic">${ICON.bolt}</span><b>Just download things</b><span class="d">Paste a link and it starts right away. Quality and Video | Audio stay on the main screen.</span></button>
      <button class="card-pick grow ${W.style === "control" ? "on" : ""}" role="radio" aria-checked="${W.style === "control"}" data-wel="style" data-style="control"><span class="tick">${ICON.tick}</span><span class="ic">${ICON.sliders}</span><b>I want control</b><span class="d">Paste a link, review quality, format and playlist items first. All quick options stay on the main screen.</span></button></div>
      <div class="pick-hint">${W.style ? "Good. You can change this any time in Settings." : "Pick one to continue."}</div>`;
    primary = "Next";
  } else {
    title = "Where should downloads go?"; sub = "Pick a folder, and paste a first link if you have one.";
    body = `<div class="row"><input class="input grow" readonly value="${esc(S.settings.download_dir)}"><button class="btn big" data-action="browse-folder">Browse…</button></div>
      <input id="wel-url" class="input" placeholder="Paste a link to start (optional)" value="${esc(W.url || "")}" autocomplete="off" spellcheck="false">`;
    primary = W.url?.trim() ? "Start downloading" : "Start using Yanky";
  }
  return `<div class="backdrop"><div class="modal wel" role="dialog" aria-label="Welcome">
    <div class="modal-head" style="flex-direction:column;align-items:flex-start;gap:2px;padding:18px 24px 12px"><span class="modal-title" style="font-size:17px">${title}</span><span class="small muted">${sub}</span></div>
    <div class="wel-body">${body}</div>
    <div class="modal-foot" style="padding:12px 24px">${dots}<a role="button" tabindex="0" data-wel="skip" class="small muted" style="margin-left:14px;text-decoration:underline">Skip setup</a><div class="grow"></div>
      ${W.step > 1 ? `<button class="btn big" data-wel="back">Back</button>` : ""}<button class="btn big primary" data-wel="next" ${W.step === 2 && !W.style ? "disabled" : ""}>${primary}</button></div>
  </div></div>`;
}
async function welcomeDo(act, d) {
  const W = S.wel;
  if (act === "details") { W.details = !W.details; renderModal(); }
  else if (act === "back") { W.step--; renderModal(); }
  else if (act === "skip") closeModal();
  else if (act === "style") {
    W.style = d.style; const r = await call("apply_style", d.style); if (r?.ok) S.settings = r.settings; renderModal();
  } else if (act === "next") {
    if (W.step === 2 && !W.style) return;
    if (W.step < 3) { W.step++; renderModal(); return; }
    const u = (W.url || "").trim(); closeModal();
    if (/^https?:\/\//.test(u)) { const err = await addUrls([u]); if (err) toast(err, true); }
  } else if (act === "setup") {
    W.busy = true; renderModal();
    for (const it of (S.req?.items || []).filter(i => i.group === "required" && i.level === "error")) {
      const a = it.actions.find(x => x.primary && !["open_cookies", "locate_ffmpeg"].includes(x.id)) || it.actions.find(x => !["open_cookies", "locate_ffmpeg"].includes(x.id));
      if (a) { const r = await call("run_action", a.id); if (r && !r.ok && !r.cancelled) toast(r.error, true); }
    }
    await recheck(); W.busy = false; renderModal();
  }
}

/* The grouped list of what Yanky needs: shared by the launch check window and Settings > Requirements. */
function reqGroups(r) {
  const groups = [["required", "Required"], ["optional", "Optional"], ["files", "Yanky's files"]];
  const taskKey = (it) => it.id === "ejs" ? (S.tasks.deno && (S.tasks.deno.running || !S.tasks["yt-dlp"]?.running) ? "deno" : "yt-dlp")
    : ({ "yt-dlp": "yt-dlp", ffmpeg: "ffmpeg", tray: "tray", winotify: "winotify" })[it.id];
  let body = "";
  for (const [g, label] of groups) {
    const items = r.items.filter(i => i.group === g);
    if (!items.length) continue;
    body += `<div class="eyebrow" style="padding:12px 0 4px">${label}</div>`;
    for (const it of items) {
      const t = S.tasks[taskKey(it)];
      if (it.dismissed) {
        body += `<div class="req-row dimmed">${ICON.off}<span class="req-name">${esc(it.name)}</span><span class="req-detail">Hidden: ${esc(it.detail)}</span>
          <button class="btn" data-dismiss="${esc(it.id)}" data-on="0">Show again</button></div>`;
        continue;
      }
      const icon = {ok: ICON.ok, error: ICON.bad, warn: ICON.warn, off: ICON.off}[it.level];
      let actions;
      if (t?.running) actions = `<span class="spin"></span><span class="small muted">${t.key === "ffmpeg" || t.key === "deno" ? "Installing… (can take a minute)" : "Working…"}</span>`;
      else actions = it.actions.map(a => `<button class="btn ${a.primary ? "primary" : it.level === "error" ? "bad" : ""}" data-action="req" data-req="${esc(a.id)}">${esc(a.label)}</button>`).join("")
        + (it.dismissable ? `<button class="btn" data-dismiss="${esc(it.id)}" data-on="1" title="Hide this until it changes">Ignore</button>` : "");
      body += `<div class="req-row ${it.level === "error" || it.level === "warn" ? it.level : ""}">${icon}<span class="req-name">${esc(it.name)}</span><span class="req-detail selectable" title="${esc(it.detail)}">${esc(it.detail)}</span>${actions}</div>`;
      if (t && (t.running || t.ok === false)) body += `<div class="task-out selectable">${esc(t.tail.join("\n") || "Starting pip…")}</div>`;
      if (it.id === "ffmpeg" && it.level !== "ok" && !r.winget) body += `<div class="small muted" style="margin:2px 0 6px 28px">Quickest fix on Windows 10/11: run <span class="selectable" style="font-family:var(--mono);color:var(--text2)">winget install Gyan.FFmpeg</span> in a terminal, then Check again. Or use Locate… to point Yanky at an ffmpeg.exe you already have.</div>`;
    }
  }
  return body;
}
function reqFoot(r) {
  const foot = r.overall === "error" ? "You can still open Yanky: jobs that need what's missing will fail with a hint."
    : r.overall === "warn" ? "Everything required is there. Some things could be better." : "Everything Yanky needs is in place.";
  const saved = `ffmpeg verified ${ago(r.ffmpeg_verified_at)} \u00b7 yt-dlp version checked ${ago(r.latest_checked_at)}`;
  return {foot, saved};
}
const REQ_SUB = "Quick checks run every launch. Slow ones are remembered: ffmpeg until its file changes, the newest yt-dlp version once a day.";
const reqSaved = (r, saved) => `${S.checking ? "Checking\u2026" : "Saved results: " + saved}${r.hidden ? ` \u00b7 ${r.hidden} hidden` : ""}`;
/* Settings > Requirements: the same list as a page, like the other sections (no second window to close). */
function requirementsPage() {
  const r = S.req;
  if (!r) return `<div class="section"><div class="row"><span class="spin"></span>Checking\u2026</div></div>`;
  const {foot, saved} = reqFoot(r);
  return `<div class="section"><div class="section-head"><span class="section-title">What Yanky needs</span></div>
    <div class="small muted lh15">${REQ_SUB}</div><div class="req-page">${reqGroups(r)}</div>
    <div class="row wrap g10"><div class="grow small muted"><div>${foot}</div><div class="c-faint">${reqSaved(r, saved)}</div></div>
      <button class="btn" id="recheck" ${S.checking ? "disabled" : ""}>${S.checking ? `<span class="spin"></span>Checking\u2026` : "Check again"}</button></div></div>`;
}

function checkModal() {
  const r = S.req;
  if (!r) return `<div class="backdrop"><div class="modal check-modal"><div class="pad row"><span class="spin"></span>Checking…</div></div></div>`;
  const welcome = S.firstRun;
  let body = "";
  if (welcome) {
    const required = r.items.filter(i => i.group === "required");
    const ready = required.filter(i => i.level !== "error").length;
    body += `<div class="welcome-steps">${required.map(i => `<span class="step ${i.level === "error" ? "bad" : "good"}">${i.level === "error" ? ICON.bad : ICON.ok}${esc(i.name)}</span>`).join("")}</div>
      <div class="small muted" style="margin:2px 0 6px">${ready === required.length ? "Everything required is ready." : `${required.length - ready} of ${required.length} required pieces still missing. Fix them below, or carry on and fix them later.`}</div>`;
  }
  body += reqGroups(r);
  const {foot, saved} = reqFoot(r);
  const title = welcome ? "Welcome to Yanky" : "What Yanky needs";
  const sub = welcome
    ? "A quick look at what Yanky needs. The full check only runs now: after this, Yanky remembers the results and only rechecks what changed."
    : REQ_SUB;
  const primary = welcome ? (r.overall === "error" ? "Continue anyway" : "Start using Yanky") : (r.overall === "ok" ? "Done" : "Open Yanky");
  return `<div class="backdrop"><div class="modal check-modal" role="dialog" aria-label="${title}">
    <div class="modal-head" style="flex-direction:column;align-items:flex-start;gap:2px;padding:16px 22px 12px">
      <span class="modal-title" style="font-size:16px">${title}</span>
      <span class="small muted">${sub}</span></div>
    <div class="req-body">${body}</div>
    <div class="modal-foot" style="padding:12px 22px;align-items:flex-end"><div class="grow small muted"><div>${foot}</div><div style="color:var(--faint);margin-top:2px">${reqSaved(r, saved)}</div></div>
      <button class="btn big" id="recheck" ${S.checking ? "disabled" : ""}>${S.checking ? `<span class="spin"></span>Checking…` : "Check again"}</button><button class="btn big primary" data-close>${primary}</button></div>
  </div></div>`;
}
