"""Check that what GitHub serves for a commit matches update.json, the way an installed Yanky and the installer build see it.

Downloads every file in update.json's "bundle" at the given commit and compares its SHA-256 (text files with LF endings,
as the updater does). Exit code 0 = the feed is good, 1 = something doesn't match. Standard library only.

Usage: python tools/check_feed.py owner/repo commit-sha      (set GITHUB_TOKEN to avoid the anonymous rate limit)
"""
import hashlib, json, os, sys, urllib.parse, urllib.request

TEXT = (".bat", ".md", ".txt", ".py", ".html")


def get(repo: str, name: str, ref: str) -> bytes:
    url = f"https://api.github.com/repos/{repo}/contents/{urllib.parse.quote(name)}?ref={ref}"
    headers = {"User-Agent": "Yanky-feed-check", "Accept": "application/vnd.github.raw"}
    if os.environ.get("GITHUB_TOKEN"):
        headers["Authorization"] = "Bearer " + os.environ["GITHUB_TOKEN"]
    with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=30) as r:
        return r.read(16 * 1024 * 1024)


def main() -> int:
    if len(sys.argv) < 3:
        print(__doc__)
        return 1
    repo, ref = sys.argv[1], sys.argv[2]
    feed = json.loads(get(repo, "update.json", ref).decode("utf-8"))
    bad = []
    for name, want in feed["bundle"].items():
        blob = get(repo, name, ref)
        if name.endswith(TEXT):
            blob = blob.replace(b"\r\n", b"\n")
        if hashlib.sha256(blob).hexdigest() != want:
            bad.append(name)
    if bad:
        print(f"update.json ({feed['version']}) does not match what GitHub serves for: {', '.join(bad)}")
        return 1
    print(f"update.json ({feed['version']}): all {len(feed['bundle'])} files match what GitHub serves")
    return 0


if __name__ == "__main__":
    sys.exit(main())
