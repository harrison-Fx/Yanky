function renderSignin() {
  const bar = $("signin-bar"), st = S.signin;
  if (!st || S.signinHidden === st.id + ":" + st.status || st.status === "cancelled") { bar.classList.add("hidden"); return; }
  bar.classList.remove("hidden");
  let html;
  if (st.status === "open") {
    html = `<span class="spin"></span><div class="grow"><div><b>Sign in to ${esc(st.label)}</b> in the window that just opened.
        ${st.site ? "Yanky saves it by itself once you're in." : `Log in, then press "I'm signed in".`}</div>
        ${st.message ? `<div class="small" style="color:var(--gold-hi)">${esc(st.message)}</div>` : ""}</div>
      <button class="btn" id="si-done">I'm signed in</button><button class="btn" id="si-cancel">Cancel</button>`;
  } else if (st.status === "saving") {
    html = `<span class="spin"></span><span class="grow">Saving your ${esc(st.label)} sign-in…</span>`;
  } else {
    html = `${ICON.ok}<span class="grow">${esc(st.message)}</span><button class="btn icon-btn" id="si-hide" aria-label="Dismiss">${ICON.x}</button>`;
  }
  bar.className = "signin-bar" + (st.status === "saved" ? " done" : "");
  bar.innerHTML = html;
  $("si-done")?.addEventListener("click", async () => { const r = await call("sign_in_done"); if (r && !r.ok && r.error) toast(r.error, true); });
  $("si-cancel")?.addEventListener("click", () => call("sign_in_cancel"));
  $("si-hide")?.addEventListener("click", () => { S.signinHidden = st.id + ":" + st.status; renderSignin(); });
}

function onSigninUpdate(prev, st) {
  if (!st) return;
  const changed = !prev || prev.id !== st.id || prev.status !== st.status || prev.message !== st.message;
  if (!changed) return;
  if (st.status === "saved" && prev?.status !== "saved") {
    toast(st.message);
    setTimeout(() => { if (S.signin?.id === st.id && S.signin.status === "saved") { S.signinHidden = st.id + ":saved"; renderSignin(); } }, 6000);
  }
  if (st.status === "cancelled" && prev?.status === "open" && prev?.id === st.id) toast(st.message || "Sign-in cancelled");
  renderSignin();
  if (S.modal === "settings") renderModal();
}

async function refreshPlaintextList() {
  const st = await call("get_state");
  if (st) S.state = st;
}

async function previewDroppedFile(file) {
  if (file.size > 5 * 1024 * 1024) { toast("That file is too big to be a cookies.txt.", true); return; }
  const text = await file.text();
  const r = await call("inspect_cookie_text", text);
  if (!r) return;
  if (!r.ok) { toast(r.error, true); return; }
  S.importPreview = {...r, text, file: file.name};
  S.profileError = "";
  S.section = "cookies";
  openModal("settings");
}

function bindDragDrop() {
  const hasFiles = e => [...(e.dataTransfer?.types || [])].some(t => t === "Files" || t === "text/uri-list" || t === "text/plain");
  document.addEventListener("dragover", e => { if (hasFiles(e)) { e.preventDefault(); document.body.classList.add("dragging"); } });
  document.addEventListener("dragleave", e => { if (!e.relatedTarget) document.body.classList.remove("dragging"); });
  document.addEventListener("drop", async e => {
    e.preventDefault();
    document.body.classList.remove("dragging");
    const f = e.dataTransfer.files?.[0];
    if (f) { previewDroppedFile(f); return; }
    // a link dragged from a browser goes straight into the queue
    const text = (e.dataTransfer.getData("text/uri-list") || e.dataTransfer.getData("text/plain") || "").trim().split(/\s+/)[0];
    if (/^https?:\/\//.test(text)) { const err = await addUrls([text]); if (err) toast(err, true); else if (!reviewFlow()) toast("Added to the queue"); }
  });
}

function subsControls(s) {
  const off = !s.subs_enabled;
  return `<label class="check"><input type="checkbox" data-setting="subs_enabled" ${s.subs_enabled ? "checked" : ""}><span>Save subtitles with videos <span class="muted">(uses the captions a video already has; nothing is generated)</span></span></label>
    <div class="row wrap small muted" style="gap:10px;padding-left:24px">
      <label class="row" style="gap:6px">As
        <select class="select" style="height:28px" data-setting="subs_mode" aria-label="How to save subtitles" ${off ? "disabled" : ""}>
          <option value="embed" ${s.subs_mode === "embed" ? "selected" : ""}>Embedded in the video</option>
          <option value="file" ${s.subs_mode === "file" ? "selected" : ""}>Separate .srt file</option>
          <option value="both" ${s.subs_mode === "both" ? "selected" : ""}>Both</option></select></label>
      <label class="row" style="gap:6px">Languages
        <input class="input" style="height:28px;width:110px" data-setting="subs_langs" value="${esc(s.subs_langs)}" aria-label="Subtitle languages" ${off ? "disabled" : ""} placeholder="en, ms"></label></div>
    <label class="check ${off ? "dim" : ""}" style="padding-left:24px"><input type="checkbox" data-setting="subs_auto" ${s.subs_auto ? "checked" : ""} ${off ? "disabled" : ""}><span>Also use auto-generated captions <span class="muted">(often rough, and can get rate-limited)</span></span></label>
    <label class="check"><input type="checkbox" data-setting="chapters_embed" ${s.chapters_embed ? "checked" : ""}><span>Embed chapter markers <span class="muted">(when the video has them)</span></span></label>
    <div class="small muted">Video downloads only. A video without a chosen language is skipped quietly, not treated as an error.</div>`;
}
function subsIntroModal() {
  return `<div class="backdrop"><div class="modal wel" role="dialog" aria-label="Subtitles and chapters" style="width:500px">
    <div class="modal-head" style="flex-direction:column;align-items:flex-start;gap:2px;padding:18px 24px 12px"><span class="modal-title" style="font-size:17px">Subtitles and chapters now come with your videos</span>
      <span class="small muted">Yanky can embed a video's own captions and chapter list into the file. Both are on to start with. Pick what suits you:</span></div>
    <div class="wel-body">${subsControls(S.settings)}
      <div class="small muted">You can change these any time in Settings › Downloads. This is only shown once.</div></div>
    <div class="modal-foot" style="padding:12px 24px;justify-content:flex-end"><button class="btn big primary" data-close>Done</button></div>
  </div></div>`;
}
function updPopModal() {
  const u = S.settings.update || {};
  return `<div class="backdrop"><div class="modal wel" role="dialog" aria-label="Update available" style="width:480px">
    <div class="modal-head" style="flex-direction:column;align-items:flex-start;gap:2px;padding:18px 24px 12px"><span class="modal-title" style="font-size:17px">Yanky v${esc(u.latest)} is available</span>
      <span class="small muted">You're on v${esc(S.state.version)}.</span></div>
    <div class="wel-body"><ul style="margin:0;padding-left:18px;color:var(--text2);display:flex;flex-direction:column;gap:5px">${(u.notes || []).map(n => `<li>${esc(n)}</li>`).join("")}</ul>
      <div class="small muted">${u.can_self_update ? "Yanky restarts after updating. Downloads in progress pause and carry on afterwards." : "This copy updates through its installer. Download the new one from the project's releases page."}</div></div>
    <div class="modal-foot" style="padding:12px 24px;justify-content:flex-end"><button class="btn big" data-close>${u.can_self_update ? "Later" : "OK"}</button>
      ${u.can_self_update ? `<button class="btn big primary" id="updpop-go">Update now</button>` : ""}</div>
  </div></div>`;
}
function maybeSubsIntro() {
  if (S.settings?.subs_intro === false || S.modal === "subsintro") return;
  setTimeout(() => { if (!S.modal && !S.review) openModal("subsintro"); }, 600);
}
function maybeUpdatePopup() {
  const u = S.settings?.update;
  if (!u?.popup || S.modal || S.review || S.updPopShown === u.latest) return;
  S.updPopShown = u.latest; openModal("updpop");
}
async function installUpdateNow() {
  S.updBusy = "install"; S.updMsg = ""; if (S.modal === "settings") renderModal();
  const r = await call("install_update");
  if (r?.ok) { S.updMsg = "Updated. Restarting…"; document.body.insertAdjacentHTML("beforeend", `<div class="backdrop" style="z-index:50"><div class="modal confirm"><div class="pad row" style="padding:20px"><span class="spin"></span>Restarting Yanky…</div></div></div>`); return; }
  S.updBusy = ""; S.updMsg = r?.error || "The update didn't finish."; if (r?.update) S.settings.update = r.update;
  if (S.modal === "settings") renderModal(); else toast(S.updMsg, true);
}

