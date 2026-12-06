/* ------------------------------------------------------------------ */
/* Log                                                                 */
/* ------------------------------------------------------------------ */
function appendLogs(entries) {
  if (!entries.length) return;
  const log = $("log");
  const frag = document.createDocumentFragment();
  for (const e of entries) {
    S.logSeq = Math.max(S.logSeq, e.seq);
    const d = document.createElement("div");
    d.className = (e.history ? "hist " : "") + (e.kind === "progress" || e.history ? "" : "fresh");
    d.innerHTML = `${e.ts ? `<span class="ts">${esc(e.ts)}</span> ` : ""}<span class="k-${e.kind}">${esc(e.text)}</span>`;
    frag.prepend(d);
  }
  log.prepend(frag);
  while (log.children.length > 500) log.lastChild.remove();
}

