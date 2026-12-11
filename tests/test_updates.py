"""The in-app updater."""
import importlib.util, types, json, os, shutil, sys, tempfile, threading, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *  # noqa


def t_update():
    print("13. self-update: check, verify, swap, restore (local stand-in for GitHub)")
    import hashlib, http.server, functools
    c = Case("upd", {1: ["ok"]}, n=1, workers=1)
    feed = os.path.join(c.tmp, "feed"); os.makedirs(feed)
    web = open(os.path.join(ROOT, "yanky_web.py"), encoding="utf-8").read()
    web9 = web.replace('VERSION = "%s"' % c.mod.VERSION, 'VERSION = "9.9.9"', 1)
    open(os.path.join(feed, "yanky_web.py"), "w", encoding="utf-8").write(web9)
    open(os.path.join(feed, "yanky_ui.html"), "w").write("<html>new ui</html>")
    def write_feed(web_hash=None):
        sums = {n: hashlib.sha256(open(os.path.join(feed, n), "rb").read()).hexdigest() for n in ("yanky_web.py", "yanky_ui.html")}
        if web_hash: sums["yanky_web.py"] = web_hash
        json.dump({"version": "9.9.9", "date": "2099-01-01", "notes": ["shiny"], "files": sums}, open(os.path.join(feed, "update.json"), "w"))
    write_feed()
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=feed)
    handler.log_message = lambda *a, **k: None
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = "http://127.0.0.1:%d/" % srv.server_address[1]
    mod = c.mod
    sys.modules["yk_api_updater"].UPDATE_BASE = base
    open(os.path.join(c.tmp, "yanky_ui.html"), "w").write("<html>old ui</html>")
    api = c.api
    restarts = []
    api._restart_soon = lambda: restarts.append(1)
    check(not api.get_state()["settings"]["update"]["available"], "nothing available before checking")
    check(not api.get_state()["settings"]["update"]["popup"], "no pop-up before checking")
    r = api.check_update()
    u = r["update"]
    check(r["ok"] and u["available"] and u["latest"] == "9.9.9" and u["notes"] == ["shiny"], "newer version is noticed")
    check(open(os.path.join(c.tmp, "yanky_ui.html")).read() == "<html>old ui</html>", "checking changes nothing")
    rev = api._settings_rev
    check(u["popup"], "a new version asks for the pop-up")
    check(api.dismiss_update_popup()["update"]["popup"] is False and api._settings_rev > rev, "'Later' silences the pop-up for that version")
    check(api.check_update()["update"]["popup"] is False and api._update_summary()["available"], "re-checking doesn't bring it back, and the chip stays")
    # tampered download is refused
    write_feed(web_hash="0" * 64)
    r = api.install_update()
    check(not r["ok"] and "checksum" in r["error"] and not restarts, f"bad checksum refused ({r.get('error','')[:50]})")
    check(open(os.path.join(c.tmp, "yanky_ui.html")).read() == "<html>old ui</html>", "nothing replaced after a bad checksum")
    # broken engine is refused even with a matching checksum
    open(os.path.join(feed, "yanky_web.py"), "w").write("def (:\n"); write_feed()
    r = api.install_update()
    check(not r["ok"] and "compile" in r["error"], "an engine that doesn't compile is refused")
    # good update
    open(os.path.join(feed, "yanky_web.py"), "w", encoding="utf-8").write(web9); write_feed()
    old_web = open(os.path.join(c.tmp, "yanky_web.py"), encoding="utf-8").read()
    r = api.install_update()
    check(r["ok"] and r["restarting"] and restarts == [1], f"update installs and asks for a restart ({r})")
    check('VERSION = "9.9.9"' in open(os.path.join(c.tmp, "yanky_web.py"), encoding="utf-8").read(), "engine swapped")
    check(open(os.path.join(c.tmp, "yanky_ui.html")).read() == "<html>new ui</html>", "UI swapped")
    check(not [f for f in os.listdir(c.tmp) if f.endswith(".new")], "no temp files left")
    check(api.get_state()["settings"]["update"]["backup"] == c.mod.VERSION, "previous version kept for 'go back'")
    r = api.restore_previous()
    check(r["ok"] and open(os.path.join(c.tmp, "yanky_web.py"), encoding="utf-8").read() == old_web, "restore puts the old engine back")
    check(open(os.path.join(c.tmp, "yanky_ui.html")).read() == "<html>old ui</html>", "restore puts the old UI back")
    # the feed decides which files are replaced: a new module file arrives, and restore removes it again
    sys.modules["yk_api_updater"].UPDATE_BASE = base
    open(os.path.join(feed, "yk_extra.py"), "w").write("X = 1\n")
    def write_feed2(files, extra=None):
        sums = {n: hashlib.sha256(open(os.path.join(feed, n), "rb").read()).hexdigest() for n in files}
        sums.update(extra or {})
        json.dump({"version": "9.9.9", "date": "2099-01-01", "notes": ["mod"], "files": sums}, open(os.path.join(feed, "update.json"), "w"))
    write_feed2(["yanky_web.py", "yanky_ui.html", "yk_extra.py"])
    api.check_update(); restarts.clear()
    r = api.install_update()
    check(r["ok"] and os.path.isfile(os.path.join(c.tmp, "yk_extra.py")), f"a file the feed lists is installed ({r.get('error','')})")
    r = api.restore_previous()
    check(r["ok"] and not os.path.exists(os.path.join(c.tmp, "yk_extra.py")), "restore removes a file the update added")
    check(open(os.path.join(c.tmp, "yanky_ui.html")).read() == "<html>old ui</html>", "restore still puts the old UI back")
    for bad, why in (({"../evil.py": "0" * 64}, "path outside the folder"), ({"run.exe": "0" * 64}, "not a code file")):
        write_feed2(["yanky_web.py", "yanky_ui.html"], bad); api.check_update(); restarts.clear()
        r = api.install_update()
        check(not r["ok"] and not restarts and not os.path.exists(os.path.join(c.tmp, "..", "evil.py")), f"feed with {why} is refused")
    write_feed2(["yanky_ui.html"]); api.check_update()
    r = api.install_update()
    check(not r["ok"], "a feed without the engine is refused")
    # feed missing / unreachable
    sys.modules["yk_api_updater"].UPDATE_BASE = base + "nope/"
    r = api.check_update()
    check(not r["ok"] and "private" in r["error"], "missing feed explains itself")
    sys.modules["yk_api_updater"].UPDATE_BASE = "http://127.0.0.1:9/"
    check(not api.check_update()["ok"], "unreachable network is reported, not raised")
    check(api._vtuple("1.10.0") > api._vtuple("1.9.2") and api._vtuple("1.5.0") == api._vtuple("v1.5.0"), "versions compare numerically")
    check(api._vtuple("1.15.6.1") > api._vtuple("1.15.6") and api._vtuple("1.15.6.23") > api._vtuple("1.15.6.9") and api._vtuple("1.16.0") > api._vtuple("1.15.6.23"), "four-part patch versions compare in order")
    api._settings["auto_update_check"] = False
    check(not api._update_due(), "automatic check respects the setting")
    srv.shutdown()
    # the real feed file in the repo must match the real files
    if os.path.exists(os.path.join(ROOT, "update.json")):
        sys.path.insert(0, os.path.join(ROOT, "tools"))
        import make_update
        check(json.load(open(os.path.join(ROOT, "update.json"), encoding="utf-8")) == make_update.build(),
              "update.json is current (run tools/make_update.py)")


TESTS = (t_update,)
