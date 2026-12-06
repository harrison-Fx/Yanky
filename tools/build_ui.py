"""Build yanky_ui.html from the files in ui/ (the order is in ui/parts.txt).
    python tools/build_ui.py            write yanky_ui.html
    python tools/build_ui.py --check    exit 1 if yanky_ui.html isn't what the parts build (tests use this)
The app still loads one self-contained yanky_ui.html, so updates and installs are unchanged."""
import os, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
UI = os.path.join(ROOT, "ui")
OUT = os.path.join(ROOT, "yanky_ui.html")


def parts() -> list:
    names = []
    for line in open(os.path.join(UI, "parts.txt"), encoding="utf-8"):
        line = line.strip()
        if line and not line.startswith("#"):
            names.append(line)
    return names


def build() -> bytes:
    return b"".join(open(os.path.join(UI, n), "rb").read() for n in parts())


if __name__ == "__main__":
    data = build()
    if "--check" in sys.argv:
        same = os.path.isfile(OUT) and open(OUT, "rb").read() == data
        print("yanky_ui.html is up to date" if same else "yanky_ui.html is out of date: run python tools/build_ui.py")
        sys.exit(0 if same else 1)
    with open(OUT, "wb") as f:
        f.write(data)
    print(f"yanky_ui.html built from {len(parts())} parts ({len(data):,} bytes)")
