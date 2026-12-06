/* ------------------------------------------------------------------ */
/* Modals                                                              */
/* ------------------------------------------------------------------ */
function openModal(which) { S.modal = which; S.confirm = null; renderModal(); }
function closeModal() {
  if (S.modal === "updpop") { call("dismiss_update_popup").then(r => { if (r?.update) { S.settings.update = r.update; renderUpdChip(); } }); }
  if (S.modal === "subsintro") { call("dismiss_subs_intro").then(r => { if (r?.settings) S.settings = r.settings; }); }
  if (S.modal === "check" || S.modal === "welcome") { call("acknowledge_requirements"); S.firstRun = false; }
  S.modal = null; S.confirm = null; $("modal-root").innerHTML = ""; renderQuick();
}

function askConfirm(title, body, okLabel, onOk) {
  S.confirm = {title, body, okLabel, onOk};
  renderModal();
}

function enterOnce(root, wasEmpty) { if (wasEmpty) root.querySelector(".backdrop")?.classList.add("enter"); }
function renderModal() {
  const root = $("modal-root");
  if (!S.modal) { root.innerHTML = ""; return; }
  // keep typed text + scroll when re-rendering
  readProfileForm();
  const prevScroll = root.querySelector(".content, .req-body")?.scrollTop || 0;
  const focusId = document.activeElement?.id;

  let inner = S.modal === "settings" ? settingsModal() : S.modal === "welcome" ? welcomeModal() : S.modal === "updpop" ? updPopModal() : S.modal === "subsintro" ? subsIntroModal() : checkModal();
  if (S.confirm) {
    inner += `<div class="backdrop" style="z-index:11"><div class="modal confirm" role="alertdialog" aria-label="${esc(S.confirm.title)}">
      <div class="modal-head"><span class="modal-title">${esc(S.confirm.title)}</span></div>
      <div class="pad" style="padding:16px 18px;color:var(--text2)">${esc(S.confirm.body)}</div>
      <div class="modal-foot" style="justify-content:flex-end"><button class="btn big" id="cf-cancel">Cancel</button><button class="btn big primary" id="cf-ok">${esc(S.confirm.okLabel)}</button></div>
    </div></div>`;
  }
  const wasEmpty = !root.firstElementChild;
  root.innerHTML = inner;
  enterOnce(root, wasEmpty);
  const sc = root.querySelector(".content, .req-body"); if (sc) sc.scrollTop = prevScroll;
  if (focusId && $(focusId)) $(focusId).focus();

  root.querySelectorAll("[data-close]").forEach(b => b.addEventListener("click", closeModal));
  root.querySelector(".backdrop")?.addEventListener("mousedown", e => { if (e.target === e.currentTarget && !S.confirm) closeModal(); });
  root.querySelectorAll("[data-section]").forEach(b => b.onclick = () => {
    if (b.dataset.section === "requirements") { openModal("check"); return; }
    S.section = b.dataset.section; S.setList = false; renderModal();
  });
  root.querySelector("[data-setback]")?.addEventListener("click", () => { S.setList = true; renderModal(); });
  root.querySelectorAll("[data-pin]").forEach(b => b.onclick = async () => {
    const r = await call("toggle_pin", b.dataset.pin); if (r?.ok) { S.settings = r.settings; rerender(); }
  });
  root.querySelector("#recheck")?.addEventListener("click", recheck);
  root.querySelector("#updpop-go")?.addEventListener("click", () => { closeModal(); installUpdateNow(); });
  root.querySelectorAll("[data-wel]").forEach(b => b.onclick = () => welcomeDo(b.dataset.wel, b.dataset));
  root.querySelector("[data-dismiss-tip]")?.addEventListener("click", async () => { await call("dismiss_tip"); S.settings.tip_open = false; renderModal(); });
  const wu = root.querySelector("#wel-url"); if (wu) wu.oninput = () => { S.wel.url = wu.value; };
  root.querySelectorAll("[data-dismiss]").forEach(b => b.onclick = () => call("dismiss_requirement", b.dataset.dismiss, b.dataset.on === "1"));
  if (S.confirm) {
    $("cf-cancel").onclick = () => { S.confirm = null; renderModal(); };
    $("cf-ok").onclick = async () => { const c = S.confirm; S.confirm = null; await c.onOk(); renderModal(); };
    $("cf-ok").focus();
  }
  bindControls(root);
  bindNetwork(root);
}

function section(key, body, title) {
  const pinned = S.settings.pinned_categories.includes(key);
  return `<section class="section"><div class="section-head"><span class="section-title">${esc(title || CATEGORY_LABELS[key])}</span>
      <button class="pin ${pinned ? "on" : ""}" data-pin="${key}" aria-pressed="${pinned}">${ICON.pin}${pinned ? "Pinned" : "Pin to Quick options"}</button></div>${body}</section>`;
}

