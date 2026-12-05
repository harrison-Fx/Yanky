"""Stand-in for `python -m yt_dlp`, used only by tests/test_pool.py.

Behaviour per link comes from $YK_FAKE_DIR/plan.json: {url: [step, step, ...]} where the n-th run
of that link uses the n-th step (the last step repeats). Steps:
  ok / ok@480      writes the output file (optionally pretending the video was 480p)
  temp             HTTP 503 (retryable)          perm   Video unavailable (not retryable)
  429              rate limit                    auth   sign-in / bot check
  hang             prints slow progress for a long time (to test pause / cancel)
"""
import hashlib, json, os, sys, time

args = sys.argv[1:]
url = args[-1]
fake = os.environ["YK_FAKE_DIR"]
with open(os.path.join(fake, "plan.json"), encoding="utf-8") as f:
    plan = json.load(f)
key = hashlib.sha1(url.encode()).hexdigest()[:12]
cnt_path = os.path.join(fake, "count_" + key)
n = int(open(cnt_path).read()) if os.path.exists(cnt_path) else 0
open(cnt_path, "w").write(str(n + 1))
with open(os.path.join(fake, "calls.log"), "a", encoding="utf-8") as f:
    f.write(url + "\n")
steps = plan.get(url, ["ok"])
step = steps[min(n, len(steps) - 1)]
kind, _, extra = step.partition("@")
outtmpl = args[args.index("-o") + 1]
name = url.rstrip("/").split("/")[-1]
height = extra or "1080"
print(f"[generic] Extracting URL: {url}", flush=True)
if kind == "ok":
    path = outtmpl.replace("%(title)s", "Title " + name).replace("%(height)s", height).replace("%(ext)s", "mp4")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    print(f"YKFMT|{int(height) * 16 // 9}|{height}|mp4a.40.2|128", flush=True)
    part = path + ".part"
    print(f"[download] Destination: {path}", flush=True)
    for pct in (5, 40, 80, 100):
        print(f"[download]  {pct}.0% of   10.00MiB at    4.00MiB/s ETA 00:01", flush=True)
        time.sleep(0.05)
    with open(path, "wb") as f:
        f.write(b"x" * 1000)
    print(f'[Merger] Merging formats into "{path}"', flush=True)
    print(f"YKFILE|{path}|{height}|mp4", flush=True)
    sys.exit(0)
if kind == "hang":
    path = outtmpl.replace("%(title)s", "Title " + name).replace("%(height)s", height).replace("%(ext)s", "mp4")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    print(f"[download] Destination: {path}", flush=True)
    open(path + ".part", "wb").write(b"p" * 10)
    for pct in range(1, 100):
        print(f"[download]  {pct}.0% of   10.00MiB at    1.00MiB/s ETA 00:10", flush=True)
        time.sleep(0.2)
    sys.exit(0)
msg = {"temp": "unable to download video data: HTTP Error 503: Service Unavailable",
       "perm": "[youtube] x: Video unavailable. This video has been removed",
       "429": "unable to download webpage: HTTP Error 429: Too Many Requests",
       "auth": "[youtube] x: Sign in to confirm you're not a bot"}[kind]
print("ERROR: " + msg, flush=True)
sys.exit(1)
