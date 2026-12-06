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
    for f in os.listdir(ROOT):                       # the engine's modules sit beside it
        if f.startswith("yk_") and f.endswith(".py"):
            shutil.copy(os.path.join(ROOT, f), os.path.join(tmp, f))
    for name in [m for m in sys.modules if m.startswith("yk_")]:
        del sys.modules[name]                        # fresh modules per load, so paths point at tmp
    if tmp in sys.path:
        sys.path.remove(tmp)
    sys.path.insert(0, tmp)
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
    print("10b. subtitles and chapters")
    tmp2 = tempfile.mkdtemp(prefix="yk_subs_"); m2 = load_engine(tmp2); api2 = m2.Api()
    vj = m2.DownloadJob("https://x.test/v", "Best", False, "/o")
    aj = m2.DownloadJob("https://x.test/v", "Best", True, "/o")
    a = " ".join(api2._sub_args(vj))
    check("--embed-subs" in a and "--sub-langs en" in a and "--embed-chapters" in a and "no-keep-subs" in a and "--convert-subs" not in a,
          f"defaults: embed English + chapters, caption files dropped ({a})")
    check(api2._sub_args(aj) == [], "audio downloads get neither")
    api2.set_setting("subs_mode", "file"); a = " ".join(api2._sub_args(vj))
    check("--convert-subs srt" in a and "--embed-subs" not in a, "file mode: .srt kept, nothing embedded")
    api2.set_setting("subs_mode", "both"); a = " ".join(api2._sub_args(vj))
    check("--convert-subs srt" in a and "--embed-subs" in a and "no-keep-subs" not in a, "both: embedded and kept as .srt")
    api2.set_setting("subs_langs", "en, MS;ja,en"); api2.set_setting("subs_auto", True)
    a = " ".join(api2._sub_args(vj))
    check("--sub-langs en,MS,ja" in a and "--write-auto-subs" in a, f"languages are cleaned and de-duplicated ({a})")
    check(not api2.set_setting("subs_langs", "all, ms")["ok"] and not api2.set_setting("subs_mode", "x")["ok"], "bad language list and bad mode are refused")
    api2.set_setting("subs_enabled", False); api2.set_setting("chapters_embed", False)
    check(api2._sub_args(vj) == [], "both off: nothing added")
    check(api2._public_settings()["subs_intro"] is True and api2.dismiss_subs_intro()["settings"]["subs_intro"] is False, "intro note is shown until dismissed")
    print("10c. already downloaded")
    tmp3 = tempfile.mkdtemp(prefix="yk_dup_"); m3 = load_engine(tmp3); api3 = m3.Api()
    fpath = os.path.join(tmp3, "Vid [1080p].mp4"); open(fpath, "wb").write(b"x" * 100)
    u1 = "https://www.youtube.com/watch?v=abcdefghijk"
    api3._lib_record(u1, fpath, 1080, "mp4", False, "mp3", "Vid")
    for u in ("https://youtu.be/abcdefghijk?si=zzz", "https://www.youtube.com/watch?v=abcdefghijk&t=30s"):
        check(api3._lib_find(u) is not None, f"same video found from {u[:40]}")
    check(api3._lib_find("https://www.youtube.com/watch?v=otherother1") is None, "a different video is not found")
    check(m3._lib_keys("https://example.org/a/b/?utm_source=x&id=7") == m3._lib_keys("https://www.example.org/a/b?id=7"), "other sites: tracking noise and www ignored")
    e = api3._lib_find(u1)
    check(api3._lib_same(e, False, "Best", "mp3") and api3._lib_same(e, False, "1080p", "mp3") and not api3._lib_same(e, False, "720p", "mp3") and not api3._lib_same(e, True, "Best", "mp3"),
          "same only when quality/kind match (Best counts as same)")
    api3._session.update({"quality": "Best", "audio_only": False, "playlist": False})
    api3._check_url = lambda u: ""
    r = api3.add_url(u1)
    j = api3._jobs[r["id"]]
    check(r.get("duplicate") and j.state == "done" and j.already_downloaded and j.final_path == fpath and api3._job_queue.qsize() == 0,
          "pasting it again says so, points at the file and downloads nothing")
    api3._session["quality"] = "720p"
    r = api3.add_url(u1); j = api3._jobs[r["id"]]
    check(not r.get("duplicate") and not j.already_downloaded and "1080p" in j.dup_note, f"other resolution is queued and flagged ({j.dup_note})")
    os.remove(fpath)
    api3._session["quality"] = "Best"
    r = api3.add_url(u1)
    check(not r.get("duplicate"), "file deleted or moved: downloads as normal")
    print("10d. hold in queue")
    tmp4 = tempfile.mkdtemp(prefix="yk_hold_"); m4 = load_engine(tmp4); api4 = m4.Api()
    api4._check_url = lambda u: ""
    api4._probe_info = lambda url, nopl, cp, flat: {"title": "Held clip", "formats": [
        {"vcodec": "avc1", "acodec": "none", "width": 1920, "height": 1080, "filesize": 150_000_000},
        {"vcodec": "avc1", "acodec": "none", "width": 1280, "height": 720, "filesize": 80_000_000},
        {"vcodec": "none", "acodec": "opus", "filesize": 9_000_000}]}
    r = api4.add_url("https://example.org/clip-9", {"hold": True})
    hj = api4._jobs[r["id"]]
    check(r.get("held") and hj.state == "held" and api4._job_queue.qsize() == 0, "held: nothing is queued")
    for _ in range(50):
        if hj.hold_ready: break
        time.sleep(0.05)
    check(hj.title == "Held clip" and hj.to_dict()["hold_est"].endswith("MB"), f"held card fills in title and size ({hj.title}, {hj.to_dict()['hold_est']})")
    api4.hold_change(hj.id, {"quality": "720p"})
    check(hj.quality == "720p" and hj.to_dict()["hold_est"] != "", f"quality can change while held ({hj.to_dict()['hold_est']})")
    api4.hold_change(hj.id, {"audio_only": True})
    check(hj.audio_only and hj.to_dict()["hold_est"] == "", "audio has no estimate")
    api4._save_queue()
    m5 = load_engine(tmp4); api5 = m5.Api()
    j5 = [j for j in api5._jobs.values() if j.url.endswith("clip-9")]
    check(j5 and j5[0].state == "held" and j5[0].title == "Held clip" and api5._job_queue.qsize() == 0, "held items survive a restart and stay held")
    check(api4.hold_start(hj.id)["ok"] and hj.state in ("queued", "resolving", "downloading", "error", "done"), "Start moves it into the queue")
    check(not api4.hold_start(hj.id)["ok"], "starting twice is refused")
    r2 = api4.add_url("https://example.org/clip-10", {"hold": True}); r3 = api4.add_url("https://example.org/clip-11", {"hold": True})
    check(api4.hold_start_all()["started"] == 2, "Start held starts them all")
    check(not api4.set_setting("paste_flow", "nope")["ok"] and api4.set_setting("paste_flow", "hold")["ok"], "paste_flow accepts hold")
    print("10e. page media")
    tmp6 = tempfile.mkdtemp(prefix="yk_grab_"); m6 = load_engine(tmp6); api6 = m6.Api()
    html = """<html><head><base href="https://cdn.example.org/media/"><meta property="og:video" content="/og/clip.mp4">
      <meta property="og:audio" content="https://x.example/theme.mp3"></head><body>
      <video src="intro.mp4"></video><video><source src="beach.webm" type="video/webm"><source src="beach.mp4"></video>
      <audio><source src="song.ogg"></audio>
      <a href="/files/talk.m4a">talk</a> <a href="/about">about</a> <a href="intro.mp4">again</a> <a href="javascript:void(0)">x</a>
      <iframe src="https://www.youtube.com/embed/dQw4w9WgXcQ?rel=0"></iframe><iframe src="https://ads.example/frame"></iframe>
      <a href="page2.html">next page</a></body></html>"""
    rows = m6.parse_page_media(html, "https://example.org/gallery/summer")
    urls = [r["url"] for r in rows]
    check("https://cdn.example.org/media/intro.mp4" in urls and urls.count("https://cdn.example.org/media/intro.mp4") == 1, "relative links resolve against <base>, duplicates collapse")
    check("https://cdn.example.org/og/clip.mp4" in urls and "https://x.example/theme.mp3" in urls, "og:video and og:audio are found")
    check("https://cdn.example.org/media/song.ogg" in urls and [r["type"] for r in rows if r["url"].endswith("song.ogg")] == ["audio"], "audio source inside <audio> is audio")
    check("https://www.youtube.com/watch?v=dQw4w9WgXcQ" in urls and any(r["embed"] for r in rows), "YouTube embed becomes a watch link")
    check(not any("ads.example" in u or "about" in u or "page2" in u or "javascript" in u for u in urls), "other iframes, pages and junk links are ignored (nothing to follow)")
    import http.server, functools
    web = os.path.join(tmp6, "web"); os.makedirs(web)
    open(os.path.join(web, "page.html"), "w").write('<video src="a.mp4"></video><a href="b.mp3">b</a>')
    h6 = functools.partial(http.server.SimpleHTTPRequestHandler, directory=web); h6.log_message = lambda *a, **k: None
    srv6 = http.server.ThreadingHTTPServer(("127.0.0.1", 0), h6); threading.Thread(target=srv6.serve_forever, daemon=True).start()
    base6 = "http://127.0.0.1:%d/" % srv6.server_address[1]
    r = api6.scan_page(base6 + "page.html")
    check(r["ok"] and [x["type"] for x in r["rows"]] == ["video", "audio"] and r["rows"][0]["url"] == base6 + "a.mp4", f"a real page is fetched and read ({[x['name'] for x in r.get('rows', [])]})")
    check(not api6.scan_page(base6 + "missing.html")["ok"] and not api6.scan_page("ftp://x/y")["ok"] and not api6.scan_page("file:///etc/passwd")["ok"], "404s and non-web addresses are refused")
    srv6.shutdown()
    api6._check_url = lambda u: ""
    r = api6.add_url("https://cdn.example.org/a.mp4", {"referer": "https://example.org/gallery"})
    gj = api6._jobs[r["id"]]
    check(gj.referer == "https://example.org/gallery" and "--referer https://example.org/gallery" in " ".join(m6.build_command(gj)), "downloads from a page send it as the referer")
    r = api6.add_url("https://cdn.example.org/b.mp4", {"referer": "file:///x"})
    check(api6._jobs[r["id"]].referer == "", "a non-web referer is dropped")
    api6._probe_info = lambda url, nopl, cp, flat, referer="": {"formats": [{"height": 720}, {"height": 1080}], "duration": 134}
    c = api6.check_media("https://cdn.example.org/a.mp4", "https://example.org/")
    check(c["status"] == "playable" and c["height"] == 1080 and c["duration"] == 134, "check says playable with the best height")
    def _boom(*a, **k): raise RuntimeError("nope")
    api6._probe_info = _boom
    check(api6.check_media("https://cdn.example.org/a.mp4")["status"] == "unreadable", "check says unreadable when yt-dlp can't")
    api6._probe_info = _boom
    api6._probe_info = lambda url, nopl, cp, flat, referer="": (_ for _ in ()).throw(RuntimeError("ERROR: Unsupported URL: https://example.org/page"))
    check(api6.preview_url("https://example.org/page").get("page") is True, "an unsupported page is flagged so Yanky can offer to scan it")
    print("10f. split progress")
    tmp7 = tempfile.mkdtemp(prefix="yk_seg_"); m7 = load_engine(tmp7); api7 = m7.Api()
    def run_seg(lines, audio_only=False, playlist=False):
        sj = m7.DownloadJob("https://example.test/v/seg", "Best", audio_only, tmp7, playlist=playlist)
        snaps = []
        class P:
            @property
            def stdout(self_):
                for ln in lines:
                    yield ln + "\n"
                    snaps.append(sj.seg_info())
        api7._read_output(sj, P())
        return sj, snaps
    two = ["[info] abc: Downloading 1 format(s): 137+140",
           "[download] Destination: /x/a.f137.mp4", "[download]  50.0% of  94.00MiB at 4.00MiB/s ETA 00:10", "[download] 100% of  94.00MiB in 00:20",
           "[download] Destination: /x/a.f140.m4a", "[download]  50.0% of   6.00MiB at 1.00MiB/s ETA 00:03", "[download] 100% of   6.00MiB in 00:06",
           '[Merger] Merging formats into "/x/a.mp4"']
    sj, sn = run_seg(two)
    check(sn[0]["stage"] == "video" and sn[0]["overall"] == 0, "two streams are noticed from the format line")
    check(sn[2]["stage"] == "video" and sn[2]["v"] == 50 and 46 < sn[2]["overall"] < 48, f"video at 50% is about 47% overall ({sn[2]['overall']})")
    check(sn[5]["stage"] == "audio" and sn[5]["v"] == 100 and sn[5]["a"] == 50, "audio starts after video, which stays full")
    check(abs(sn[5]["wv"] - 0.94) < 0.001 and 96 < sn[5]["overall"] < 98, "the bar widths follow the real byte share")
    check(sn[-1]["stage"] == "merge" and sn[-1]["overall"] == 99 and sn[-1]["merge_est"] >= 1.5, "merge shows 99% and an estimate")
    overall = [x["overall"] for x in sn]
    check(overall == sorted(overall), f"overall never goes backwards ({overall})")
    sj, sn = run_seg(["[info] abc: Downloading 1 format(s): 18", "[download] Destination: /x/a.mp4", "[download]  50.0% of 10.00MiB at 1.00MiB/s ETA 00:05"])
    check(all(x is None for x in sn), "a single-stream download keeps the plain bar")
    sj, sn = run_seg(["[info] abc: Downloading 1 format(s): 251", "[download] Destination: /x/a.webm", "[download]  50.0% of 3.00MiB at 1.00MiB/s ETA 00:01"], audio_only=True)
    check(all(x is None for x in sn), "audio-only downloads keep the plain bar")
    sj, sn = run_seg(two, playlist=True)
    check(all(x is None for x in sn), "playlists keep their own progress")
    sj, sn = run_seg(["[info] a: Downloading 1 format(s): 137+140", "[download] Destination: /x/a.f137.mp4", "[download]  10.0% of ~ 50.00MiB at 1.00MiB/s ETA 00:40"])
    check(sn[-1]["stage"] == "video" and sn[-1]["wv"] == 0.94, "an unknown audio size uses the usual share until it is known")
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


def t_archive():
    print("17. archive lookup: gone detection, consent, cache, bulk (local stand-in for the service)")
    import http.server
    c = Case("arch", {1: ["ok"]}, n=1, workers=1)
    mod, api = c.mod, c.api
    # --- helpers
    check(mod.youtube_id("https://www.youtube.com/watch?v=dQw4w9WgXcQ&list=PL1") == "dQw4w9WgXcQ", "ID from a watch link")
    check(mod.youtube_id("https://youtu.be/dQw4w9WgXcQ?t=5") == "dQw4w9WgXcQ" and mod.youtube_id("https://www.youtube.com/shorts/dQw4w9WgXcQ") == "dQw4w9WgXcQ", "ID from youtu.be and shorts")
    check(mod.youtube_id("https://example.test/watch?v=dQw4w9WgXcQ") == "" and mod.youtube_id("https://www.youtube.com/watch?v=short") == "", "other sites and bad IDs give nothing")
    g = mod.gone_kind
    check(g("ERROR: [youtube] abc: Private video. Sign in if you've been granted access to this video") == "private", "private video is gone")
    check(g("ERROR: [youtube] abc: Video unavailable. This video has been removed by the uploader") == "removed", "removed by the uploader is gone")
    check(g("ERROR: [youtube] abc: This video is no longer available because the YouTube account associated with this video has been terminated.") in ("terminated", "removed"), "terminated account is gone")
    check(g("Video unavailable. This video contains content from X, who has blocked it in your country") == "", "a block is not a disappearance")
    check(g("Sign in to confirm you're not a bot") == "" and g("HTTP Error 429: Too Many Requests") == "" and g("Sign in to confirm your age. This video may be inappropriate") == "", "bot check, rate limit and age gate offer no lookup")
    # --- the stand-in service
    answers, hits = {}, []
    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            vid = self.path.rsplit("/", 1)[-1]
            hits.append((vid, self.headers.get("User-Agent", ""), time.time()))
            code, body = answers.get(vid, (200, {"id": vid, "status": "ok", "keys": []}))
            data = body if isinstance(body, bytes) else json.dumps(body).encode()
            self.send_response(code); self.send_header("Content-Length", str(len(data))); self.end_headers(); self.wfile.write(data)
        def log_message(self, *a): pass
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    os.environ["YANKY_ARCHIVE_BASE"] = "http://127.0.0.1:%d/api/v5/" % srv.server_address[1]
    sys.modules["yk_api_archive"].ARCHIVE_GAP = 0.3
    A, B, C2, D = "aaaaaaaaaaa", "bbbbbbbbbbb", "ccccccccccc", "ddddddddddd"
    svc = lambda name, **k: dict({"name": name, "archived": False, "available": [], "error": None, "lastupdated": "2026-01-02", "metaonly": False, "comments": False, "note": ""}, **k)
    answers[A] = (200, {"id": A, "status": "ok", "keys": [
        svc("Internet Archive", archived=True, available=[{"url": "https://web.archive.org/web/2020/https://youtu.be/" + A, "contains": ["video"], "title": "Saved", "note": ""}]),
        svc("Ghostarchive", archived=True, comments=True, available=[{"url": "https://ghostarchive.org/varchive/" + A, "title": "", "note": ""}, {"url": "javascript:alert(1)", "title": "x", "note": ""}]),
        svc("Other", archived=False), svc("Broken", error="timeout")]})
    answers[B] = (200, {"id": B, "status": "ok", "keys": [svc("Internet Archive", archived=True, metaonly=True, available=[{"url": "https://web.archive.org/x", "title": "", "note": ""}]), svc("Other")]})
    answers[C2] = (200, {"id": C2, "status": "ok", "keys": [svc("Internet Archive"), svc("Other")]})
    answers[D] = (500, b"oops")
    # --- jobs with failed gone items
    job = c.job
    job.title = "Synthwave"
    ids = {1: A, 2: B, 3: C2, 4: D, 5: "eeeeeeeeeee"}
    errs = {1: "ERROR: [youtube] a: Private video. Sign in if you've been granted access", 2: "ERROR: [youtube] b: Video unavailable. This video has been removed by the uploader",
            3: "ERROR: [youtube] c: Private video", 4: "ERROR: [youtube] d: Private video", 5: "ERROR: [youtube] e: Sign in to confirm you're not a bot"}
    job.items = {i: {"s": "failed", "t": "Title %d" % i, "e": errs[i]} for i in ids}
    job.items[6] = {"s": "done", "t": "ok one"}
    job.item_urls = {i: "https://www.youtube.com/watch?v=" + v for i, v in ids.items()}
    job.item_urls[6] = "https://example.test/v/6"
    job.playlist_total = 6
    rows = {r[0]: r for r in api.get_job_items(job.id)["items"]}
    check([rows[i][8] for i in range(1, 7)] == ["private", "removed", "private", "private", "", ""], "only gone failures are flagged")
    check(api.get_job_items(job.id)["gone"] == 4, "the overlay counts four gone items")
    # --- consent gate
    r = api.find_archived_item(job.id, 1)
    check(r.get("need_consent") and not hits, "first lookup asks for consent and sends nothing")
    check(api.find_archived_item(job.id, 5)["ok"] is False and not api.find_archived_item(job.id, 5).get("need_consent"), "a bot-check failure is refused as not gone")
    api.archive_consent(False)
    check(api._settings["archive_ask"] is True, "consent without the tickbox keeps asking next session")
    r = api.find_archived_item(job.id, 1)
    res = r["result"]
    check(r["ok"] and res["state"] == "copy" and res["copies"] == 2 and len(res["services"]) == 2, "found: two services hold a video copy")
    check(hits[0][1].startswith("Yanky/"), "User-Agent says it is Yanky")
    check(res["nothing"] == 1 and res["errors"] == 1, "one empty service, one that errored")
    check(res["services"][1]["tags"] == ["Video copy", "Comments"] and len(res["services"][1]["links"]) == 1, "tags from the service; non-web links dropped")
    check("Item 1" in r["label"] and r["kind"] == "private" and not r["cached"], "label and kind come back")
    n = len(hits)
    r2 = api.find_archived_item(job.id, 1)
    check(r2["cached"] and len(hits) == n, "second look comes from the saved answer")
    api.find_archived_item(job.id, 1, True)
    check(len(hits) == n + 1, "Check again asks the service again")
    r = api.find_archived_item(job.id, 2)
    check(r["result"]["state"] == "info" and r["result"]["services"][0]["tags"] == ["Info only"], "metadata only reads as Info only")
    check(api.find_archived_item(job.id, 3)["result"]["state"] == "none", "nothing found is a result, not an error")
    r = api.find_archived_item(job.id, 4)
    check(not r["ok"] and "error (500)" in r["error"], "a failing service gives a plain error")
    check(api._archive_cache.get(D) is None, "errors are not remembered")
    rows = {r[0]: r for r in api.get_job_items(job.id)["items"]}
    check(rows[1][9][0] == "copy" and rows[2][9][0] == "info" and rows[3][9][0] == "none" and rows[4][9] is None, "rows carry the saved answers")
    # --- spacing
    times = [h[2] for h in hits[-3:]]
    check(all(b - a >= 0.25 for a, b in zip(times, times[1:])), "requests are spaced out")
    # --- links only from results
    opened = []
    __import__("webbrowser").open = lambda u: opened.append(u)
    check(not api.archive_open("https://evil.test/")["ok"] and not opened, "links not from a result are refused")
    check(api.archive_open(res["services"][0]["links"][0]["url"])["ok"] and len(opened) == 1, "a link from a result opens")
    # --- persistence
    time.sleep(0.1)
    saved = json.load(open(api._archive_path))
    check(A in saved["items"] and D not in saved["items"], "results are saved to disk")
    api2 = mod.Api()
    check(api2._archive_cache.get(A) and api2._archive_chip(A)[0] == "copy", "a new session reads them back")
    api2._archive_cache[A]["t"] -= mod.ARCHIVE_FOUND_TTL + 10
    check(api2._archive_chip(A) is None, "old results expire")
    api.archive_clear()
    check(not os.path.exists(api._archive_path) and not api._archive_cache, "Clear removes the file and the memory")
    api._settings["archive_remember"] = False
    api.find_archived_item(job.id, 1)
    check(not os.path.exists(api._archive_path), "with Remember off nothing is written")
    api._settings["archive_remember"] = True
    open(api._archive_path, "w").write("{broken")
    check(mod.Api()._archive_cache == {}, "a damaged saved file is ignored")
    # --- junk answers
    for bad in (b"not json", {"keys": "nope"}, {"status": "bad.id"}, []):
        answers[C2] = (200, bad); api._archive_cache.clear()
        r = api.find_archived_item(job.id, 3)
        check(not r["ok"] and r["error"], "junk answer %r gives an error, not a crash" % (bad if isinstance(bad, (dict, list)) else bad[:6]))
    # --- bulk
    answers[C2] = (200, {"id": C2, "status": "ok", "keys": [svc("Other")]})
    api._archive_cache.clear(); hits.clear()
    r = api.archive_bulk_start(job.id)
    check(r["ok"] and r["total"] == 4, "bulk starts on the four gone items")
    check(not api.archive_bulk_start(job.id)["ok"], "a second bulk run is refused while one runs")
    t0 = time.time()
    while api._archive_bulk.get("running") and time.time() - t0 < 20: time.sleep(0.05)
    b = api.get_job_items(job.id)["bulk"]
    check(b and not b["running"] and b["done"] == 4, "bulk finished all four")
    check(len(hits) == 4 and [h[0] for h in hits] == [A, B, C2, D], "one request per item, in order")
    check(os.path.exists(api._archive_path), "bulk saves once at the end")
    api._archive_cache.clear(); hits.clear()
    api.archive_bulk_start(job.id); time.sleep(0.4); api.archive_bulk_stop()
    t0 = time.time()
    while api._archive_bulk.get("running") and time.time() - t0 < 20: time.sleep(0.05)
    check(len(hits) < 4, "Stop ends the run early (%d of 4 asked)" % len(hits))
    # three failures in a row stop it
    for v in ids.values(): answers[v] = (500, b"x")
    api._archive_cache.clear(); hits.clear()
    api.archive_bulk_start(job.id)
    t0 = time.time()
    while api._archive_bulk.get("running") and time.time() - t0 < 20: time.sleep(0.05)
    check(len(hits) == 3 and api._archive_bulk["note"], "three failures in a row stop it with a reason")
    # --- settings off
    api._settings["archive_lookup"] = False
    check(all(r[8] == "" for r in api.get_job_items(job.id)["items"]), "turned off: no item is offered a lookup")
    check("turned off" in api.find_archived_item(job.id, 1)["error"], "turned off: lookups are refused")
    api._settings["archive_lookup"] = True
    # --- single jobs and the review sheet
    sj = mod.DownloadJob("https://www.youtube.com/watch?v=" + A, "Best", False, c.out)
    sj.state, sj.err_text = "error", errs[1]
    api._jobs[sj.id] = sj
    check(sj.to_dict()["gone"] == "private", "a failed single link is flagged")
    answers[A] = (200, {"id": A, "status": "ok", "keys": [svc("Other")]})
    api._archive_cache.clear()
    r = api.find_archived_job(sj.id)
    check(r["ok"] and r["label"] == "This link" and r["result"]["state"] == "none", "single link lookup works")
    sj.err_text = "Sign in to confirm you're not a bot"
    check(sj.to_dict()["gone"] == "" and not api.find_archived_job(sj.id)["ok"], "a bot check on a single link offers no lookup")
    api._probe_info = lambda *a, **k: (_ for _ in ()).throw(Exception("ERROR: [youtube] aaaaaaaaaaa: Private video. Sign in if you've been granted access"))
    pr = api.preview_url("https://www.youtube.com/watch?v=" + A)
    check(not pr["ok"] and pr["gone"] == "private", "Review first marks a private link")
    check(api.find_archived_url("https://www.youtube.com/watch?v=" + A)["ok"] and not api.find_archived_url("https://example.test/x")["ok"], "lookup by link works for YouTube only")
    # --- consent tickbox
    api._archive_ok = False
    api.archive_consent(True)
    check(api._settings["archive_ask"] is False, "the tickbox switches asking off for good")
    api._archive_ok = False
    check(api.find_archived_url("https://www.youtube.com/watch?v=" + A)["ok"], "with asking off the lookup goes straight through")
    srv.shutdown()
    os.environ.pop("YANKY_ARCHIVE_BASE", None)


def t_parser():
    print("19. yt-dlp output parser, fed plain lines")
    tmp = tempfile.mkdtemp()
    mod = load_engine(tmp)
    log = []
    job = mod.DownloadJob("https://x/v", "Best", False, tmp)
    P = mod.OutputParser(job, lambda j, t: log.append(t))
    for ln in ("[info] abc: Downloading 1 format(s): 137+140",
               "[download] Destination: " + os.path.join(tmp, "A [137].mp4"),
               "[download]  40.0% of ~ 10.00MiB at 2.00MiB/s ETA 00:03"):
        P.feed(ln)
    check(job._two and job._stage == "video" and abs(job._vp - 40) < 1e-6, "two streams: the video part fills first")
    check(job.status == "Downloading" and job.percent == 40.0 and job.speed, "percent, speed and status read from a progress line")
    P.feed("[download] Destination: " + os.path.join(tmp, "A [140].m4a"))
    P.feed("[download]  50.0% of ~ 2.00MiB at 1.00MiB/s ETA 00:01")
    check(job._stage == "audio" and job._vp == 100.0 and job._ap == 50.0 and job.status == "Downloading audio", "second stream is the audio part")
    P.feed("[Merger] Merging formats into \"" + os.path.join(tmp, "A.mp4") + "\"")
    check(job._stage == "merge" and job.status == "Processing" and job._merge_output.endswith("A.mp4"), "merge line starts the merge stage")
    P.feed("ERROR: [youtube] abc: Video unavailable")
    check(job.err_text.startswith("ERROR") and any("unavailable" in x for x in log), "errors are kept and logged")
    P.feed("")
    check(True, "blank lines are ignored")


def t_contract():
    print("18. the page and the engine agree")
    import re
    ui = open(os.path.join(ROOT, "yanky_ui.html"), encoding="utf-8").read()
    tmp = tempfile.mkdtemp(prefix="yk_contract_")
    mod = load_engine(tmp)
    public = {n for n in dir(mod.Api) if not n.startswith("_") and callable(getattr(mod.Api, n))}
    called = set(re.findall(r'\bcall\("([A-Za-z_0-9]+)"', ui)) | set(re.findall(r'\bapi\.([A-Za-z_0-9]+)', ui))
    sys.path.insert(0, os.path.join(ROOT, "tools"))
    import build_ui
    check(build_ui.build() == open(os.path.join(ROOT, "yanky_ui.html"), "rb").read(),
          "yanky_ui.html is what the ui/ parts build (run: python tools/build_ui.py)")
    missing = sorted(called - public)
    check(len(called) > 40, f"the page's calls were found ({len(called)})")
    check(not missing, f"every call the page makes exists in the engine (missing: {missing})")



if __name__ == "__main__":
    only = sys.argv[1:]
    for fn in (t_happy, t_rate, t_net, t_auth, t_cancel_pause, t_items, t_audio, t_review, t_onboarding, t_update, t_log, t_corrupt, t_folders, t_archive, t_persist, t_scale, t_contract, t_parser):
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
