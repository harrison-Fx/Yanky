"""The requirements check: yt-dlp, ffmpeg, Deno, optional packages, and installing them"""

import importlib
import importlib.metadata
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import webbrowser
from typing import Optional
from yk_base import (
    TOOL_REVERIFY_TTL,
    YTDLP_LATEST_TTL,
    YTDLP_RETRY_AFTER,
    _APP_DIR,
    _FROZEN,
    _NO_WINDOW,
    _NotifyState,
    _PIP_ALLOWED,
    _WINGET_ALLOWED,
)
from yk_winutil import (_refresh_path)


class RequirementsMixin:
    """The requirements check: yt-dlp, ffmpeg, Deno, optional packages, and installing them."""

    def check_requirements(self, force: bool = False) -> dict:
        """force=True is the "Check again" button: re-ask PyPI and re-run ffmpeg."""
        return self._compute_requirements(force=force)


    def acknowledge_requirements(self) -> dict:
        """The check was closed. Don't pop it open again for this same set of problems."""
        req = self._req or self._compute_requirements()
        self._cache_update(first_run_done=True, acknowledged_errors=req["error_signature"])
        return {"ok": True}


    def dismiss_requirement(self, item_id: str, dismiss: bool = True) -> dict:
        """Hide a warning until what it says changes (e.g. a newer yt-dlp than the one ignored)."""
        req = self._req or self._compute_requirements()
        item = next((i for i in req["items"] if i["id"] == item_id), None)
        dismissed = dict(self._cache.get("dismissed") or {})
        if dismiss and item and item.get("dismissable"):
            dismissed[item_id] = item["signature"]
        else:
            dismissed.pop(item_id, None)
        self._cache_update(dismissed=dismissed)
        self._compute_requirements()
        return {"ok": True}


    def run_action(self, action_id: str) -> dict:
        """Buttons in the requirements check."""
        if action_id.startswith("install:"):
            return self.install_package(action_id.split(":", 1)[1])
        if action_id.startswith("winget:"):
            return self.install_program(action_id.split(":", 1)[1])
        if action_id == "locate_ffmpeg":
            return self.locate_ffmpeg()
        if action_id == "deno_help":
            webbrowser.open("https://docs.deno.com/runtime/getting_started/installation/")
            return {"ok": True}
        if action_id == "ffmpeg_help":
            webbrowser.open("https://ffmpeg.org/download.html")
            return {"ok": True}
        return {"ok": False, "error": f"Unknown action {action_id}"}


    def install_package(self, key: str) -> dict:
        if key not in _PIP_ALLOWED:
            return {"ok": False, "error": "Not an installable package"}
        if _FROZEN:
            return {"ok": False, "error": "Packages are bundled in the EXE build."}
        return self._start_pip_task(key, ["install", "--upgrade"] + _PIP_ALLOWED[key])


    def install_program(self, key: str) -> dict:
        """ffmpeg / Deno through winget: per-user, no admin prompt, output shown in the check."""
        if key not in _WINGET_ALLOWED:
            return {"ok": False, "error": "Not an installable program"}
        winget = shutil.which("winget") if os.name == "nt" else None
        if not winget:
            return {"ok": False, "error": "winget isn't available on this PC. Use the How to get it link."}
        pkg, label = _WINGET_ALLOWED[key]
        cmd = [winget, "install", "--id", pkg, "--exact", "--source", "winget",
               "--accept-package-agreements", "--accept-source-agreements"]

        def after(task: dict) -> None:
            _refresh_path()
            if key == "ffmpeg":
                found = shutil.which("ffmpeg")
                if found and self._settings.get("ffmpeg_location"):
                    # a working ffmpeg is on PATH now: stop pointing at the old folder
                    self._settings["ffmpeg_location"] = ""
                    self._save_settings()
            else:
                found = shutil.which("deno")
            # winget says "already installed" with a non-zero code; what matters is that it's there now
            task["ok"] = bool(found)
            if not found:
                task["lines"].append(f"{label} still isn't found. Restarting Yanky usually fixes this.")

        return self._start_task(key, cmd, f"Install {label}", after)


    def uninstall_package(self, key: str) -> dict:
        if key != "winotify":
            return {"ok": False, "error": "Only winotify can be removed from here"}
        return self._start_pip_task(key, ["uninstall", "-y", "winotify"])


    def locate_ffmpeg(self) -> dict:
        exe = "ffmpeg.exe" if os.name == "nt" else "ffmpeg"
        path = self._dialog("open", (f"ffmpeg ({exe})", "All files (*.*)"))
        if not path:
            return {"ok": False, "cancelled": True}
        folder = os.path.dirname(path) if os.path.isfile(path) else path
        if not os.path.isfile(os.path.join(folder, exe)):
            return {"ok": False, "error": f"No {exe} in {folder}"}
        self._settings["ffmpeg_location"] = folder
        self._save_settings()
        self._log(f"ffmpeg location set: {folder}")
        self._compute_requirements()
        return {"ok": True}


    def check_ytdlp_update(self) -> dict:
        latest = self._latest_ytdlp(force=True)
        self._compute_requirements()
        installed = self._pkg_version("yt-dlp") or "not installed"
        if not latest:
            return {"ok": False, "installed": installed, "error": "Couldn't reach PyPI"}
        return {"ok": True, "installed": installed, "latest": latest,
                "update_available": self._ytdlp_newer(latest, installed)}


    def _ffmpeg_paths(self) -> tuple[Optional[str], Optional[str]]:
        loc = self._settings.get("ffmpeg_location", "")
        ext = ".exe" if os.name == "nt" else ""
        if loc:
            ff = os.path.join(loc, "ffmpeg" + ext)
            fp = os.path.join(loc, "ffprobe" + ext)
            return (ff if os.path.isfile(ff) else None, fp if os.path.isfile(fp) else None)
        return shutil.which("ffmpeg"), shutil.which("ffprobe")


    @staticmethod
    def _pkg_version(dist: str) -> Optional[str]:
        try:
            return importlib.metadata.version(dist)
        except Exception:
            return None


    @staticmethod
    def _ytdlp_newer(latest: str, installed: str) -> bool:
        """Is `latest` a newer yt-dlp than `installed`? yt-dlp reports 2026.12.06 about itself while PyPI
        lists the same release as 2026.12.6, so the two are compared as numbers, not as text."""
        def nums(v):
            return tuple(int(x) for x in re.findall(r"\d+", str(v or "")))
        a, b = nums(latest), nums(installed)
        return a > b if a and b else str(latest) != str(installed)


    @staticmethod
    def _fetch_latest_ytdlp() -> Optional[str]:
        try:
            with urllib.request.urlopen("https://pypi.org/pypi/yt-dlp/json", timeout=8) as r:
                return json.loads(r.read())["info"]["version"]
        except Exception:
            return None


    def _load_cache(self) -> dict:
        try:
            with open(self._cache_path, encoding="utf-8") as f:
                cache = json.load(f)
            if isinstance(cache, dict) and cache.get("v") == 1:
                return cache
        except Exception:
            pass
        return {"v": 1}


    def _cache_update(self, **changes) -> None:
        with self._cache_lock:
            self._cache.update(changes)
            try:
                tmp = self._cache_path + ".tmp"
                with open(tmp, "w", encoding="utf-8") as f:
                    json.dump(self._cache, f, indent=2)
                os.replace(tmp, self._cache_path)
            except Exception:
                pass


    def _ytdlp_latest_due(self) -> bool:
        entry = self._cache.get("ytdlp_latest") or {}
        now = time.time()
        return (now - entry.get("checked_at", 0) >= YTDLP_LATEST_TTL
                and now - entry.get("failed_at", 0) >= YTDLP_RETRY_AFTER)


    def _latest_ytdlp(self, force: bool = False, allow_network: bool = True) -> Optional[str]:
        """Newest yt-dlp version, from the saved answer unless it's due (or forced)."""
        entry = self._cache.get("ytdlp_latest") or {}
        if allow_network and (force or self._ytdlp_latest_due()):
            latest = self._fetch_latest_ytdlp()
            now = time.time()
            entry = {"value": latest, "checked_at": now} if latest else dict(entry, failed_at=now)
            self._cache_update(ytdlp_latest=entry)
        return entry.get("value")


    def _tool_status(self, name: str, path: Optional[str], force: bool = False,
                     version_flag: str = "-version") -> dict:
        """Run `<tool> -version` once and remember the answer until the exe changes."""
        if not path:
            return {"ok": False, "path": None, "version": "", "error": "not found"}
        try:
            st = os.stat(path)
            sig = [os.path.abspath(path), int(st.st_mtime), st.st_size]
        except OSError as e:
            return {"ok": False, "path": path, "version": "", "error": str(e)}
        tools = self._cache.get("tools") or {}
        saved = tools.get(name)
        if (not force and saved and saved.get("sig") == sig
                and time.time() - saved.get("checked_at", 0) < TOOL_REVERIFY_TTL):
            return saved
        try:
            out = subprocess.run([path, version_flag], capture_output=True, text=True,
                                 timeout=10, creationflags=_NO_WINDOW)
            first = (out.stdout or "").strip().splitlines()[:1]
            m = (re.search(r"version\s+(\S+)", first[0]) or re.search(r"v?(\d+(?:\.\d+)+)", first[0])) if first else None
            ok = out.returncode == 0
            res = {"ok": ok, "path": path, "version": m.group(1) if m else "",
                   "error": "" if ok else ((out.stderr or out.stdout or "").strip()[:200] or
                                           f"exit code {out.returncode}")}
        except Exception as e:
            res = {"ok": False, "path": path, "version": "", "error": str(e)[:200]}
        res.update(sig=sig, checked_at=time.time())
        tools = dict(tools)
        tools[name] = res
        self._cache_update(tools=tools)
        return res


    def _js_runtime(self, force: bool = False) -> dict:
        """The JavaScript runtime yt-dlp should use for YouTube's challenges.

        Deno is yt-dlp's default (no flag needed). Node 22+ works if it's switched on
        with --js-runtimes node, which Yanky adds by itself."""
        def ver(v):
            return tuple(int(x) for x in re.findall(r"\d+", v or "")[:3]) or (0,)
        deno_path, node_path = shutil.which("deno"), shutil.which("node")
        if deno_path:
            st = self._tool_status("deno", deno_path, force, "--version")
            if st["ok"] and ver(st["version"]) >= (2, 3):
                return {"ok": True, "name": "Deno", "version": st["version"], "args": [], "detail": ""}
        if node_path:
            st = self._tool_status("node", node_path, force, "--version")
            if st["ok"] and ver(st["version"]) >= (22,):
                return {"ok": True, "name": "Node", "version": st["version"],
                        "args": ["--js-runtimes", "node"], "detail": ""}
            if st["ok"]:
                return {"ok": False, "name": "Node", "version": st["version"], "args": [],
                        "detail": f"Node {st['version']} is too old (yt-dlp needs 22+). Install Deno instead."}
        return {"ok": False, "name": "", "version": "", "args": [],
                "detail": "No JavaScript runtime found. Install Deno (recommended)."}


    def _compute_requirements(self, force: bool = False) -> dict:
        with self._req_lock:
            if force:
                self._checking = True
            try:
                req = self._build_requirements(force)
            finally:
                if force:
                    self._checking = False
            self._req = req
            self._req_rev += 1
            return req


    def _build_requirements(self, force: bool) -> dict:
        if force:
            _refresh_path()
        latest = self._latest_ytdlp(force=force, allow_network=force)
        has_winget = os.name == "nt" and bool(shutil.which("winget"))
        items: list[dict] = []
        can_pip = not _FROZEN

        def add(group, key, name, level, detail, actions=None, dismissable=False, signature=None):
            items.append({"group": group, "id": key, "name": name, "level": level,
                          "detail": detail, "actions": actions or [],
                          "dismissable": dismissable and level == "warn",
                          "signature": signature if signature is not None else detail})

        # --- Required ---
        pv = sys.version_info
        add("required", "python", "Python",
            "ok" if pv >= (3, 9) else "error",
            f"{pv.major}.{pv.minor}.{pv.micro}" + ("" if pv >= (3, 9) else " · Yanky needs 3.9 or newer"))

        ytv = self._pkg_version("yt-dlp")
        if not ytv:
            add("required", "yt-dlp", "yt-dlp", "error", "Not installed · nothing can download without it",
                [{"id": "install:yt-dlp", "label": "Install", "primary": True}] if can_pip else [])
        elif latest and self._ytdlp_newer(latest, ytv):
            add("required", "yt-dlp", "yt-dlp", "warn", f"{ytv} · {latest} is available",
                [{"id": "install:yt-dlp", "label": "Update"}] if can_pip else [],
                dismissable=True, signature=f"{ytv}->{latest}")
        else:
            add("required", "yt-dlp", "yt-dlp", "ok", ytv + (" · up to date" if latest else ""))

        ejs = self._pkg_version("yt-dlp-ejs")
        rt = self._js_runtime(force)
        deno_help = ([{"id": "winget:deno", "label": "Install Deno", "primary": True},
                      {"id": "deno_help", "label": "More info"}] if has_winget
                     else [{"id": "deno_help", "label": "How to get Deno", "primary": True}])
        if ytv and not ejs:
            add("required", "ejs", "YouTube challenge solver", "error",
                "yt-dlp is installed without its YouTube solver (yt-dlp-ejs), so YouTube only offers images.",
                [{"id": "install:yt-dlp", "label": "Install solver", "primary": True}] if can_pip else [])
        elif ytv and not rt["ok"]:
            add("required", "ejs", "YouTube challenge solver", "error",
                rt["detail"] + " YouTube downloads fail without one.", deno_help)
        elif ytv:
            add("required", "ejs", "YouTube challenge solver", "ok",
                f"yt-dlp-ejs {ejs} · {rt['name']} {rt['version']}")

        add("required", "pywebview", "pywebview", "ok",
            f"{self._pkg_version('pywebview') or 'bundled'} · draws this window")

        ff_path, fp_path = self._ffmpeg_paths()
        ff = self._tool_status("ffmpeg", ff_path, force)
        fp = self._tool_status("ffprobe", fp_path, force)
        fix = ([{"id": "locate_ffmpeg", "label": "Locate…"},
                {"id": "winget:ffmpeg", "label": "Install", "primary": True}] if has_winget
               else [{"id": "locate_ffmpeg", "label": "Locate…"},
                     {"id": "ffmpeg_help", "label": "How to get it", "primary": True}])
        if ff["ok"] and fp["ok"]:
            add("required", "ffmpeg", "ffmpeg + ffprobe", "ok",
                f"{ff['version'] or 'found'} · {ff['path']}")
        elif ff["ok"]:
            add("required", "ffmpeg", "ffmpeg + ffprobe", "warn",
                "ffmpeg works but ffprobe " + ("is missing" if not fp_path else "won't run") +
                " · thumbnails and some audio jobs may fail", fix[:1] + [dict(fix[1], primary=False)],
                dismissable=True, signature=f"ffprobe:{fp_path}")
        elif ff_path:
            add("required", "ffmpeg", "ffmpeg + ffprobe", "error",
                f"Found at {ff_path} but it won't run ({ff['error']}).", fix)
        else:
            add("required", "ffmpeg", "ffmpeg + ffprobe", "error",
                "Not found. Needed for 1080p+ merging and MP3.", fix)

        # --- Optional ---
        has_tray = bool(importlib.util.find_spec("pystray") and importlib.util.find_spec("PIL"))
        if has_tray:
            add("optional", "tray", "pystray + Pillow", "ok",
                "Tray icon and close-to-tray" + ("" if self._tray else " · restart Yanky to turn it on"))
        else:
            add("optional", "tray", "pystray + Pillow", "off", "Not installed · tray icon and close-to-tray",
                [{"id": "install:tray", "label": "Install"}] if can_pip else [])

        if os.name == "nt":
            if _NotifyState.ok:
                add("optional", "winotify", "winotify", "ok", "Toast when a download finishes")
            else:
                add("optional", "winotify", "winotify", "off",
                    "Not installed · toast when a download finishes",
                    [{"id": "install:winotify", "label": "Install"}] if can_pip else [])

        # --- Yanky's own files ---
        try:
            probe = os.path.join(_APP_DIR, ".yanky_write_test")
            with open(probe, "w") as fh:
                fh.write("x")
            os.remove(probe)
            writable = True
        except Exception:
            writable = False
        names = ["yanky_settings.json", "yanky_queue.json", "yanky.log"]
        present = [n for n in names if os.path.isfile(os.path.join(_APP_DIR, n))]
        profiles = self._settings["cookie_profiles"]
        missing_profiles = [p.get("name", "?") for p in profiles if not os.path.isfile(p.get("path", ""))]
        detail = " · ".join(present) if present else "None yet: they'll be created as you use Yanky"
        if profiles:
            detail += f" · cookies\\ ({len(profiles)} encrypted profile{'s' if len(profiles) != 1 else ''})"
        if not writable:
            add("files", "files", "App folder", "error",
                f"Can't write to {_APP_DIR}: settings, queue and log won't be saved.")
        elif missing_profiles:
            add("files", "files", "Data files", "warn",
                detail + f" · missing file for: {', '.join(missing_profiles)}",
                [{"id": "open_cookies", "label": "Fix in Cookies"}],
                dismissable=True, signature="missing:" + ",".join(missing_profiles))
        else:
            add("files", "files", "Data files", "ok", detail)

        plain = self._find_plaintext_cookie_files()
        if plain:
            add("files", "plaintext", "Plaintext cookies", "warn",
                f"{len(plain)} unencrypted cookie .txt file{'s' if len(plain) != 1 else ''} next to Yanky. "
                + ("Encrypt them into profiles, then delete the .txt files." if len(plain) != 1
                   else "Encrypt it into a profile, then delete the .txt file."),
                [{"id": "open_cookies", "label": "Review"}],
                dismissable=True, signature="plain:" + ",".join(os.path.basename(p) for p in plain))

        # Warnings the user chose to hide stay hidden until what they say changes
        dismissed = self._cache.get("dismissed") or {}
        for it in items:
            it["dismissed"] = bool(it["dismissable"] and dismissed.get(it["id"]) == it["signature"])

        counted = [i for i in items if i["group"] in ("required", "files") and not i["dismissed"]]
        levels = [i["level"] for i in counted]
        overall = "error" if "error" in levels else "warn" if "warn" in levels else "ok"
        problems = [i for i in counted if i["level"] in ("error", "warn")]
        if not problems:
            summary = "All set"
        elif len(problems) == 1:
            summary = f"{problems[0]['name']} " + ("missing" if problems[0]["level"] == "error" else "needs attention")
        else:
            summary = f"{len(problems)} things need attention"

        tools = self._cache.get("tools") or {}
        return {
            "items": items, "overall": overall, "summary": summary, "can_pip": can_pip,
            "winget": has_winget,
            "error_signature": "|".join(sorted(f"{i['id']}:{i['detail']}" for i in problems
                                               if i["level"] == "error")),
            "checked_at": time.time(),
            "ffmpeg_verified_at": (tools.get("ffmpeg") or {}).get("checked_at"),
            "latest_checked_at": (self._cache.get("ytdlp_latest") or {}).get("checked_at"),
            "hidden": sum(1 for i in items if i["dismissed"]),
        }


    def _start_pip_task(self, key: str, args: list[str]) -> dict:
        label = " ".join(args[:1] + _PIP_ALLOWED.get(key, [key]))

        def after(task: dict) -> None:
            importlib.invalidate_caches()
            if key == "winotify":
                self._refresh_winotify()

        return self._start_task(key, [sys.executable, "-m", "pip"] + args, label, after)


    def _start_task(self, key: str, cmd: list[str], label: str, after=None) -> dict:
        """Run an installer in the background; the page shows its output in the check."""
        existing = self._tasks.get(key)
        if existing and existing["running"]:
            return {"ok": True, "task": key}
        task = {"key": key, "running": True, "ok": None, "lines": [], "label": label}
        self._tasks[key] = task
        self._log(f"{label}: {' '.join(os.path.basename(c) if i == 0 else c for i, c in enumerate(cmd))}")

        def run() -> None:
            try:
                proc = subprocess.Popen(
                    cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                    creationflags=_NO_WINDOW,
                )
                buf = b""
                while True:
                    chunk = proc.stdout.read(256)
                    if not chunk:
                        break
                    buf += chunk
                    # installers redraw progress bars with \r: keep only finished, readable lines
                    *done, buf = re.split(rb"[\r\n]+", buf)
                    for raw in done:
                        line = raw.decode("utf-8", errors="replace").strip()
                        if not line or re.fullmatch(r"[\s\-\\|/█▒░]+", line):
                            continue
                        progress = re.compile(r"\d[\d.]*\s*[KMG]i?B\s*/\s*\d")
                        if progress.search(line) and task["lines"] and progress.search(task["lines"][-1]):
                            task["lines"][-1] = line  # one updating progress line, not dozens
                        else:
                            task["lines"].append(line)
                if buf.strip():
                    task["lines"].append(buf.decode("utf-8", errors="replace").strip())
                proc.wait()
                task["ok"] = proc.returncode == 0
            except Exception as e:
                task["lines"].append(f"Error: {e}")
                task["ok"] = False
            if after:
                try:
                    after(task)
                except Exception as e:
                    task["lines"].append(f"Error: {e}")
            task["running"] = False
            self._log(f"{label}: {'done' if task['ok'] else 'failed'}")
            self._compute_requirements()

        threading.Thread(target=run, daemon=True).start()
        return {"ok": True, "task": key}


    def _refresh_winotify(self) -> None:
        if importlib.util.find_spec("winotify"):
            try:
                _NotifyState.cls = importlib.import_module("winotify").Notification
                _NotifyState.ok = True
                return
            except Exception:
                pass
        _NotifyState.cls, _NotifyState.ok = None, False
