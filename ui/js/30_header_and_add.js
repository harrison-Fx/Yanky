/* ------------------------------------------------------------------ */
/* Header + static bindings                                            */
/* ------------------------------------------------------------------ */
function renderUpdChip() {
  const u = S.settings.update, c = $("upd-chip");
  if (!c) return;
  c.classList.toggle("hidden", !u?.available);
  if (u?.available) { c.className = "chip upd"; c.textContent = "Update to v" + u.latest; }
}
function renderHeader() {
  renderUpdChip();
  $("folder-label").textContent = S.settings.download_dir;
  $("folder-btn").title = "Saving to " + S.settings.download_dir + " (click to change)";
}

function renderChip() {
  const r = S.req, chip = $("req-chip");
  if (!r) return;
  chip.className = "chip " + (r.overall === "ok" ? "" : r.overall);
  const color = r.overall === "ok" ? "var(--good)" : r.overall === "warn" ? "var(--gold)" : "var(--bad)";
  chip.innerHTML = `${S.checking ? `<span class="spin" style="width:10px;height:10px;border-width:2px"></span>` : `<span class="dot" style="background:${color}"></span>`}<span>${esc(r.summary)}${r.overall === "ok" ? "" : " · Check requirements"}</span>`;
}

function bindStatic() {
  $("add-btn").onclick = addFromInput;
  $("url").addEventListener("keydown", e => { if (e.key === "Enter") addFromInput(); });
  $("url").addEventListener("input", () => $("url-error").classList.add("hidden"));
  $("upd-chip").onclick = () => { S.section = "about"; openModal("settings"); };
  $("folder-btn").onclick = async () => { const p = await call("browse_folder"); if (p) { S.settings.download_dir = p; renderHeader(); renderModal(); } };
  $("lib-btn").onclick = openLibrary;
  $("settings-btn").onclick = () => { S.setList = true; openModal("settings"); };
  $("req-chip").onclick = () => openModal("check");
  $("clear-log").onclick = async () => { await call("clear_log"); $("log").innerHTML = ""; };
  $("pause-all").onclick = async () => {
    const anyActive = S.jobs.some(j => ["downloading", "queued", "resolving"].includes(j.state));
    await call(anyActive ? "pause_all" : "resume_all");
  };
  $("clear-finished").onclick = () => call("clear_finished");
  $("start-held").onclick = async () => { await call("hold_start_all"); const r = await call("poll", S.logSeq, S.reqRev, S.settingsRev); if (r) { applyPoll(r); renderQueue(); } };
  $("clip-add").onclick = async () => { const u = $("clip").dataset.url; hideClip(u); const err = await addUrls([u]); if (err) toast(err, true); };
  $("clip-add").onkeydown = e => { if (e.key === "Enter") $("clip-add").click(); };
  $("clip-dismiss").onclick = () => hideClip($("clip").dataset.url);
  $("queue").addEventListener("click", onQueueClick);
  window.addEventListener("focus", checkClipboard);
  document.addEventListener("keydown", e => {
    if (e.key === "Escape" && GR && GR.mode !== "scanning") { closeGrab(); return; }
    if (e.key === "Escape" && S.review) { closeReview(); return; }
    if (e.key === "Escape" && IN) { closeIntake(); return; }
    if (e.key === "Escape" && LB && !S.review) { if (LB.menu) { LB.menu = null; renderLibMenu(); } else closeLibrary(); return; }
    if (e.key === "Escape" && !S.modal && OV.id != null) { if (OV.menu) { OV.menu = null; renderMenu(); } else closeItems(); return; }
    if (e.key === "Escape" && S.modal) { if (S.confirm) { S.confirm = null; renderModal(); } else closeModal(); }
  });
  checkClipboard();
}

/* ------------------------------------------------------------------ */
/* Adding links                                                        */
/* ------------------------------------------------------------------ */
const reviewFlow = () => S.settings?.paste_flow === "review";
const holdFlow = () => S.settings?.paste_flow === "hold";
async function addUrls(urls) {
  if ((reviewFlow() || (holdFlow() && S.session.playlist)) && urls.length === 1) return await openReview(urls[0]);
  let err = "";
  for (const u of urls) {
    const r = await call("add_url", u, holdFlow() ? {hold: true} : undefined);
    if (r && !r.ok) err = r.error;
    else if (r?.subs_intro) maybeSubsIntro();
  }
  return err;
}

async function addFromInput() {
  const raw = $("url").value.trim();
  const urls = raw.split(/\s+/).filter(Boolean);
  if (!urls.length) { showUrlError("Paste a link first."); return; }
  if (urls.length > 1) { const e2 = await openIntake(urls, "your paste"); if (e2) showUrlError(e2); return; }
  const err = await addUrls(urls);
  if (err) showUrlError(err);
  else if (!((reviewFlow() || (holdFlow() && S.session.playlist)) && urls.length === 1)) { if ($("url").value.trim() === raw) $("url").value = ""; hideClip(urls[0]); }
}

/* ---- Review first ---- */

