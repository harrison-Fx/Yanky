"""Write update.json for the self-updater: version, release notes and a SHA-256 for each file.
Run it after the last edit and before committing a release:  python tools/make_update.py
(tests/test_pool.py fails if update.json is out of date, so a stale feed can't be pushed by accident.)"""
import hashlib, importlib.util, json, os, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FILES = ("yanky_web.py", "yanky_ui.html")


def build() -> dict:
    spec = importlib.util.spec_from_file_location("yw", os.path.join(ROOT, "yanky_web.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    notes = mod.CHANGELOG[0]
    assert notes["version"] == mod.VERSION, "newest CHANGELOG entry must match VERSION"
    sums = {f: hashlib.sha256(open(os.path.join(ROOT, f), "rb").read()).hexdigest() for f in FILES}
    return {"version": mod.VERSION, "date": notes["date"], "notes": notes["notes"], "files": sums}


if __name__ == "__main__":
    data = build()
    with open(os.path.join(ROOT, "update.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
        f.write("\n")
    print("update.json written for", data["version"])
