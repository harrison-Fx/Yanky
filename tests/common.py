"""Shared test helpers: load a fresh copy of the engine, a playlist test case, and check()."""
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

