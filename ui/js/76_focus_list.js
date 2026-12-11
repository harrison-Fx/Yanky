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
    // The focus only moves once scrolling pauses: resizing cards mid-scroll makes the list jump under the finger
    st.run = () => {
      if (st.quiet) return;           // a scroll we made ourselves to hold the card in place
      st.lastScroll = performance.now();
      clearTimeout(st.timer); st.timer = setTimeout(() => focusUpdate(key, true), 90);
    };
  }
  if (st.bound !== scroller) { st.bound = scroller; scroller.addEventListener("scroll", st.run, {passive: true}); }
  focusUpdate(key);
}
function focusUpdate(key, force = false) {
  const st = FL[key]; if (!st || !st.scroller?.isConnected) return;
  if (!force && performance.now() - (st.lastScroll || 0) < 150) return;   // mid-scroll: the pause timer will do it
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
  const sc = st.scroller, left = sc.scrollHeight - sc.clientHeight - sc.scrollTop;
  // near the end the last card takes the focus, and keeps it while we are still close (it grows, which moves the end away)
  const atEnd = sc.scrollTop > 0 && (left <= 4 || (items[items.length - 1]?.classList.contains("focus") && left <= 320));
  if (atEnd && items.length) { best = items[items.length - 1]; idx = items.length - 1; }   // the last cards can never reach the line
  else items.forEach((el, i) => {
    const b = el.getBoundingClientRect();
    const d = line < b.top ? b.top - line : line > b.bottom ? line - b.bottom : 0;
    if (d < bd) { bd = d; best = el; idx = i; }
  });
  // When the focus moves, the old big card shrinks and the new one grows. Hold the new one where it was on
  // screen, or the whole list jumps under the finger (and the jump moves the focus again: "stuck").
  const was = items.find(el => el.classList.contains("focus"));
  if (best && best !== was) {
    const before = best.getBoundingClientRect().top;
    items.forEach(el => el.classList.toggle("focus", el === best));
    const shift = best.getBoundingClientRect().top - before;
    if (shift) { st.quiet = true; st.scroller.scrollTop += shift; setTimeout(() => { st.quiet = false; }, 200); }
  }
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
