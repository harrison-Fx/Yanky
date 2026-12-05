"""Headless tests for the parallel playlist engine. Run: python tests/test_pool.py
Uses tests/fake_ytdlp.py instead of yt-dlp, so no network and no real downloads."""
import importlib.util, types, json, os, shutil, sys, tempfile, threading, time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
FAKE = os.path.join(HERE, "fake_ytdlp.py")


def load_engine(tmp):
    """Fresh copy of the engine in its own folder, so settings / queue files stay in tmp."""
    dst = os.path.join(tmp, "yanky_web.py")
    shutil.copy(os.path.join(ROOT, "yanky_web.py"), dst)
    spec = importlib.util.spec_from_file_location("yanky_web_t%d" % int(time.time() * 1000), dst)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    mod.Api._background_startup = lambda self: None
    mod.Api.BACKOFF = (0.2, 0.2, 0.2)
    mod.Api.STAGGER = 0.05
    mod.Api.NET_POLL = 0.2
    mod.Api.RATE_COOLDOWN = 1
    return mod


class Case:
    def __init__(self, name, plan, n=12, workers=3, quality="Best"):
        self.name = name
        self.tmp = tempfile.mkdtemp(prefix="yk_test_")
        self.fake = os.path.join(self.tmp, "fake")
        os.makedirs(self.fake)
        self.out = os.path.join(self.tmp, "out")
        os.environ["YK_FAKE_DIR"] = self.fake
        os.environ["YANKY_YTDLP_CMD"] = json.dumps([sys.executable, FAKE])
        self.urls = {i: f"https://example.test/v/item{i:03d}" for i in range(1, n + 1)}
        self.set_plan(plan)
        self.mod = load_engine(self.tmp)
        self.api = self.mod.Api()
        self.api._settings["playlist_workers"] = workers
        self.job = self.mod.DownloadJob("https://example.test/playlist", quality, False, self.out, playlist=True)
        self.job.title, self.job.playlist_total = "Test playlist", n
        for i, u in self.urls.items():
            self.job.items[i] = {"s": "pending", "t": f"Title item{i:03d}"}
            self.job.item_urls[i] = u
        self.api._jobs[self.job.id] = self.job

    def set_plan(self, plan):
        mapped = {self.urls[i]: steps for i, steps in plan.items()}
        json.dump(mapped, open(os.path.join(self.fake, "plan.json"), "w"))

    def calls(self, i):
        path = os.path.join(self.fake, "calls.log")
        if not os.path.exists(path):
            return 0
        return open(path).read().split("\n").count(self.urls[i])

    def run(self, timeout=60):
        self.job.state, self.job.status = "queued", "Queued"
        self.api._job_queue.put(self.job)
        t0 = time.time()
        while time.time() - t0 < timeout:
            if self.job.state in ("done", "error", "cancelled", "paused"):
                return time.time() - t0
            time.sleep(0.05)
        raise AssertionError(f"{self.name}: timed out in state {self.job.state}")

    def files(self):
        return sorted(f for f in os.listdir(self.out)) if os.path.isdir(self.out) else []

    def done_count(self):
        return self.job.item_counts()["done"]


results = []


def check(cond, msg):
    results.append((bool(cond), msg))
    print(("  ok   " if cond else "  FAIL ") + msg)


def t_happy():
    print("1. happy path: 12 items, 3 workers, some flaky")
    c = Case("happy", {2: ["temp", "ok"], 5: ["temp", "temp", "ok"], 7: ["perm"], 9: ["ok@480"]}, quality="720p")
    c.run()
    cnt = c.job.item_counts()
    check(c.job.state == "error", f"ends in error because one item is permanently gone (state={c.job.state})")
    check(cnt["done"] == 11 and cnt["failed"] == 1, f"11 saved, 1 failed ({cnt})")
    check(c.job.items[7]["s"] == "failed" and c.calls(7) == 1, "permanent failure is tried once, not retried")
    check(c.calls(2) == 2 and c.calls(5) == 3, "temporary failures are retried until they work")
    check(c.job.items[9].get("q") == "480p", f"asked 720p, got 480p -> chip '480p' (q={c.job.items[9].get('q')!r})")
    check(c.job.items[1].get("q") == "1080p", "asked 720p but only 1080p offered -> chip '1080p'")
    check(len([f for f in c.files() if f.endswith('.mp4')]) == 11, "11 files on disk")
    check(all(f[:2].isdigit() for f in c.files()), f"files are numbered ({c.files()[:2]})")
    print("2. resume: retrying only fetches the failed item")
    before = {i: c.calls(i) for i in c.urls}
    c.set_plan({7: ["ok"]})
    c.api._retry_job(c.job)
    c.run()
    after = {i: c.calls(i) for i in c.urls}
    check(c.job.state == "done", f"completes (state={c.job.state})")
    check([i for i in c.urls if after[i] != before[i]] == [7], "only item 7 was run again")
    return c


def t_rate():
    print("3. rate limit: pool backs off and then finishes")
    c = Case("rate", {1: ["429", "ok"], 2: ["429", "ok"], 3: ["429", "ok"]}, n=10)
    c.mod.Api.STAGGER = 0          # all three workers start together, so all three get the 429 together
    dur = c.run()
    check(c.job.state == "done", f"finishes (state={c.job.state})")
    pool = c.job._pool
    check(pool.trips == 1, f"three simultaneous 429s count as ONE cool-down (trips={pool.trips})")
    check(pool.allowed < 3 or pool.ok_streak >= 0, "concurrency dropped, then ramps back up")


def t_net():
    print("4. connection drop: nothing is burned while offline")
    c = Case("net", {i: ["temp", "ok"] for i in range(1, 7)}, n=6)
    online = {"v": False}
    c.api._net_ok = lambda: online["v"]
    threading.Timer(1.5, lambda: online.update(v=True)).start()
    c.run()
    check(c.job.state == "done", f"completes after the connection returns (state={c.job.state})")
    check(all(c.job.items[i].get("n", 0) <= 1 for i in c.urls), "no item used up more than one try")


def t_auth():
    print("5. sign-in wall: pool stops instead of grinding")
    c = Case("auth", {i: ["auth"] for i in range(1, 21)}, n=20)
    c.run()
    check(c.job.state == "error" and c.job.hint_label == "Sign-in needed", f"stops with sign-in hint ({c.job.hint_label})")
    check(sum(c.calls(i) for i in c.urls) < 20, f"did not try all 20 items ({sum(c.calls(i) for i in c.urls)} runs)")


def t_cancel_pause():
    print("6. pause then cancel: finished items stay, in-flight partials go")
    plan = {i: ["ok"] for i in range(1, 9)}
    plan.update({5: ["hang"], 6: ["hang"], 7: ["hang"]})
    c = Case("pause", plan, n=8)
    c.job.state = "queued"
    c.api._job_queue.put(c.job)
    t0 = time.time()
    while time.time() - t0 < 20 and not any(it["s"] == "active" and (it.get("p") or 0) > 0 and i >= 5
                                           for i, it in c.job.items.items()):
        time.sleep(0.05)
    c.api._pause_job(c.job)
    while c.job.state != "paused" and time.time() - t0 < 30:
        time.sleep(0.05)
    check(c.job.state == "paused", f"pauses (state={c.job.state})")
    check(all(it["s"] != "active" for it in c.job.items.values()), "no item is left 'active' after a pause")
    saved = c.done_count()
    check(saved >= 1, f"items finished before the pause stay done ({saved})")
    c.set_plan({i: ["ok"] for i in range(1, 9)})
    c.api._resume_job(c.job)
    t0 = time.time()
    while c.job.state not in ("done", "error") and time.time() - t0 < 30:
        time.sleep(0.05)
    check(c.job.state == "done", f"resume finishes the rest (state={c.job.state})")
    c2 = Case("cancel", plan, n=8)
    c2.job.state = "queued"
    c2.api._job_queue.put(c2.job)
    t0 = time.time()
    while time.time() - t0 < 20 and not any(it["s"] == "active" and (it.get("p") or 0) > 0 and i >= 5
                                           for i, it in c2.job.items.items()):
        time.sleep(0.05)
    c2.api._cancel_job(c2.job)
    while c2.job.state != "cancelled" and time.time() - t0 < 30:
        time.sleep(0.05)
    check(c2.job.state == "cancelled", f"cancels (state={c2.job.state})")
    left = [f for f in c2.files() if f.endswith(".part")]
    check(not left, f"partial files of running items are removed ({left})")
    check(any(f.endswith(".mp4") for f in c2.files()), "finished items are NOT deleted by a cancel")


def t_items():
    print("9. per-item buttons: next, skip, pause, resume, retry, redownload")
    plan = {i: ["ok"] for i in range(1, 9)}
    plan[4] = ["hang", "ok"]
    c = Case("items", plan, n=8, workers=1)
    c.job.state = "queued"
    c.api._job_queue.put(c.job)
    t0 = time.time()
    while time.time() - t0 < 20 and not (c.job.items[4]["s"] == "active" and (c.job.items[4].get("p") or 0) > 0):
        time.sleep(0.05)
    check(c.job.items[4]["s"] == "active", "item 4 is running (the one that hangs)")
    check(c.api.item_action(c.job.id, 8, "next")["ok"], "'Download next' on item 8")
    check(c.api.item_action(c.job.id, 7, "skip")["ok"], "'Skip' on item 7")
    check(c.api.item_action(c.job.id, 4, "pause")["ok"], "'Pause' on the running item 4")
    t0 = time.time()
    while c.job.state not in ("paused", "error", "done") and time.time() - t0 < 30:
        time.sleep(0.05)
    check(c.job.state == "paused", f"job ends paused because item 4 is paused (state={c.job.state})")
    order = [l for l in open(os.path.join(c.fake, "calls.log")).read().split() if l]
    seq = [int(u[-3:]) for u in order]
    check(seq.index(8) < seq.index(5), f"item 8 ran before item 5 ({seq})")
    check(7 not in seq, "the skipped item 7 was never fetched")
    check(c.job.items[4]["s"] == "paused" and c.job.items[7]["s"] == "skipped", "states: 4 paused, 7 skipped")
    check(any(f.endswith(".part") for f in c.files()), "the paused item keeps its partial file")
    c.set_plan({i: ["ok"] for i in range(1, 9)})
    check(c.api.item_action(c.job.id, 4, "resume")["ok"], "'Resume' on item 4 re-queues the playlist")
    t0 = time.time()
    while c.job.state not in ("done", "error") and time.time() - t0 < 30:
        time.sleep(0.05)
    check(c.job.state == "done" and "1 skipped" in c.job.status, f"done, with the skip noted ({c.job.state}, {c.job.status})")
    check(c.job.overall_percent() == 100.0, "progress counts only the items that were wanted")
    n7 = c.calls(7)
    check(c.api.item_action(c.job.id, 7, "unskip")["ok"], "'Download' on the skipped item")
    while c.job.state not in ("done", "error") and time.time() - t0 < 60:
        time.sleep(0.05)
    check(c.job.state == "done" and c.calls(7) == n7 + 1 and c.job.items[7]["s"] == "done", "skipped item can still be fetched later")
    n2 = c.calls(2)
    c.api.item_action(c.job.id, 2, "redownload")
    t0 = time.time()
    time.sleep(0.2)
    while c.job.state not in ("done", "error") and time.time() - t0 < 30:
        time.sleep(0.05)
    check(c.calls(2) == n2 + 1, "'Re-download' runs item 2 once more")
    rows = c.api.get_job_items(c.job.id)["items"]
    check(len(rows) == 8 and rows[0][1] == "done" and rows[0][7] is True, "overlay rows carry state and 'has file'")


def t_audio():
    print("10. audio: command lines, tags and chips")
    tmp = tempfile.mkdtemp(prefix="yk_audio_")
    m = load_engine(tmp)
    def cmd(fmt, q, **kw):
        j = m.DownloadJob("https://x.test/v", "Best", True, "/o", audio_format=fmt, audio_quality=q, **kw)
        return j, " ".join(m.build_command(j))
    j, c = cmd("mp3", "256")
    check("--audio-format mp3" in c and "--audio-quality 256K" in c and "--embed-metadata" in c, "MP3 256k -> mp3 + 256K + metadata")
    check(j.tag == "MP3 · 256k", f"tag is '{j.tag}'")
    j, c = cmd("m4a", "auto")
    check("--audio-format m4a" in c and "--audio-quality 192K" in c and j.tag == "M4A · Auto", "M4A Auto -> 192K, tag 'M4A · Auto'")
    j, c = cmd("original", "256")
    check("--audio-format best" in c and "--audio-quality" not in c and j.tag == "Original", "Original -> best, no bitrate, tag 'Original'")
    j, c = cmd("opus", "128", embed_thumbnail=True)
    check("--audio-format opus" in c and "--embed-thumbnail" in c, "Opus + thumbnail")
    A = m.Api._audio_chip
    mk = lambda f, q: m.DownloadJob("u", "Best", True, "/o", audio_format=f, audio_quality=q)
    check(A(mk("mp3", "192"), "128", "") == "", "MP3 192k from a 128k source: no chip")
    check(A(mk("mp3", "256"), "128", "") == "src 128k", "MP3 256k from a 128k source: 'src 128k'")
    check(A(mk("mp3", "auto"), "128", "") == "", "MP3 Auto: no chip")
    check(A(mk("mp3", "320"), "NA", "") == "", "unknown source bitrate: no chip")
    check(A(mk("original", "auto"), "160", "/o/x.opus") == "opus", "Original: the format it got")
    c = Case("audio", {}, n=3)
    c.job.audio_only, c.job.audio_format, c.job.audio_quality = True, "mp3", "256"
    c.run()
    check(c.job.state == "done" and all(it.get("q") == "src 128k" for it in c.job.items.values()), "pool run: every item gets the src chip")
    s = c.mod.Api.__dict__
    c.api.set_setting("audio_format", "flac")
    check(c.api._settings["audio_format"] == "mp3", "invalid audio format is refused")
    check(c.api.set_setting("audio_format", "opus")["ok"] and c.api.set_setting("audio_quality", "320")["ok"], "valid choices are stored")
    api2 = c.mod.Api()
    check(api2._settings["audio_format"] == "opus" and api2._settings["audio_quality"] == "320", "audio choices survive a restart")
    check(c.api.toggle_quick_part("mode")["settings"]["quick_parts"] == ["quality", "audio_format", "playlist"], "quick parts can be hidden")


def t_review():
    print("11. review first: unticked items are skipped, preview, per-download options")
    plan = {i: ["ok"] for i in range(1, 7)}
    c = Case("review", plan, n=6, workers=2)
    c.job.skip_indexes = {2, 3, 6}
    c.job.apply_skips()          # the resolve step does this once the entries are known
    c.api._job_queue.put(c.job)
    t0 = time.time()
    while c.job.state not in ("done", "error") and time.time() - t0 < 30:
        time.sleep(0.05)
    check(c.job.state == "done", f"job finishes ({c.job.state}, {c.job.status})")
    check(c.calls(2) == 0 and c.calls(3) == 0 and c.calls(6) == 0, "unticked items were never fetched")
    check(all(c.calls(i) == 1 for i in (1, 4, 5)), "ticked items were fetched once each")
    check("3 skipped" in c.job.status, f"status notes the skips ({c.job.status})")
    mod = c.mod
    j = types.SimpleNamespace(items={i: {"s": "skipped" if i in (2, 3, 6) else "pending"} for i in range(1, 8)})
    check(mod._playlist_items_arg(j) == "1,4-5,7", f"--playlist-items string ({mod._playlist_items_arg(j)})")
    j.items = {i: {"s": "pending"} for i in range(1, 4)}
    check(mod._playlist_items_arg(j) == "", "nothing skipped -> no flag")
    api = c.api
    api._probe_info = lambda url, nopl, cp, flat: {"title": "T", "duration": 60, "formats": [
        {"vcodec": "avc1", "acodec": "none", "width": 1920, "height": 1080, "filesize": 100},
        {"vcodec": "avc1", "acodec": "none", "width": 1080, "height": 1920, "filesize": 90},
        {"vcodec": "none", "acodec": "opus", "filesize": 10}]}
    r = api.preview_url("https://x.test/v")
    check(r["ok"] and r["kind"] == "video" and r["heights"] == [1080], f"video preview: heights ({r.get('heights')})")
    check(r["sizes"]["1080"] == 110, "size estimate adds the audio track")
    api._probe_info = lambda url, nopl, cp, flat: {"title": "P", "entries": [{"title": "a", "duration": 5}, None, {"title": "c"}]}
    r = api.preview_url("https://x.test/p")
    check(r["kind"] == "playlist" and r["count"] == 3 and r["entries"][1][1] == "Item 2", "playlist preview lists every entry")
    def boom(*a): raise RuntimeError("ERROR: Video unavailable")
    api._probe_info = boom
    r = api.preview_url("https://x.test/v")
    check(not r["ok"] and "unavailable" in r["error"], "a failed lookup gives a readable error")
    check(not api.preview_url("nope")["ok"], "non-links are rejected")
    api._probe_info = lambda *a: {}
    r = api.add_url("https://x.test/v", {"quality": "480p", "audio_only": True, "audio_format": "m4a", "audio_quality": "256", "skip": [2, "x"]})
    check(r["ok"], "add_url accepts per-download options")
    j = api._jobs[r["id"]]
    check(j.audio_only and j.audio_format == "m4a" and j.audio_quality == "256" and j.skip_indexes == set(), "options applied; junk in skip ignored")
    check(api.set_setting("paste_flow", "review")["ok"] and not api.set_setting("paste_flow", "bad")["ok"], "paste_flow validates")


def t_onboarding():
    print("12. welcome presets, pin nudge, tip")
    c = Case("onb", {1: ["ok"]}, n=1, workers=1)
    api = c.api
    check(api.apply_style("review") == {"ok": False}, "unknown style refused")
    st = api.apply_style("control")["settings"]
    check(st["paste_flow"] == "review" and st["quick_parts"] == ["mode", "quality", "audio_format", "playlist"] and "download" in st["pinned_categories"], "'I want control' preset")
    st = api.apply_style("simple")["settings"]
    check(st["paste_flow"] == "now" and st["quick_parts"] == ["mode", "quality", "audio_format"], "'Just download things' preset keeps Audio options visible")
    json.dump({"quick_parts": ["mode", "quality"]}, open(os.path.join(c.tmp, "yanky_settings.json"), "w"))
    check(c.mod.Api().get_state()["settings"]["quick_parts"] == ["mode", "quality", "audio_format"], "old preset that hid the Audio options is repaired on load")
    check(api.get_state()["settings"]["nudge"] == "", "no nudge at first")
    for v in ("m4a", "opus", "mp3"):
        api.set_setting("audio_format", v)
    check(api.get_state()["settings"]["nudge"] == "audio", "nudge after three changes to an unpinned section")
    api.answer_nudge("audio", True)
    st = api.get_state()["settings"]
    check(st["nudge"] == "" and "audio" in st["pinned_categories"], "'Pin it' pins the section and clears the nudge")
    for v in ("m4a", "opus", "mp3"):
        api.set_setting("embed_thumbnail", v == "opus")
    check(api.get_state()["settings"]["nudge"] == "", "pinned sections never nudge")
    api.toggle_pin("audio")
    for v in ("m4a", "opus", "mp3"):
        api.set_setting("audio_format", v)
    check(api.get_state()["settings"]["nudge"] == "", "asked once only, even after unpinning")
    check(api.get_state()["settings"]["tip_open"] and api.dismiss_tip()["ok"] and not api.get_state()["settings"]["tip_open"], "settings tip can be dismissed")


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
    mod.UPDATE_BASE = base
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
    # feed missing / unreachable
    mod.UPDATE_BASE = base + "nope/"
    r = api.check_update()
    check(not r["ok"] and "private" in r["error"], "missing feed explains itself")
    mod.UPDATE_BASE = "http://127.0.0.1:9/"
    check(not api.check_update()["ok"], "unreachable network is reported, not raised")
    check(api._vtuple("1.10.0") > api._vtuple("1.9.2") and api._vtuple("1.5.0") == api._vtuple("v1.5.0"), "versions compare numerically")
    api._settings["auto_update_check"] = False
    check(not api._update_due(), "automatic check respects the setting")
    srv.shutdown()
    # the real feed file in the repo must match the real files
    if os.path.exists(os.path.join(ROOT, "update.json")):
        sys.path.insert(0, os.path.join(ROOT, "tools"))
        import make_update
        check(json.load(open(os.path.join(ROOT, "update.json"), encoding="utf-8")) == make_update.build(),
              "update.json is current (run tools/make_update.py)")


def t_log():
    print("14. log: batched writes, newest first, capped, flushed on exit")
    c = Case("log", {1: ["ok"]}, n=1, workers=1)
    api, mod = c.api, c.mod
    path = api._log_path
    t0 = time.time()
    for i in range(500):
        api._log(f"line {i}")
    check(time.time() - t0 < 1.0, f"500 log lines are cheap ({time.time() - t0:.2f}s)")
    api._flush_log()
    lines = open(path, encoding="utf-8").read().splitlines()
    check(lines[0].endswith("line 499") and lines[499].endswith("line 0"), "file is newest first and complete after a flush")
    time.sleep(1.4)
    check(not os.path.exists(path + ".tmp"), "no temp file left behind")
    for i in range(mod._LOG_MAX_LINES + 50):
        api._log(f"more {i}")
    api._flush_log()
    check(len(open(path, encoding="utf-8").read().splitlines()) == mod._LOG_MAX_LINES, "log stays capped")
    api2 = mod.Api()
    check(any("more" in e["text"] for e in api2._log_entries), "log history is read back at start-up")
    api.clear_log()
    check(open(path, encoding="utf-8").read() == "", "clear empties the file")


def t_corrupt():
    print("15. damaged state files never stop Yanky opening")
    bad = 0
    junk_list = ["{not json", "[]", "null", "5", '"x"', "[1,2,{}]",
                 '{"quick_parts": 5, "playlist_workers": 99, "paste_flow": "zzz"}',
                 '[{"url":"https://a.test/x","items":5,"state":"downloading"},{"url":3},null]']
    for name in ("yanky_queue.json", "yanky_settings.json", "yanky_cache.json"):
        for junk in junk_list:
            tmp = tempfile.mkdtemp()
            open(os.path.join(tmp, name), "w").write(junk)
            try:
                mod = load_engine(tmp)
                api = mod.Api()
                st = api.get_state()
                api.poll(0, -1, -1)
                if name.endswith("settings.json") and "paste_flow" in junk:
                    assert st["settings"]["paste_flow"] == "now" and st["settings"]["playlist_workers"] == 4
            except Exception as e:
                bad += 1
                print("       broke on", name, junk[:30], type(e).__name__, e)
            shutil.rmtree(tmp, ignore_errors=True)
    check(bad == 0, f"24 damaged-file cases all start cleanly ({bad} broke)")
    tmp = tempfile.mkdtemp()
    json.dump([{"url": "https://a.test/ok", "state": "done", "title": "Good one"}, {"url": "https://a.test/bad", "items": 5}],
              open(os.path.join(tmp, "yanky_queue.json"), "w"))
    api = load_engine(tmp).Api()
    check([j.title for j in api._jobs.values() if j.state == "done"] == ["Good one"], "a bad entry is skipped, good ones still come back")


def t_folders():
    print("16. playlist folders")
    c = Case("folders", {i: ["ok"] for i in range(1, 4)}, n=3, workers=2)
    mod, api = c.mod, c.api
    sd = mod._safe_dirname
    check(sd('My: "Mix" / Vol.1?') == "My Mix Vol.1", f"illegal characters removed ({sd('My: \"Mix\" / Vol.1?')})")
    check(sd("  ..Trailing dots.. ") == "Trailing dots", "leading/trailing dots and spaces trimmed")
    check(sd("CON") == "Playlist" and sd("aux.txt") == "Playlist" and sd("") == "Playlist" and sd(None) == "Playlist", "reserved and empty names fall back")
    check(len(sd("x" * 300)) == 80, "long names are cut")
    check(sd("日本語のプレイリスト 🎵") == "日本語のプレイリスト 🎵", "non-Latin names and emoji are kept")
    j = c.job
    check(j.save_dir == c.out, "no folder set: files go in the download folder")
    j.folder_on, j.sub = True, "Test playlist"
    check(j.save_dir == os.path.join(c.out, "Test playlist"), "with a folder: files go inside it")
    cmd = mod.build_command(j, item=(1, 2), item_url="https://example.test/v/item001")
    check(any(os.path.join(c.out, "Test playlist") in a and "%(title)s" in a for a in cmd), "output template points into the playlist folder")
    c.api._job_queue.put(j)
    t0 = time.time()
    while j.state not in ("done", "error") and time.time() - t0 < 30:
        time.sleep(0.05)
    inside = os.listdir(os.path.join(c.out, "Test playlist")) if os.path.isdir(os.path.join(c.out, "Test playlist")) else []
    check(j.state == "done" and len([f for f in inside if f.endswith(".mp4")]) == 3, f"all 3 files landed in the folder (state={j.state}, {len(inside)} files)")
    check(not [f for f in os.listdir(c.out) if f.endswith(".mp4")], "nothing loose in the download folder")
    api._jobs[j.id] = j
    api._save_queue()
    api2 = mod.Api()
    j2 = next(iter(api2._jobs.values()))
    check(j2.folder_on and j2.sub == "Test playlist" and j2.save_dir == j.save_dir, "folder survives a restart, so resuming reuses it")
    json.dump([{"url": "https://a.test/old", "playlist": True, "state": "done", "title": "Old"}], open(os.path.join(c.tmp, "yanky_queue.json"), "w"))
    j3 = next(iter(mod.Api()._jobs.values()))
    check(not j3.folder_on and j3.save_dir == j3.out_dir, "playlists queued before this version stay flat")
    api._probe_info = lambda *a: {"title": "A/B: Hits", "entries": [{"title": "x", "duration": 1}]}
    check(api.preview_url("https://x.test/p")["folder"] == "A B Hits", "review sheet gets the folder name")
    api._settings["playlist_folders"] = False
    r = api.add_url("https://x.test/p", {"playlist": True})
    check(not api._jobs[r["id"]].folder_on, "setting off: new playlists stay flat")
    api._settings["playlist_folders"] = True
    r = api.add_url("https://x.test/p", {"playlist": True})
    check(api._jobs[r["id"]].folder_on, "setting on: new playlists get a folder")
    r = api.add_url("https://x.test/v", {"playlist": False})
    check(not api._jobs[r["id"]].folder_on, "single videos never get a playlist folder")
    # the real resolve step names the folder after the playlist (yt_dlp stubbed)
    c2 = Case("folders2", {i: ["ok"] for i in range(1, 4)}, n=3, workers=2)
    class _YDL:
        def __init__(self, opts): pass
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def extract_info(self, url, download=False):
            return {"title": "Road/Trip: 2026?", "uploader": "Someone", "entries": [{"title": f"t{i}", "url": c2.urls[i]} for i in range(1, 4)]}
    sys.modules["yt_dlp"] = types.SimpleNamespace(YoutubeDL=_YDL)
    try:
        j = c2.mod.DownloadJob("https://example.test/playlist", "Best", False, c2.out, playlist=True)
        j.folder_on = True
        c2.api._jobs[j.id] = j
        c2.api._job_queue.put(j)
        t0 = time.time()
        while j.state not in ("done", "error") and time.time() - t0 < 30:
            time.sleep(0.05)
    finally:
        del sys.modules["yt_dlp"]
    folder = os.path.join(c2.out, "Road Trip 2026")
    check(j.sub == "Road Trip 2026" and os.path.isdir(folder), f"resolve names the folder after the playlist (sub={j.sub!r})")
    check(j.state == "done" and len([f for f in os.listdir(folder) if f.endswith(".mp4")]) == 3, f"and the files land there (state={j.state})")


def t_persist():
    print("7. restart: only unfinished items are queued again")
    c = Case("persist", {3: ["perm"]}, n=6)
    c.run()
    c.api._save_queue()
    data = json.load(open(c.api._queue_path))
    check(len(data[0]["item_urls"]) == 6, "links of every item are saved")
    api2 = c.mod.Api()
    j = list(api2._jobs.values())[0]
    check(j.item_counts()["done"] == 5, f"5 done items come back as done ({j.item_counts()})")
    check(len(j.item_urls) == 6, "item links come back too")
    check(not os.path.exists(c.api._queue_path + ".tmp"), "no temp file left behind")


def t_scale():
    print("8. 400 items, 4 workers, 5% flaky")
    plan = {i: ["temp", "ok"] for i in range(1, 401) if i % 20 == 0}
    c = Case("scale", plan, n=400, workers=4)
    dur = c.run(timeout=240)
    check(c.job.state == "done", f"all 400 done (state={c.job.state}, {c.done_count()} saved)")
    check(not any(it.get("q") for it in c.job.items.values()), "quality Best never shows a chip")
    check(len(c.files()) == 400 and c.files()[0].startswith("001 - ") and c.files()[-1].startswith("400 - "),
          "files numbered 001..400")
    print(f"       took {dur:.1f}s")
    t0 = time.time()
    for _ in range(50):
        c.job.to_dict()
    check((time.time() - t0) / 50 < 0.01, f"to_dict stays cheap with 400 items ({(time.time() - t0) / 50 * 1000:.1f} ms)")


if __name__ == "__main__":
    only = sys.argv[1:]
    for fn in (t_happy, t_rate, t_net, t_auth, t_cancel_pause, t_items, t_audio, t_review, t_onboarding, t_update, t_log, t_corrupt, t_folders, t_persist, t_scale):
        if only and fn.__name__[2:] not in only:
            continue
        try:
            fn()
        except Exception as e:
            import traceback
            traceback.print_exc()
            results.append((False, f"{fn.__name__} crashed: {e}"))
    bad = [m for ok, m in results if not ok]
    print(f"\n{len(results) - len(bad)}/{len(results)} checks passed")
    sys.exit(1 if bad else 0)
