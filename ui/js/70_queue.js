/* ------------------------------------------------------------------ */
/* Queue                                                               */
/* ------------------------------------------------------------------ */
const cardCache = new Map();

/* split progress (video / audio / merge); values are patched in place so the pulse never restarts */
function segVals(g) {
  const m = g.stage === "merge";
  const vp = m ? 100 : g.v, ap = m ? 100 : g.a;
  const fill = m ? Math.min(92, 92 * (1 - Math.exp(-g.merge_age / g.merge_est))) : 0;
  return {m, vp, ap, fill, wv: g.wv * 100, wa: (1 - g.wv) * 100};
}
function segMeta(j) {
  const g = j.seg, ps = (v) => Math.round(v);
  let lead;
  if (g.stage === "merge") lead = `<span class="sg-m">Merging video and audio…</span>`;
  else if (g.stage === "audio") lead = `<span>Video done</span><span class="sg-a">Audio ${ps(g.a)}%</span>`;
  else lead = `<span class="sg-v">Video ${ps(g.v)}%</span><span>Audio waiting</span>`;
  const rest = g.stage === "merge" ? "" : `${j.speed ? `<span>${esc(j.speed)}</span>` : ""}${j.eta ? `<span>ETA ${esc(j.eta)}</span>` : ""}`;
  return `${lead}${rest}<span class="sg-pct">${ps(g.overall)}%</span>`;
}
function patchSeg(el, j) {
  const art = el.querySelector(":scope > .job"), g = j.seg, v = segVals(g);
  if (!art || !art.querySelector(".sgbar")) return false;
  art.classList.remove("st-video", "st-audio", "st-merge"); art.classList.add("st-" + g.stage);
  const bar = art.querySelector(".sgbar"); bar.classList.toggle("merge", v.m);
  const sv = bar.querySelector(".sv"), sa = bar.querySelector(".sa");
  sv.style.flexGrow = v.wv; sa.style.flexGrow = v.wa;
  sv.firstElementChild.style.width = v.vp + "%"; sa.firstElementChild.style.width = v.ap + "%";
  bar.querySelector(".pf").style.width = v.fill + "%";
  art.querySelector(".job-meta").innerHTML = segMeta(j);
  return true;
}
function segBarHtml(j) {
  const g = j.seg, v = segVals(g);
  return `<div class="sg-row"><div class="sgbar ${v.m ? "merge" : ""}" role="progressbar" aria-valuemin="0" aria-valuemax="100" aria-valuenow="${Math.round(g.overall)}" aria-label="Download progress">
    <div class="s sv" style="flex:${v.wv} 1 0"><i style="width:${v.vp}%"></i></div><div class="s sa" style="flex:${v.wa} 1 0"><i style="width:${v.ap}%"></i></div><div class="pf" style="width:${v.fill}%"></div></div>
    <span class="sg-dot" aria-hidden="true"></span></div>`;
}

function plTotal(j) { const c = j.counts; return c ? c.done + c.failed + c.active + c.pending + c.paused + c.skipped : 0; }
function plBtn(j) {
  if (!j.playlist || !plTotal(j)) return "";
  return `<button class="btn plbtn" data-job="${j.id}" data-act="items">${ICON.list}Items <span class="muted">${plTotal(j)}</span>${ICON.chev}</button>`;
}
const tagLabel = (j) => j.tag === "Best" ? "Max quality" : j.tag;

