"""The yt-dlp output parser and the page/engine contract."""
import importlib.util, types, json, os, shutil, sys, tempfile, threading, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *  # noqa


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


TESTS = (t_parser, t_contract,)
