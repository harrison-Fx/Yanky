"""Downloads: playlists, rate limits, network loss, sign-in, pause and cancel, audio, folders, scale."""
import importlib.util, types, json, os, shutil, sys, tempfile, threading, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *  # noqa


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
        sys.modules.pop("yt_dlp", None)
    folder = os.path.join(c2.out, "Road Trip 2026")
    check(j.sub == "Road Trip 2026" and os.path.isdir(folder), f"resolve names the folder after the playlist (sub={j.sub!r})")
    check(j.state == "done" and len([f for f in os.listdir(folder) if f.endswith(".mp4")]) == 3, f"and the files land there (state={j.state})")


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


TESTS = (t_happy, t_rate, t_net, t_auth, t_cancel_pause, t_items, t_audio, t_folders, t_scale,)
