"""Checking for and installing updates, and rolling back"""

import glob
import hashlib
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
from typing import Optional
from yk_base import (
    UPDATE_BASE,
    UPDATE_EVERY,
    UPDATE_FILES,
    VERSION,
    _APP_DIR,
    _CODE_DIR,
    _FROZEN,
    _NO_WINDOW,
)
from yk_winutil import (ICON_ICO, _desktop_dir)


class UpdaterMixin:
    """Checking for and installing updates, and rolling back."""

    # ---- self-update -------------------------------------------------------------
    @staticmethod
    def _vtuple(v: str) -> tuple:
        return tuple(int(x) for x in re.findall(r"\d+", str(v))[:4]) or (0,)


    def _http_get(self, url: str, timeout: float = 15) -> bytes:
        req = urllib.request.Request(url, headers={"User-Agent": f"Yanky/{VERSION}", "Cache-Control": "no-cache"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.read(8 * 1024 * 1024)


    def _backup_dir(self) -> str:
        return os.path.join(_APP_DIR, "update_backup")


    def _backup_version(self) -> str:
        try:
            return open(os.path.join(self._backup_dir(), "version.txt"), encoding="utf-8").read().strip()
        except OSError:
            return ""


    def _update_summary(self) -> dict:
        info = self._cache.get("update_info") or {}
        latest = info.get("version", "")
        return {
            "available": bool(latest) and self._vtuple(latest) > self._vtuple(VERSION),
            "popup": bool(latest) and self._vtuple(latest) > self._vtuple(VERSION)
                     and self._cache.get("update_popup_seen") != latest,
            "latest": latest, "notes": info.get("notes", []),
            "checked_at": self._cache.get("update_checked_at"),
            "can_self_update": not _FROZEN,
            "backup": self._backup_version(),
            "busy": self._update_busy,
        }


    def check_update(self, manual: bool = True) -> dict:
        """Look at update.json in the repo. A look only: nothing is downloaded or changed."""
        try:
            data = json.loads(self._http_get(UPDATE_BASE + "update.json", 12).decode("utf-8"))
            if not isinstance(data, dict) or not data.get("version") or not isinstance(data.get("files"), dict):
                raise ValueError("bad feed")
        except urllib.error.HTTPError as e:
            msg = ("The update feed isn't published yet, or the repository is private."
                   if e.code in (403, 404) else f"GitHub answered {e.code}.")
            return {"ok": False, "error": msg, "update": self._update_summary()}
        except Exception:
            return {"ok": False, "error": "Couldn't reach GitHub. Check your connection and try again.",
                    "update": self._update_summary()}
        self._cache_update(update_info={"version": str(data["version"]), "notes": list(data.get("notes") or [])[:12],
                                        "files": data["files"]}, update_checked_at=time.time())
        self._settings_rev += 1      # so the window notices without being asked
        return {"ok": True, "update": self._update_summary()}


    def dismiss_update_popup(self) -> dict:
        """The 'new version available' window is shown once per version; the header chip stays."""
        latest = (self._cache.get("update_info") or {}).get("version", "")
        self._cache_update(update_popup_seen=latest)
        self._settings_rev += 1
        return {"ok": True, "update": self._update_summary()}


    def _update_due(self) -> bool:
        return bool(self._settings.get("auto_update_check")) and \
            time.time() - (self._cache.get("update_checked_at") or 0) > UPDATE_EVERY


    @staticmethod
    def _feed_names(files: dict) -> Optional[list]:
        """The files an update may replace: what the feed lists, if each is a plain code file name.
        The engine and the window must always be among them. None means the feed isn't acceptable."""
        names = list(files or {})
        for n in names:
            if (not isinstance(n, str) or n != os.path.basename(n) or n.startswith(".")
                    or not n.endswith((".py", ".html")) or not isinstance(files[n], str)):
                return None
        if not all(n in names for n in UPDATE_FILES):
            return None
        return names


    def _swap_files(self, new_files: dict, label: str) -> None:
        """Put new_files {name: bytes} into the code folder, keeping what was there in the update_backup folder.
        A manifest records which files existed (to be put back) and which are new (to be removed on restore)."""
        bdir = self._backup_dir()
        os.makedirs(bdir, exist_ok=True)
        for old in glob.glob(os.path.join(bdir, "*.bak")):
            try:
                os.remove(old)
            except OSError:
                pass
        had, added = [], []
        for name in new_files:
            src = os.path.join(_CODE_DIR, name)
            if os.path.isfile(src):
                shutil.copy2(src, os.path.join(bdir, name + ".bak"))
                had.append(name)
            else:
                added.append(name)
        with open(os.path.join(bdir, "version.txt"), "w", encoding="utf-8") as f:
            f.write(label)
        with open(os.path.join(bdir, "files.json"), "w", encoding="utf-8") as f:
            json.dump({"had": had, "added": added}, f)
        for name, blob in new_files.items():
            dst = os.path.join(_CODE_DIR, name)
            with open(dst + ".new", "wb") as f:
                f.write(blob)
                f.flush()
                os.fsync(f.fileno())
            os.replace(dst + ".new", dst)


    def _restart_soon(self) -> None:
        """Start a fresh Yanky a couple of seconds from now (after this one has let go of its single-instance lock), then quit."""
        exe = sys.executable
        if os.name == "nt":
            w = os.path.join(os.path.dirname(exe), "pythonw.exe")
            exe = w if os.path.isfile(w) else exe
        launch = [exe, os.path.join(_CODE_DIR, "yanky_web.py")] + [a for a in sys.argv[1:]]
        code = "import subprocess,sys,time;time.sleep(2.5);subprocess.Popen(sys.argv[1:])"
        flags = (0x00000008 | 0x00000200) if os.name == "nt" else 0   # DETACHED_PROCESS | NEW_PROCESS_GROUP
        subprocess.Popen([exe, "-c", code] + launch, creationflags=flags, close_fds=True, cwd=_CODE_DIR)
        threading.Timer(0.6, self._quit_app).start()


    def install_update(self) -> dict:
        """Download, verify, swap the files the feed lists in, restart. Nothing is replaced unless every check passes."""
        if _FROZEN:
            return {"ok": False, "error": "This copy of Yanky updates through its installer. Download the new installer from the releases page."}
        if self._update_busy:
            return {"ok": False, "error": "An update is already running."}
        self._update_busy = True
        try:
            chk = self.check_update()
            if not chk["ok"]:
                return chk
            info = self._cache.get("update_info") or {}
            if self._vtuple(info["version"]) <= self._vtuple(VERSION):
                return {"ok": False, "error": "Yanky is already up to date.", "update": self._update_summary()}
            names = self._feed_names(info.get("files") or {})
            if names is None:
                return {"ok": False, "error": "The update feed lists files Yanky won't accept. Nothing was changed."}
            blobs = {}
            for name in names:
                want = (info.get("files") or {}).get(name)
                if not want:
                    return {"ok": False, "error": f"The update feed has no checksum for {name}."}
                try:
                    blob = self._http_get(UPDATE_BASE + name, 60)
                except Exception:
                    return {"ok": False, "error": f"Couldn't download {name}. Nothing was changed."}
                if hashlib.sha256(blob).hexdigest() != want:
                    return {"ok": False, "error": f"{name} didn't match its checksum, so it was thrown away. Nothing was changed. Try again in a minute."}
                blobs[name] = blob
            for name, blob in blobs.items():
                if name.endswith(".py"):
                    try:
                        compile(blob, name, "exec")
                    except SyntaxError:
                        return {"ok": False, "error": f"The downloaded {name} doesn't compile. Nothing was changed."}
            if f'VERSION = "{info["version"]}"'.encode() not in blobs["yanky_web.py"]:
                return {"ok": False, "error": "The downloaded files don't match the feed's version. Nothing was changed."}
            try:
                self._swap_files(blobs, VERSION)
            except OSError as e:
                return {"ok": False, "error": f"Yanky couldn't write its own files ({e.strerror or e}). Is it installed somewhere that needs admin rights?"}
            self._log(f"Updated {VERSION} -> {info['version']}. Restarting.")
            self._restart_soon()
            return {"ok": True, "restarting": True, "version": info["version"]}
        finally:
            self._update_busy = False


    def restore_previous(self) -> dict:
        """Put back the files from before the last update."""
        if _FROZEN:
            return {"ok": False, "error": "Not available in the installed build."}
        bdir, old = self._backup_dir(), self._backup_version()
        try:
            with open(os.path.join(bdir, "files.json"), encoding="utf-8") as f:
                man = json.load(f)
            had, added = list(man.get("had") or []), list(man.get("added") or [])
        except Exception:   # a backup from before the manifest existed: the two original files
            had, added = list(UPDATE_FILES), []
        files = {n: os.path.join(bdir, n + ".bak") for n in had}
        if (not old or not all(n in had for n in UPDATE_FILES)
                or not all(os.path.isfile(p) for p in files.values())
                or any(n != os.path.basename(n) for n in had + added)):
            return {"ok": False, "error": "There's no previous version saved."}
        try:
            for n, p in files.items():
                shutil.copy2(p, os.path.join(_CODE_DIR, n + ".new"))
                os.replace(os.path.join(_CODE_DIR, n + ".new"), os.path.join(_CODE_DIR, n))
            for n in added:
                try:
                    os.remove(os.path.join(_CODE_DIR, n))
                except FileNotFoundError:
                    pass
        except OSError as e:
            return {"ok": False, "error": f"Couldn't restore ({e.strerror or e})."}
        self._cache_update(update_checked_at=0)
        self._log(f"Restored v{old}. Restarting.")
        self._restart_soon()
        return {"ok": True, "restarting": True, "version": old}


    def open_app_folder(self) -> dict:
        try:
            if os.name == "nt":
                os.startfile(_APP_DIR)
            else:
                subprocess.Popen(["xdg-open", _APP_DIR])
            return {"ok": True}
        except Exception as e:
            return {"ok": False, "error": str(e)}


    def create_shortcut(self) -> dict:
        """Put a 'Yanky' shortcut with Yanky's icon on the desktop."""
        if os.name != "nt":
            return {"ok": False, "error": "Shortcuts are Windows-only."}
        if _FROZEN:
            target, args = sys.executable, ""
        else:
            pyw = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
            target = pyw if os.path.isfile(pyw) else sys.executable
            args = f'"{os.path.abspath(__file__)}"'
        link = os.path.join(_desktop_dir(), "Yanky.lnk")
        q = lambda v: "'" + str(v).replace("'", "''") + "'"  # PowerShell single-quoted string
        script = (f"$s=(New-Object -ComObject WScript.Shell).CreateShortcut({q(link)});"
                  f"$s.TargetPath={q(target)};$s.Arguments={q(args)};"
                  f"$s.WorkingDirectory={q(_APP_DIR)};$s.Description='Yanky downloader';"
                  + (f"$s.IconLocation={q(ICON_ICO + ',0')};" if os.path.isfile(ICON_ICO) else "")
                  + "$s.Save()")
        try:
            out = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
                                 capture_output=True, text=True, timeout=20, creationflags=_NO_WINDOW)
        except Exception as e:
            return {"ok": False, "error": str(e)}
        if out.returncode != 0 or not os.path.isfile(link):
            return {"ok": False, "error": (out.stderr or "PowerShell couldn't make the shortcut").strip()[:300]}
        self._log(f"Desktop shortcut created: {link}")
        return {"ok": True, "path": link}
