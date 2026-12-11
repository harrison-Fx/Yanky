/* ------------------------------------------------------------------ */
/* Narrow windows: the item near the top third of the list grows into   */
/* a big card and the rest stay compact. Also a position counter and a  */
/* "Top" pill. Wide windows are untouched.                              */
/* ------------------------------------------------------------------ */
const FL = {};   // one entry per list: {scroller, items, pos, pill}
function focusList(key, scroller, itemsSel, posEl, host) {
  const st = FL[key] || (FL[key] = {});
  Object.assign(st, {scroller, itemsSel, posEl, host});
  if (!st.bound) {
    st.bound = true;
    const run = () => { if (!st.raf) st.raf = requestAnimationFrame(() => { st.raf = 0; focusUpdate(key); }); };
    st.run = run;
  }
  if (st.bound !== scroller) { st.bound = scroller; scroller.addEventListener("scroll", st.run, {passive: true}); }
  focusUpdate(key);
}
function focusUpdate(key) {
  const st = FL[key]; if (!st || !st.scroller?.isConnected) return;
  const items = [...document.querySelectorAll(st.itemsSel)];
  const narrow = narrowLayout();
  if (!narrow) {
    items.forEach(el => el.classList.remove("focus"));
    if (st.posEl) st.posEl.textContent = "";
    st.pill?.classList.remove("show");
    return;
  }
  const rs = st.scroller.getBoundingClientRect();
  const top = Math.max(rs.top, 0), bottom = Math.min(rs.bottom, innerHeight);
  // the line sits a third of the way down what is visible, below the sticky bits
  const line = top + Math.max(60, (bottom - top) * 0.33);
  let best = null, bd = Infinity, idx = 0;
  items.forEach((el, i) => {
    const b = el.getBoundingClientRect();
    const d = line < b.top ? b.top - line : line > b.bottom ? line - b.bottom : 0;
    if (d < bd) { bd = d; best = el; idx = i; }
  });
  items.forEach(el => el.classList.toggle("focus", el === best));
  if (st.posEl) st.posEl.textContent = items.length ? `${idx + 1} / ${items.length}` : "";
  if (!st.pill?.isConnected) {
    st.pill = document.createElement("button");
    st.pill.className = "top-pill"; st.pill.type = "button"; st.pill.textContent = "Top";
    st.pill.onclick = () => st.scroller.scrollTo({top: 0, behavior: "smooth"});
    (st.host || document.body).appendChild(st.pill);
  }
  st.pill.classList.toggle("show", st.scroller.scrollTop > 400);
}
// tapping a compact card brings it into focus (and so opens it up)
document.addEventListener("click", (e) => {
  if (!narrowLayout() || e.target.closest("button,a,input,select,[data-act],[data-lb]")) return;
  const row = e.target.closest("#queue .qrow:not(.focus), #lb-list .lb-row:not(.focus)");
  if (!row) return;
  const sc = row.closest("#lb-list") || document.querySelector("main");
  const rs = sc.getBoundingClientRect();
  sc.scrollTo({top: sc.scrollTop + row.getBoundingClientRect().top - rs.top - 70, behavior: "smooth"});
});
window.addEventListener("resize", () => { for (const k in FL) focusUpdate(k); if (S.settings?.pinned_categories) renderQuick(); });
