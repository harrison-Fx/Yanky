/* ------------------------------------------------------------------ */
/* Narrow windows: a "Top" button after scrolling, and tap-to-open on   */
/* queue rows (one open card at a time). Nothing changes size while the */
/* list is scrolling, so the page never jumps.                          */
/* ------------------------------------------------------------------ */
const FL = {};   // one entry per scrolling list: {scroller, host, pill}
function topPill(key, scroller, host) {
  const st = FL[key] || (FL[key] = {});
  st.scroller = scroller; st.host = host || document.body;
  if (st.bound !== scroller) {
    st.bound = scroller;
    scroller.addEventListener("scroll", () => {
      if (!st.pill?.isConnected) {
        st.pill = document.createElement("button");
        st.pill.className = "top-pill"; st.pill.type = "button"; st.pill.textContent = "Top";
        st.pill.onclick = () => st.scroller.scrollTo({top: 0, behavior: "smooth"});
        st.host.appendChild(st.pill);
      }
      st.pill.classList.toggle("show", narrowLayout() && st.scroller.scrollTop > 400);
    }, {passive: true});
  }
}
// tapping a compact queue row opens it into the big card; tapping it again, or another row, closes it
document.addEventListener("click", (e) => {
  if (!narrowLayout() || e.target.closest("button,a,input,select,[data-act]")) return;
  const row = e.target.closest("#queue .qrow");
  if (!row) return;
  const open = row.classList.contains("focus");
  document.querySelectorAll("#queue .qrow.focus").forEach(el => el.classList.remove("focus"));
  if (!open) row.classList.add("focus");
});
// crossing the narrow breakpoint changes the density the queue uses
window.addEventListener("resize", () => { if (S.settings?.pinned_categories) renderQuick(); });
