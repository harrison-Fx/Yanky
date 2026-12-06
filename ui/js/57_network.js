/* ------------------------------------------------------------------ */
/* Settings → Downloads: speed limit, proxy and file names             */
/* ------------------------------------------------------------------ */
const SPEEDS = [[0, "No limit"], [500, "500 KB/s"], [1024, "1 MB/s"], [2048, "2 MB/s"], [5120, "5 MB/s"]];
const NAME_PARTS = [["Title", "%(title)s"], ["Uploader", "%(uploader)s"], ["Date", "%(upload_date)s"], ["Quality", "%(quality)s"], ["Video ID", "%(id)s"]];
const NAME_SAMPLE = {title: "Lofi hip hop radio", uploader: "Lofi Girl", channel: "Lofi Girl", upload_date: "20261206", id: "jfKfPfyJRdk", quality: "1080p"};
const nameSample = (t) => String(t || "").replace(/%\((\w+)\)s/g, (m, k) => NAME_SAMPLE[k] ?? m) + ".mp4";
let NET = {custom: false, test: ""};

function netSpeed(s) {
  const kb = s.speed_limit_kbps || 0, preset = SPEEDS.some(([v]) => v === kb);
  const custom = NET.custom || !preset;
  const mb = kb >= 1024 && kb % 1024 === 0, num = kb ? (mb ? kb / 1024 : kb) : "";
  const pm = s.proxy_mode;
  return `<div class="stack" style="gap:10px"><div class="row wrap" style="gap:6px" role="group" aria-label="Speed limit">${SPEEDS.map(([v, l]) => `<button class="pill ${!custom && kb === v ? "on" : ""}" data-speed="${v}">${l}</button>`).join("")}<button class="pill ${custom ? "on" : ""}" data-speed="custom">Custom</button></div>
      ${custom ? `<div class="row" style="gap:8px"><input id="speed-n" class="input" style="width:90px" inputmode="numeric" value="${num}" aria-label="Speed" autocomplete="off"><select id="speed-u" class="select" aria-label="Unit"><option value="1" ${mb ? "" : "selected"}>KB/s</option><option value="1024" ${mb ? "selected" : ""}>MB/s</option></select></div>` : ""}
      <div class="small muted" style="line-height:1.5">Caps each download so Yanky doesn't use your whole connection. When a playlist runs several at once, the limit is shared between them.</div></div>`;
}

function netProxy(s) {
  const kb = s.speed_limit_kbps || 0, preset = SPEEDS.some(([v]) => v === kb);
  const custom = NET.custom || !preset;
  const mb = kb >= 1024 && kb % 1024 === 0, num = kb ? (mb ? kb / 1024 : kb) : "";
  const pm = s.proxy_mode;
  return `<div class="stack" style="gap:10px"><div class="row wrap" style="gap:6px" role="group" aria-label="Proxy">${[["system", "Use my system's"], ["none", "None"], ["custom", "Custom"]].map(([k, l]) => `<button class="pill ${pm === k ? "on" : ""}" data-proxymode="${k}">${l}</button>`).join("")}</div>
      ${pm === "custom" ? `<div class="row" style="gap:8px"><input id="proxy-url" class="input grow" placeholder="http://host:8080 or socks5://host:1080" value="${esc(s.proxy_url)}" aria-label="Proxy address" autocomplete="off" spellcheck="false"></div>` : ""}
      <div class="row" style="gap:10px"><button class="btn" data-action="proxy-test" ${NET.test === "…" ? "disabled" : ""}>Test</button><span class="small" id="proxy-result" style="${NET.test.startsWith("✓") ? "color:var(--good)" : NET.test === "…" ? "" : "color:var(--bad-text)"}">${esc(NET.test === "…" ? "Testing…" : NET.test)}</span></div>
      <div class="small muted" style="line-height:1.5">Used for downloads and for looking links up. "Use my system's" is how Yanky has always worked. If the proxy needs a login, put it in the address, like http://user:pass@host:8080. It's kept on this PC only.</div></div>`;
}

function netNames(s) {
  const kb = s.speed_limit_kbps || 0, preset = SPEEDS.some(([v]) => v === kb);
  const custom = NET.custom || !preset;
  const mb = kb >= 1024 && kb % 1024 === 0, num = kb ? (mb ? kb / 1024 : kb) : "";
  const pm = s.proxy_mode;
  return `<div class="stack" style="gap:10px"><input id="name-tpl" class="input" style="font-family:var(--mono);font-size:12.5px" value="${esc(s.name_template)}" aria-label="File name pattern" autocomplete="off" spellcheck="false">
      <div class="row wrap" style="gap:6px"><span class="small muted" style="margin-right:2px">Insert</span>${NAME_PARTS.map(([l, t]) => `<button class="pill" style="height:24px;font-size:11.5px" data-namepart="${esc(t)}">+ ${l}</button>`).join("")}</div>
      <div class="have-box other" style="gap:2px"><span class="small muted">Looks like</span><span id="name-prev" style="font-family:var(--mono);font-size:12.5px;color:var(--text)">${esc(nameSample(s.name_template))}</span></div>
      <div class="small muted" style="line-height:1.5">Applies to single videos. Playlist files keep their number in front, and folders aren't affected. Characters Windows can't use are removed. <a data-action="name-reset" role="button" tabindex="0" style="cursor:pointer">Reset to default</a></div></div>`;
}

function netSettings(s) {
  return `<div class="section"><div class="section-head"><span class="section-title">Speed limit</span></div>${netSpeed(s)}</div>
    <div class="section"><div class="section-head"><span class="section-title">Proxy</span></div>${netProxy(s)}</div>
    <div class="section"><div class="section-head"><span class="section-title">File names</span></div>${netNames(s)}</div>`;
}

function bindNetwork(root) {
  root.querySelectorAll("[data-speed]").forEach(b => b.onclick = async () => {
    if (b.dataset.speed === "custom") { NET.custom = true; renderModal(); return; }
    NET.custom = false;
    const r = await call("set_setting", "speed_limit_kbps", +b.dataset.speed);
    if (r?.ok) { S.settings = r.settings; rerender(); } else if (r) toast(r.error, true);
  });
  const sn = root.querySelector("#speed-n"), su = root.querySelector("#speed-u");
  const saveSpeed = async () => {
    const n = parseFloat(String(sn.value).replace(",", "."));
    if (!(n > 0)) { toast("Enter a speed above 0, or pick No limit.", true); return; }
    const r = await call("set_setting", "speed_limit_kbps", Math.round(n * +su.value));
    if (r?.ok) { S.settings = r.settings; NET.custom = true; rerender(); } else if (r) toast(r.error, true);
  };
  if (sn) { sn.onchange = saveSpeed; su.onchange = saveSpeed; }
  root.querySelectorAll("[data-proxymode]").forEach(b => b.onclick = async () => {
    NET.test = "";
    const r = await call("set_setting", "proxy_mode", b.dataset.proxymode);
    if (r?.ok) { S.settings = r.settings; rerender(); }
  });
  const pu = root.querySelector("#proxy-url");
  if (pu) pu.onchange = async () => {
    NET.test = "";
    const r = await call("set_setting", "proxy_url", pu.value);
    if (r?.ok) { S.settings = r.settings; rerender(); } else if (r) { toast(r.error, true); }
  };
  const nt = root.querySelector("#name-tpl");
  if (nt) {
    nt.oninput = () => { const p = root.querySelector("#name-prev"); if (p) p.textContent = nameSample(nt.value); };
    nt.onchange = async () => {
      const r = await call("set_setting", "name_template", nt.value);
      if (r?.ok) { S.settings = r.settings; rerender(); } else if (r) { toast(r.error, true); rerender(); }
    };
  }
  root.querySelectorAll("[data-namepart]").forEach(b => b.onclick = async () => {
    const el = root.querySelector("#name-tpl"); if (!el) return;
    const a = el.selectionStart ?? el.value.length, z = el.selectionEnd ?? a, t = b.dataset.namepart;
    const before = el.value.slice(0, a), after = el.value.slice(z);
    el.value = before + (before && !/[\s\[(]$/.test(before) ? " - " : "") + t + (after && !/^[\s\])]/.test(after) ? " - " : "") + after;
    const r = await call("set_setting", "name_template", el.value);
    if (r?.ok) { S.settings = r.settings; rerender(); } else if (r) { toast(r.error, true); }
  });
  root.querySelectorAll('[data-action="name-reset"]').forEach(b => b.onclick = async () => {
    const r = await call("set_setting", "name_template", "");
    if (r?.ok) { S.settings = r.settings; rerender(); }
  });
  root.querySelectorAll('[data-action="proxy-test"]').forEach(b => b.onclick = async () => {
    NET.test = "…"; rerender();
    const r = await call("proxy_test", S.settings.proxy_mode, root.querySelector("#proxy-url")?.value || S.settings.proxy_url);
    NET.test = !r ? "Couldn't test." : r.ok ? `✓ Worked (${r.ms} ms)` : r.error;
    rerender();
  });
}
