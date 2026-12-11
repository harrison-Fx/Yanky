"""Prepare a release in one go.

    python tools/release.py 1.9.1 "First change" "Second change"

It does, in order: put the version in yanky_web.py, add a release-notes entry (today's date) at the top of
yk_changelog.py, rebuild yanky_ui.html from ui/, rewrite update.json, then run the tests. It stops at the
first problem and never commits or pushes: look at `git diff`, commit, then push.

    python tools/release.py --check      only rebuild + update.json + tests (no version change)
"""
import datetime, json, os, re, subprocess, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PY = sys.executable


def run(*args):
    print("->", " ".join(os.path.basename(a) if os.path.isabs(a) else a for a in args))
    r = subprocess.run([PY, *args], cwd=ROOT)
    if r.returncode:
        sys.exit(f"stopped: {' '.join(args)} failed")


def newest_version() -> str:
    text = open(os.path.join(ROOT, "yk_changelog.py"), encoding="utf-8").read()
    return re.search(r'"version": "([^"]+)"', text).group(1)


def bump(version: str, notes: list) -> None:
    if not re.fullmatch(r"\d+\.\d+\.\d+(\.\d+)?", version):
        sys.exit("version must look like 1.9.1 or 1.9.1.2")
    if not notes:
        sys.exit("give at least one release note (quoted) after the version")
    pad = lambda v: tuple(map(int, v.split("."))) + (0,) * (4 - len(v.split(".")))
    if pad(version) <= pad(newest_version()):
        sys.exit(f"{version} is not newer than {newest_version()}")
    web = os.path.join(ROOT, "yanky_web.py")
    text = open(web, encoding="utf-8").read()
    text, n = re.subn(r'^VERSION = "[^"]+"', f'VERSION = "{version}"', text, count=1, flags=re.M)
    if n != 1:
        sys.exit('could not find the VERSION = "..." line in yanky_web.py')
    open(web, "w", encoding="utf-8", newline="\n").write(text)
    log = os.path.join(ROOT, "yk_changelog.py")
    text = open(log, encoding="utf-8").read()
    entry = ("    {\n"
             f'        "version": "{version}",\n'
             f'        "date": "{datetime.date.today().isoformat()}",\n'
             '        "notes": [\n'
             + "".join(f"            {json.dumps(n, ensure_ascii=False)},\n" for n in notes)
             + "        ],\n    },\n")
    marker = "CHANGELOG: list[dict] = [\n"
    if marker not in text:
        sys.exit("could not find the CHANGELOG list in yk_changelog.py")
    open(log, "w", encoding="utf-8", newline="\n").write(text.replace(marker, marker + entry, 1))


if __name__ == "__main__":
    args = sys.argv[1:]
    if args and args[0] != "--check":
        bump(args[0], args[1:])
    run("tools/build_ui.py")
    run("tools/make_update.py")
    run("tests/test_pool.py")
    print("\nReady. Look at `git diff`, commit, then push.")
