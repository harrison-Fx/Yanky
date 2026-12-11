"""Saved state: log, damaged files, restart."""
import importlib.util, types, json, os, shutil, sys, tempfile, threading, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *  # noqa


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


def t_network():
    print("23. speed limit, proxy and file names")
    tmp = tempfile.mkdtemp(prefix="yk_net_"); mod = load_engine(tmp); api = mod.Api()
    check(api._net_args() == [], "defaults: no limit, system proxy, nothing added to the command")
    api.set_setting("speed_limit_kbps", 1024)
    check(api._net_args() == ["--limit-rate", "1024K"], "1 MB/s becomes --limit-rate 1024K")
    check(api._net_args(share=4) == ["--limit-rate", "256K"], "a playlist's workers share the limit")
    check(api._net_args(share=5000) == ["--limit-rate", "1K"], "never below 1K")
    check(not api.set_setting("speed_limit_kbps", "fast")["ok"] and not api.set_setting("speed_limit_kbps", -5)["ok"], "bad speeds are refused")
    api.set_setting("speed_limit_kbps", 0)
    check(api._net_args() == [], "0 means no limit")
    api.set_setting("proxy_mode", "none")
    check(api._net_args() == ["--proxy", ""] and api._proxy_opts() == {"proxy": ""}, "None: explicitly no proxy")
    api.set_setting("proxy_mode", "custom")
    check(api._net_args() == [] , "custom without an address adds nothing")
    check(api.set_setting("proxy_url", "http://user:pw@10.0.0.2:8080")["ok"] and api._net_args() == ["--proxy", "http://user:pw@10.0.0.2:8080"], "custom address is passed to yt-dlp")
    check(api._proxy_opts() == {"proxy": "http://user:pw@10.0.0.2:8080"}, "and to link lookups")
    check(api.set_setting("proxy_url", "socks5://localhost:1080")["ok"], "socks5 is accepted")
    for bad in ("localhost:8080", "ftp://x:1", "http://a b", "javascript:alert(1)"):
        check(not api.set_setting("proxy_url", bad)["ok"], f"refused proxy address {bad!r}")
    check(not api.set_setting("proxy_mode", "x")["ok"], "unknown proxy mode refused")
    check(api.proxy_test("custom", "nonsense")["ok"] is False, "testing a nonsense address says so")
    c = mod.check_name_template
    check(c("") == (mod.DEFAULT_NAME_TEMPLATE, ""), "empty means the default")
    check(c("%(uploader)s - %(title)s (%(upload_date)s)") == ("%(uploader)s - %(title)s (%(upload_date)s)", ""), "fields are kept")
    check(c('%(title)s: "best"?')[0] == '%(title)s best', "characters Windows refuses are removed")
    for bad, why in (("%(title)s/%(id)s", "folders"), ("%(title)s\\x", "folders"), ("%(foo)s %(title)s", "unknown field"), ("100% %(title)s", "lone %"), ("[%(quality)s]", "no title or id"), ("x" * 200, "too long")):
        check(c(bad)[1] != "", f"refused: {why}")
    api.set_setting("name_template", "%(title)s - %(id)s")
    job = mod.DownloadJob("https://x/v", "720p", False, "/o")
    cmd = mod.build_command(job, name_template=api._settings["name_template"])
    o = cmd[cmd.index("-o") + 1]
    check(o.replace("\\", "/").endswith("/o/%(title)s - %(id)s.%(ext)s") or o.endswith("%(title)s - %(id)s.%(ext)s"), f"single video uses the pattern ({o})")
    job2 = mod.DownloadJob("https://x/v", "720p", False, "/o")
    o = mod.build_command(job2, name_template="%(title)s [%(quality)s]")
    o = o[o.index("-o") + 1]
    check("[720p]" in o, "the quality part becomes the chosen quality")
    o = mod.build_command(job2, item=(3, 2), name_template="%(id)s")
    o = o[o.index("-o") + 1]
    check(os.path.basename(o).startswith("03 - %(title)s"), "playlist items keep their number and naming")
    check(not api.set_setting("name_template", "100%")["ok"] and api._settings["name_template"] == "%(title)s - %(id)s", "a bad pattern leaves the old one in place")


def t_settings_page():
    print("24. settings page: per-setting pins, reset, one registry")
    import re
    tmp = tempfile.mkdtemp(prefix="yk_setp_"); mod = load_engine(tmp); api = mod.Api()
    reg = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "ui", "js", "58_registry.js"), encoding="utf-8").read()
    ids = re.findall(r'\{id: "(\w+)", sec: "(\w+)"', reg)
    secs = set(re.findall(r'\{key: "(\w+)", label', reg))
    pinnable = [i for i, _ in ids if f'{{id: "{i}", sec' in reg and not re.search(r'id: "%s"[^\n]*pin: false' % i, reg)]
    check(all(sec in secs for _, sec in ids), "every item belongs to a listed section")
    check(sorted(pinnable) == sorted(mod.CATEGORY_KEYS), f"the pinnable ids match the engine's list ({sorted(set(pinnable) ^ set(mod.CATEGORY_KEYS))})")
    s0 = api._public_settings()
    check(s0["defaults"]["speed_limit_kbps"] == 0 and "download_dir" not in s0["defaults"] and "cookie_profiles" not in s0["defaults"], "defaults are sent for the resettable settings only")
    for key in re.findall(r'keys: \[([^\]]*)\]', reg):
        for k in re.findall(r'"(\w+)"', key):
            check(k in s0["defaults"], f"{k} can be reset") if k not in s0["defaults"] else None
    check(api.toggle_pin("speed_limit")["ok"] and "speed_limit" in api._settings["pinned_categories"], "a single setting can be pinned")
    check(api._settings["pinned_categories"][0] == "download", "the Download block stays first")
    check(api.toggle_pin("proxy")["ok"] and api._settings["pinned_categories"].index("speed_limit") < api._settings["pinned_categories"].index("proxy"), "pins keep a steady order")
    check(not api.toggle_pin("nope")["ok"], "an unknown pin is refused")
    api.toggle_pin("speed_limit")
    check("speed_limit" not in api._settings["pinned_categories"], "and unpinned again")
    api.set_setting("speed_limit_kbps", 2048); api.set_setting("proxy_mode", "none"); api.set_setting("name_template", "%(id)s")
    r = api.reset_settings(["speed_limit_kbps", "proxy_mode", "proxy_url"])
    check(r["ok"] and r["count"] == 3 and api._settings["speed_limit_kbps"] == 0 and api._settings["proxy_mode"] == "system", "Reset puts the listed settings back")
    check(api._settings["name_template"] == "%(id)s", "settings outside the list are left alone")
    api._settings["download_dir"] = "/keep"
    api.reset_settings(["download_dir", "cookie_profiles", "pinned_categories", "nonsense"])
    check(api._settings["download_dir"] == "/keep" and "proxy" in api._settings["pinned_categories"], "folders, sign-ins and pins can't be reset this way")
    check(not api.reset_settings("all")["ok"], "a bad request is refused")


def t_log_panel():
    print("25. log panel: line kinds, item numbers, copy and save")
    tmp = tempfile.mkdtemp(prefix="yk_logp_"); mod = load_engine(tmp); api = mod.Api()
    def kind_of(msg):
        api._log(msg); return api._log_entries[-1]
    check(kind_of("#3 Done: Some video")["kind"] == "done" and kind_of("#3 Done: Some video")["job"] == 3, "done lines are marked, with their item number")
    check(kind_of("#2 Failed: Login required")["kind"] == "error", "failures are errors")
    check(kind_of("#2 \u26a0 720p isn't available: using 480p")["kind"] == "warn", "a warning is no longer called an error")
    check(kind_of("yt-dlp is out of date")["kind"] == "info" and kind_of("yt-dlp is out of date")["job"] == 0, "plain lines have no item")
    check(kind_of("#4 [download]  41.2% of 10.00MiB at 2.1MiB/s")["kind"] == "progress", "progress lines stay progress")
    txt = api._log_export_text(["12:00:00 #1 Command: yt-dlp --proxy http://me:secret@10.0.0.1:8080 x", 5, "ok"])
    check("secret" not in txt and "me:" not in txt and "***:***@10.0.0.1" in txt, "a proxy login is masked in what leaves the log")
    check(api._log_export_text("nope") == "" and len(api._log_export_text(["x" * 5000])) == 2000, "only a list of lines is exported, each capped")
    saved = {}
    api._dialog = lambda kind, file_types=(), directory="", filename="": saved.setdefault("p", os.path.join(tmp, filename)) if kind == "save" else None
    r = api.log_save(["14:00:00 Done: a", "14:00:01 Failed: b"])
    check(r["ok"] and open(r["path"], encoding="utf-8").read() == "14:00:00 Done: a\n14:00:01 Failed: b\n" and r["path"].endswith(".txt"), "Save log writes a plain text file")
    api._dialog = lambda *a, **k: None
    check(api.log_save(["x"]) == {"ok": False, "cancelled": True}, "cancelling the dialog saves nothing")


def t_ytdlp_version():
    print("26. yt-dlp version check: the same release written two ways is not an update")
    tmp = tempfile.mkdtemp(prefix="yk_ytv_"); mod = load_engine(tmp); api = mod.Api()
    newer = api._ytdlp_newer
    check(not newer("2026.12.6", "2026.12.06"), "2026.12.06 and 2026.12.6 are the same release")
    check(newer("2026.12.7", "2026.12.06") and newer("2027.1.2", "2026.12.31") and newer("2026.12.6.1", "2026.12.6"), "a later release is an update")
    check(not newer("2026.12.5", "2026.12.06"), "an older one on the server is not an update")
    check(newer("2026.12.6", "not installed") is True or newer("2026.12.6", "not installed") is False, "text that isn't a version doesn't crash")
    api._latest_ytdlp = lambda force=False, allow_network=True: "2026.12.6"
    api._pkg_version = lambda d: "2026.12.06"
    check(api.check_ytdlp_update()["update_available"] is False, "the manual check says up to date")


def t_page_cache():
    print("19. a changed page file clears the browser's page cache (and only that)")
    import tempfile
    tmp = tempfile.mkdtemp(prefix="yk_pc_")
    mod = load_engine(tmp)
    store = os.path.join(tmp, "webdata"); ui = os.path.join(tmp, "yanky_ui.html")
    open(ui, "w").write("v1")
    prof = os.path.join(store, "EBWebView", "Default")
    os.makedirs(os.path.join(prof, "Cache", "Cache_Data")); os.makedirs(os.path.join(prof, "Network"))
    open(os.path.join(prof, "Cache", "Cache_Data", "f_1"), "w").write("old page")
    open(os.path.join(prof, "Network", "Cookies"), "w").write("keep")
    check(mod._drop_stale_page_cache(store, ui) is True and not os.path.exists(os.path.join(prof, "Cache")), "first run clears the page cache")
    check(os.path.exists(os.path.join(prof, "Network", "Cookies")), "sign-in cookies are kept")
    os.makedirs(os.path.join(prof, "Cache")); open(os.path.join(prof, "Cache", "x"), "w").write("y")
    check(mod._drop_stale_page_cache(store, ui) is False and os.path.exists(os.path.join(prof, "Cache", "x")), "same page: cache left alone")
    open(ui, "w").write("v2 is longer")
    check(mod._drop_stale_page_cache(store, ui) is True and not os.path.exists(os.path.join(prof, "Cache")), "a changed page clears it again")


TESTS = (t_page_cache, t_ytdlp_version, t_network, t_settings_page, t_log_panel, t_log, t_corrupt, t_persist,)
