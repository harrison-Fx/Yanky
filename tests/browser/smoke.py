"""Browser smoke test: the real page talking to the real engine, no pywebview window.

Run:  python tests/browser/smoke.py     (needs: pip install playwright, and Chrome or Chromium)
Opens the page at three window sizes, visits every Settings section, and fails on JavaScript errors,
a page that scrolls sideways, or a Settings section that does not open. Optional: it is not part of
tests/test_pool.py because it needs a browser."""
import asyncio, http.server, json, os, shutil, sys, tempfile, threading

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(ROOT, "tests"))
from common import load_engine  # noqa: E402

SHIM = """<script>
window.pywebview={api:new Proxy({},{get:(t,n)=>async(...a)=>{const r=await fetch('/api/'+n,{method:'POST',body:JSON.stringify(a)});const j=await r.json();if(j.__err)throw new Error(j.__err);return j.v;}})};
setTimeout(()=>window.dispatchEvent(new Event('pywebviewready')),50);
</script>"""
SIZES = [(380, 560), (480, 700), (900, 600)]


def serve():
    tmp = tempfile.mkdtemp(prefix="yk_browser_")
    mod = load_engine(tmp)
    shutil.copy(os.path.join(ROOT, "yanky_ui.html"), tmp)
    api = mod.Api()
    api._cache["first_run_done"] = True
    api._http_get = lambda url, t=15: b"{}"          # never reach the network
    api._hold_fetch = lambda job: None
    api._thumb_fetch_later = lambda e, g: None
    import time
    for i, (u, t, h, ext, au) in enumerate([("https://vimeo.com/1", "A saved video", 1080, "mp4", False), ("https://youtu.be/abcdefghijk", "A saved song", 0, "m4a", True)]):
        f = os.path.join(tmp, f"lib{i}.{ext}"); open(f, "wb").write(b"x" * 2000)
        api._lib_record(u, f, h, ext, au, "mp3", t)

    class H(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a): pass
        def do_GET(self):
            html = open(os.path.join(tmp, "yanky_ui.html"), encoding="utf-8").read().replace("<head>", "<head>" + SHIM, 1)
            b = html.encode(); self.send_response(200); self.send_header("Content-Type", "text/html; charset=utf-8"); self.end_headers(); self.wfile.write(b)
        def do_POST(self):
            name = self.path.split("/")[-1]; args = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            try: v = {"v": getattr(api, name)(*args)}
            except Exception as e: v = {"__err": str(e)}
            b = json.dumps(v).encode(); self.send_response(200); self.end_headers(); self.wfile.write(b)
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return "http://127.0.0.1:%d/" % srv.server_address[1]


async def main():
    try:
        from playwright.async_api import async_playwright
    except ImportError:
        print("skipped: playwright is not installed"); return 0
    url, bad = serve(), []
    async with async_playwright() as p:
        exe = next((c for c in ("/usr/bin/google-chrome", "/usr/bin/chromium") if os.path.exists(c)), None)
        b = await p.chromium.launch(executable_path=exe, args=["--no-sandbox"]) if exe else await p.chromium.launch()
        for w, h in SIZES:
            pg = await b.new_page(viewport={"width": w, "height": h}); errs = []
            pg.on("pageerror", lambda e: errs.append(str(e)))
            await pg.goto(url); await pg.wait_for_timeout(1200)
            for sel in ("[data-wel=skip]", "[data-close]"):
                if await pg.locator(sel).count():
                    try: await pg.locator(sel).first.click(timeout=800); await pg.wait_for_timeout(200)
                    except Exception: pass
            await pg.click("#settings-btn"); await pg.wait_for_timeout(300)
            secs = await pg.evaluate("[...document.querySelectorAll('[data-section]')].map(e=>e.dataset.section)")
            if not secs: bad.append(f"{w}x{h}: settings shows no sections")
            for s in secs:
                try:
                    if await pg.locator(".check-modal").count():                       # a section can open its own dialog
                        await pg.keyboard.press("Escape"); await pg.wait_for_timeout(250)
                        if not await pg.locator(".modal").count():
                            await pg.click("#settings-btn"); await pg.wait_for_timeout(300)
                    if not await pg.locator(f"[data-section={s}]").is_visible():      # vertical layout: back to the list first
                        await pg.click("[data-setback]", timeout=1500); await pg.wait_for_timeout(250)
                    await pg.click(f"[data-section={s}]", timeout=1500); await pg.wait_for_timeout(250)
                except Exception as e:
                    bad.append(f"{w}x{h}: section {s} did not open ({str(e)[:400]!r})")
                    break
            await pg.keyboard.press("Escape")
            try: await pg.locator(".modal").wait_for(state="detached", timeout=4000)     # slow machines (CI) need a moment
            except Exception: pass
            # Add links: drop several links on the window, check the sheet, add them
            await pg.evaluate("""() => { const dt = new DataTransfer();
              dt.setData('text/plain', 'https://a.test/v/1 https://b.test/v/2 https://a.test/v/1 https://c.test/v/3');
              window.dispatchEvent(new DragEvent('dragenter', {dataTransfer: dt, bubbles: true, cancelable: true}));
              window.dispatchEvent(new DragEvent('drop', {dataTransfer: dt, bubbles: true, cancelable: true})); }""")
            try: await pg.locator(".in-modal").wait_for(timeout=5000)
            except Exception: pass
            if not await pg.locator(".in-modal").count(): bad.append(f"{w}x{h}: dropping links did not open the Add links sheet")
            else:
                if os.environ.get("YK_SHOTS"): await pg.screenshot(path=f"{os.environ['YK_SHOTS']}/intake_{w}.png")
                if await pg.evaluate("document.documentElement.scrollWidth > innerWidth + 2"): bad.append(f"{w}x{h}: Add links sheet scrolls sideways")
                await pg.click("[data-in=add]")
                try: await pg.locator(".in-modal").wait_for(state="detached", timeout=6000)   # closes once the engine answers; a busy machine can take a moment
                except Exception: pass
                if await pg.locator(".in-modal").count(): bad.append(f"{w}x{h}: Add links did not close after adding")
            # Library: opens, lists the saved files, each row size draws, and Escape closes it
            await pg.click("#lib-btn"); await pg.wait_for_timeout(500)
            if await pg.locator(".lb-row").count() != 2: bad.append(f"{w}x{h}: the Library did not list the two saved files")
            else:
                for sz in ("compact", "comfy", "default"):
                    if await pg.locator(f"[data-lbsize={sz}]").count():
                        await pg.click(f"[data-lbsize={sz}]"); await pg.wait_for_timeout(200)
                        if not await pg.locator(f".lb-row.{sz}").count(): bad.append(f"{w}x{h}: Library row size {sz} did not apply")
                if await pg.evaluate("document.documentElement.scrollWidth > innerWidth + 2"): bad.append(f"{w}x{h}: Library scrolls sideways")
                if os.environ.get("YK_SHOTS"): await pg.screenshot(path=f"{os.environ['YK_SHOTS']}/library_{w}.png")
                await pg.fill("#lb-q", "song"); await pg.wait_for_timeout(150)
                if await pg.locator(".lb-row").count() != 1: bad.append(f"{w}x{h}: Library search did not narrow the list")
            await pg.keyboard.press("Escape")
            try: await pg.locator(".lb-modal").wait_for(state="detached", timeout=4000)
            except Exception: pass
            if await pg.locator(".lb-modal").count(): bad.append(f"{w}x{h}: Escape did not close the Library")
            over = await pg.evaluate("document.documentElement.scrollWidth > innerWidth + 2")
            if over: bad.append(f"{w}x{h}: page scrolls sideways")
            bad += [f"{w}x{h}: {e}" for e in errs]
            print(f"{w}x{h}: {len(secs)} sections, {len(errs)} script errors")
            await pg.close()
        await b.close()
    for m in bad: print("FAIL", m)
    print("browser smoke:", "FAILED" if bad else "ok")
    return 1 if bad else 0

if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
