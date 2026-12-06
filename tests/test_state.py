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


TESTS = (t_log, t_corrupt, t_persist,)
