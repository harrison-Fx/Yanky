"""Review first, onboarding and the archive lookup."""
import importlib.util, types, json, os, shutil, sys, tempfile, threading, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *  # noqa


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

def t_intake():
    print("20. Add links: several links at once")
    tmp = tempfile.mkdtemp(prefix="yk_intake_"); mod = load_engine(tmp); api = mod.Api()
    have = os.path.join(tmp, "Saved [720p].mp4"); open(have, "wb").write(b"x" * 50)
    api._lib_record("https://www.youtube.com/watch?v=abcdefghijk", have, 720, "mp4", False, "mp3", "Saved")
    urls = ["https://www.youtube.com/watch?v=jfKfPfyJRdk", "https://vimeo.com/76979871", "https://youtu.be/jfKfPfyJRdk",
            "my notes about the trip", "https://www.youtube.com/playlist?list=PLabc", "https://youtu.be/abcdefghijk",
            "https://www.youtube.com/watch?v=jfKfPfyJRdk&list=PLabc"]
    r = api.intake_check(urls)["rows"]
    check([x["bad"] for x in r] == [False, False, False, True, False, False, False], "lines that aren't links are flagged")
    check(r[2]["dup"] == 1 and r[0]["dup"] == 0 and r[6]["dup"] == 1, "a repeat points at the first one, even through youtu.be and extra parameters")
    check(r[5]["have"] and not r[0]["have"], "a link already in the download folder is flagged")
    check(r[4]["playlist"] and not r[6]["playlist"] and not r[0]["playlist"], "a playlist link is told from a video inside a playlist")
    check(r[0]["host"] == "youtube.com" and r[1]["host"] == "vimeo.com", "the site is named without www")
    big = api.intake_check(["https://a.test/%d" % i for i in range(700)])
    check(len(big["rows"]) == 500 and big["truncated"], "a very long list is cut at 500")
    api._hold_fetch = lambda job: None
    api._session.update({"quality": "Best", "audio_only": False})
    res = api.add_batch(["https://a.test/1", "https://a.test/2", "nope"], {"quality": "720p", "subfolder": "My: batch?", "playlist_urls": ["https://a.test/2"]})
    jobs = sorted(api._jobs.values(), key=lambda j: j.id)
    check(res["added"] == 2 and len(res["errors"]) == 1 and res["errors"][0]["url"] == "nope", "good links are added, a bad one is reported")
    check(all(j.state == "held" for j in jobs) and api._job_queue.qsize() == 0, "by default nothing starts: the links wait in the queue")
    check(all(j.out_dir == os.path.join(api._settings["download_dir"], "My batch") for j in jobs), "one folder: all in the same (safe-named) subfolder")
    check([j.playlist for j in jobs] == [False, True] and all(j.quality == "720p" for j in jobs), "the preset applies to all; only playlist links download whole")
    api._jobs.clear()
    res = api.add_batch(["https://a.test/3"], {"start": True})
    check(res["added"] == 1 and not any(j.state == "held" for j in api._jobs.values()), "start right away: not held, goes straight to the download queue")
    check(list(api._jobs.values())[0].out_dir == api._settings["download_dir"], "no folder ticked: the usual download folder")



def t_library():
    print("21. Library: the saved-files list, row actions and thumbnails")
    import http.server
    tmp = tempfile.mkdtemp(prefix="yk_lib_"); mod = load_engine(tmp); api = mod.Api()
    # YKFILE lines: the thumbnail rides on the end, older lines still parse
    p = mod.os.path.join(tmp, "A [1080p].mp4")
    line = f"YKFILE|{p}|1080|mp4|https://i.ytimg.com/vi/abc/maxresdefault.jpg"
    check(mod._parse_ykfile(line) == (p, 1080, "mp4") and mod._ykfile_thumb(line).endswith("maxresdefault.jpg"), "YKFILE line with a thumbnail: path, height, ext and link")
    check(mod._parse_ykfile(f"YKFILE|{p}|1080|mp4|NA") == (p, 1080, "mp4") and mod._ykfile_thumb(f"YKFILE|{p}|1080|mp4|NA") == "", "thumbnail NA: nothing to fetch")
    check(mod._parse_ykfile(f"YKFILE|{p}|1080|mp4") == (p, 1080, "mp4") and mod._ykfile_thumb(f"YKFILE|{p}|1080|mp4") == "", "older 3-field lines still read")
    job = mod.DownloadJob("https://x/v", "Best", False, tmp)
    mod.OutputParser(job, lambda j, t: None).feed(line)
    check(job._yk_file == p and job._yk_thumb.startswith("https://i.ytimg.com"), "the parser keeps the thumbnail link on the job")
    # a local server stands in for a site's thumbnail
    png = b"\x89PNG\r\n\x1a\n" + b"0" * 300
    class H(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a): pass
        def do_GET(self):
            body = png if self.path == "/ok.png" else b"<html>not an image</html>"
            self.send_response(200); self.end_headers(); self.wfile.write(body)
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H); threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = "http://127.0.0.1:%d" % srv.server_address[1]
    now = int(time.time())
    def save(name, url, height=720, ext="mp4", audio=False, ago=0, size=100):
        f = os.path.join(tmp, name); open(f, "wb").write(b"x" * size)
        api._lib_record(url, f, height, ext, audio, "mp3", name, audio_quality="192")
        api._lib_find(url)["at"] = now - ago
        return f
    save("older.mp4", "https://vimeo.com/111", ago=500)
    save("newer.mp3", "https://www.youtube.com/watch?v=abcdefghijk", 0, "m4a", True, ago=10)
    gone = save("gone.mp4", "https://example.org/clip/9", ago=900)
    os.remove(gone)
    r = api.library_list()
    rows = r["rows"]
    check([x["title"] for x in rows] == ["newer.mp3", "older.mp4", "gone.mp4"], "newest first")
    check(rows[0]["audio"] and rows[0]["fmt"] == "MP3" and rows[0]["q"] == "192k" and rows[0]["site"] == "youtube.com", "audio row: format, bitrate chip, site")
    check(rows[1]["q"] == "720p" and rows[1]["fmt"] == "MP4" and rows[1]["size"] == 100 and rows[1]["site"] == "vimeo.com", "video row: quality, format, size and site")
    check(not rows[2]["here"] and r["missing"] == 1, "a file that went missing is flagged and counted")
    check(rows[0]["url"].endswith("abcdefghijk") and rows[2]["url"].startswith("https://example.org/clip"), "the link is kept (or rebuilt from the key for older rows)")
    # older entries had no stored link: it is rebuilt from the key
    old = api._lib()["yt:abcdefghijk"]; old.pop("url"); old.pop("size")
    check(api.library_list()["rows"][0]["url"] == "https://www.youtube.com/watch?v=abcdefghijk", "older entries get their link back from the YouTube ID")
    # thumbnails
    e = api._lib_find("https://vimeo.com/111")
    check(api._thumb_fetch(e, base + "/ok.png") and e["th"].endswith(".png") and os.path.isfile(os.path.join(api._thumb_dir, e["th"])), "a thumbnail is saved next to the library")
    e2 = api._lib()["u:example.org/clip/9"]
    check(not api._thumb_fetch(e2, base + "/bad") and e2.get("th") in (None, "", "-"), "something that is not an image is not saved")
    check(api._thumb_url_for({"url": "https://youtu.be/abcdefghijk"}, "https://big/maxres.jpg") == "https://i.ytimg.com/vi/abcdefghijk/mqdefault.jpg", "YouTube uses the small 320x180 picture")
    check(api._thumb_url_for({"url": "https://vimeo.com/1"}, "file:///etc/passwd") == "", "only http(s) thumbnail links are fetched")
    t = api.library_thumbs(["u:vimeo.com/111", "nope"])
    check(t["thumbs"].get("u:vimeo.com/111", "").startswith("data:image/png;base64,") and "nope" not in t["thumbs"], "the screen gets small data pictures for the rows it asks about")
    check(api.library_thumb_info()["count"] == 1 and api.library_thumb_info()["bytes"] > 0, "the footer can say how much space thumbnails take")
    # row actions
    check(api.library_open("nope")["ok"] is False and api.library_show("nope")["ok"] is False, "open/show on an unknown row fail politely")
    check(api.library_page("u:example.org/clip/9")["ok"] in (True, False), "page action answers")
    shown = []
    import yk_api_library
    yk_api_library._reveal_path = lambda p: shown.append(p)
    check(api.library_show("u:vimeo.com/111")["ok"] and shown and shown[0].endswith("older.mp4"), "show in folder points Explorer at the file")
    keep = e["path"]
    check(api.library_forget(["u:vimeo.com/111"])["n"] == 1 and os.path.isfile(keep), "remove from list never deletes the file")
    check(api.library_thumb_info()["count"] == 0, "its thumbnail goes with the row")
    c = api.library_clean()
    check(c["n"] == 1 and [x["title"] for x in api.library_list()["rows"]] == ["newer.mp3"], "clean up forgets only the rows whose files are gone")
    for t in [t for t in threading.enumerate() if t.name == "yk-thumb"]: t.join(5)      # a picture still being fetched would land after the clear
    api._lib_find("https://www.youtube.com/watch?v=abcdefghijk")["th"] = "x.png"
    check(api.library_thumb_clear()["ok"] and "th" not in api._lib()["yt:abcdefghijk"], "clearing thumbnails resets the rows so they can be fetched again")
    # persistence and the settings
    api2 = load_engine(tmp).Api()
    check(len(api2.library_list()["rows"]) == 1, "the list survives a restart")
    check(api.set_setting("library_cards", "l")["ok"] and not api.set_setting("library_cards", "xl")["ok"], "library card size: s, m or l")
    check(api.set_setting("library_size", "compact")["ok"] and not api.set_setting("library_size", "comfy")["ok"] and not api.set_setting("library_size", "huge")["ok"], "row size: compact or default")
    # download again: same quality is normally refused as 'already downloaded'; 'again' downloads anyway
    api._session.update({"quality": "Best", "audio_only": True, "playlist": False}); api._check_url = lambda u: ""
    r1 = api.add_url("https://www.youtube.com/watch?v=abcdefghijk", {"audio_only": True, "audio_format": "mp3"})
    check(r1.get("duplicate"), "same options: already downloaded")
    r2 = api.add_url("https://www.youtube.com/watch?v=abcdefghijk", {"audio_only": True, "audio_format": "mp3", "again": True})
    check(not r2.get("duplicate") and not api._jobs[r2["id"]].already_downloaded, "'Download again' downloads it anyway")
    srv.shutdown()


def t_clipwatch():
    print("22. clipboard watcher: links from the clipboard, and which ones yt-dlp knows")
    tmp = tempfile.mkdtemp(prefix="yk_clip_"); mod = load_engine(tmp); api = mod.Api()
    import yk_api_review
    clip = {"t": "Look: https://www.youtube.com/watch?v=abcdefghijk, and (https://example.org/page.html). https://www.youtube.com/watch?v=abcdefghijk"}
    yk_api_review._read_clipboard_text = lambda: clip["t"]
    r = api.clip_links()["links"]
    check([x["url"] for x in r] == ["https://www.youtube.com/watch?v=abcdefghijk", "https://example.org/page.html"], "links are picked out of the text, trailing punctuation dropped, repeats merged")
    check(r[0]["known"] in (True, None), "a YouTube link is a recognised site (or unknown when yt-dlp isn't installed)")
    check(r[1]["known"] in (False, None), "an ordinary web page is flagged as not recognised")
    clip["t"] = "no links here"
    check(api.clip_links()["links"] == [], "text without links gives nothing")
    clip["t"] = "https://a.test/" + "x" * 30000
    check(api.clip_links()["links"] == [], "huge clipboard text is ignored")
    clip["t"] = "\n".join("https://a.test/%d" % i for i in range(80))
    check(len(api.clip_links()["links"]) == 50, "at most 50 links at a time")
    check(api.intake_check(["https://www.youtube.com/watch?v=abcdefghijk"])["rows"][0].get("known") in (True, None) and "known" in api.intake_check(["https://example.org/p"])["rows"][0], "the Add links sheet gets the same flag")
    check(api._settings["clip_watch"] is False and api.set_setting("clip_watch", True)["ok"], "off by default, and can be switched on")


TESTS = (t_review, t_intake, t_library, t_clipwatch, t_onboarding, t_archive,)
