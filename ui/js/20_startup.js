/* ------------------------------------------------------------------ */
/* Startup                                                             */
/* ------------------------------------------------------------------ */
window.addEventListener("pywebviewready", init);
if (window.pywebview && window.pywebview.api && typeof window.pywebview.api.bootstrap === "function") init();
// If the bridge never shows up (e.g. the page was opened in a normal browser), say so instead of spinning forever
setTimeout(() => { if (!api) $("splash-msg").textContent = "Waiting for Yanky's engine… open Yanky with yanky_web.py, not the HTML file directly."; }, 6000);

async function init() {
  if (api) return;
  api = window.pywebview.api;
  // One round trip: state, saved requirement results, current queue and log
  const b = await call("bootstrap");
  if (!b) { $("splash-msg").textContent = "Yanky's engine didn't answer. Restart it with --console to see why."; return; }
  const st = b.state;
  S.state = st; S.settings = st.settings; S.session = st.session; S.firstRun = b.first_run;
  bindDragDrop();
  $("version").textContent = "v" + st.version;
  applyPoll(b.poll);
  renderHeader(); renderQuick(); renderQueue();
  bindStatic();
  hideSplash();
  if (b.first_run) { S.wel = {step: 1, details: false, busy: false, style: ""}; openModal("welcome"); }
  else if (b.open_check) openModal("check");
  pollLoop();
}

function hideSplash() {
  const sp = $("splash");
  sp.classList.add("out");
  setTimeout(() => sp.remove(), 250);
}

function applyPoll(r) {
  S.jobs = r.jobs;
  const prevSignin = S.signin;
  S.signin = r.signin;
  onSigninUpdate(prevSignin, r.signin);
  if (r.settings) {
    const first = S.settingsRev === -1;
    S.settings = r.settings; S.settingsRev = r.settings_rev;
    if (!first) { renderQuick(); renderHeader(); if (S.modal === "settings") renderModal(); maybeUpdatePopup(); }
  }
  appendLogs(r.logs);
  S.checking = r.checking;
  if (r.req) {
    S.req = r.req; S.reqRev = r.req_rev;
    renderChip();
    if (S.modal === "check") renderModal();
  }
}

async function pollLoop() {
  const r = await call("poll", S.logSeq, S.reqRev, S.settingsRev);
  if (r) {
    const wasChecking = S.checking;
    applyPoll(r);
    const finished = Object.keys(r.tasks).filter(k => S.tasks[k]?.running && !r.tasks[k].running);
    S.tasks = r.tasks;
    renderQueue();
    if (OV.id != null) { renderItems(); if (Date.now() - OV.last > 700) refreshItems(); }
    if (wasChecking !== S.checking) renderChip();
    if (finished.length) {
      const st = await call("get_state");
      if (st) { S.state = st; renderQuick(); }
      for (const k of finished) toast(r.tasks[k].ok ? `${r.tasks[k].label}: done` : `${r.tasks[k].label}: failed (see details)`, !r.tasks[k].ok);
    }
    // keep spinners / pip output live while an install runs
    if (finished.length || Object.values(S.tasks).some(t => t.running)) rerender();
    else if (S.modal === "check" && wasChecking !== S.checking) renderModal();
  }
  // Quick while something is happening, relaxed when idle or hidden: no point redrawing an empty queue 3 times a second
  const busy = S.modal || OV.id != null || S.checking || Object.values(S.tasks).some(t => t.running)
    || S.jobs.some(j => ["downloading", "resolving", "queued"].includes(j.state));
  setTimeout(pollLoop, document.hidden ? 2000 : busy ? 300 : 800);
}

async function recheck() {
  S.checking = true; renderChip(); if (S.modal === "check") renderModal();
  const r = await call("check_requirements", true);
  S.checking = false;
  if (r) { S.req = r; renderChip(); }
  if (S.modal === "check") renderModal();
}

function ago(ts) {
  if (!ts) return "never";
  const s = Math.max(0, Date.now() / 1000 - ts);
  if (s < 60) return "just now";
  if (s < 3600) return Math.round(s / 60) + " min ago";
  if (s < 86400) return Math.round(s / 3600) + " h ago";
  return Math.round(s / 86400) + " d ago";
}

