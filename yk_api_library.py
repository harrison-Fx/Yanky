"""The Library screen: the list of what Yanky has saved, small thumbnails, and the row actions.

The list is the same file the "already downloaded?" check uses (yanky_library.json). Nothing here ever deletes a
downloaded file: "forget" only removes the line from Yanky's list."""

import base64
import hashlib
import os
import subprocess
import sys
import threading
import urllib.request
import webbrowser
from concurrent.futures import ThreadPoolExecutor
from typing import Optional
from urllib.parse import urlparse
from yk_base import (VERSION, _atomic_write_json)
from yk_winutil import (_reveal_path, _write_clipboard_text)
from yk_archive import youtube_id
from yk_pages import _LIBRARY_MAX


THUMB_MAX_BYTES = 400_000        # a thumbnail bigger than this is skipped
THUMB_TIMEOUT = 8
THUMBS_PER_CALL = 60             # the screen asks for the rows it can see, a batch at a time
LIST_MAX = _LIBRARY_MAX


def _site_of(url: str) -> str:
    """The site a saved link came from, as a plain host name."""
    try:
        host = (urlparse(url or "").hostname or "").lower()
    except Exception:
        return ""
    host = host[4:] if host.startswith("www.") else host
    host = host[2:] if host.startswith("m.") else host
    return "youtube.com" if host == "youtu.be" else host


def _url_from_key(key: str) -> str:
    """Older entries have no link stored: the YouTube ID or the cleaned address in the key is enough to rebuild one."""
    if key.startswith("yt:"):
        return "https://www.youtube.com/watch?v=" + key[3:]
    if key.startswith("u:"):
        return "https://" + key[2:]
    return ""


def _image_ext(data: bytes) -> str:
    if data[:3] == b"\xff\xd8\xff":
        return ".jpg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return ".png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return ".webp"
    return ""


_MIME = {".jpg": "image/jpeg", ".png": "image/png", ".webp": "image/webp"}


class LibraryMixin:
    """List, open, forget and thumbnail what Yanky has saved."""

    @property
    def _thumb_dir(self) -> str:
        return os.path.join(os.path.dirname(self._lib_path), "yanky_thumbs")

    # ---- reading the list ---------------------------------------------------------
    def _lib_rows(self) -> list:
        """(key, entry) once per saved file, newest first. One entry can sit under several keys."""
        seen, out = set(), []
        with self._lib_lock:
            for key, e in list(self._lib().items()):
                if not isinstance(e, dict) or not e.get("path") or id(e) in seen:
                    continue
                seen.add(id(e))
                out.append((key, e))
        out.sort(key=lambda ke: ke[1].get("at") or 0, reverse=True)
        return out

    def library_list(self) -> dict:
        rows, missing = [], 0
        for key, e in self._lib_rows()[:LIST_MAX]:
            path = e["path"]
            try:
                size = os.path.getsize(path)
                here = True
            except OSError:
                size, here = e.get("size") or 0, False
            if not here:
                missing += 1
            url = e.get("url") or _url_from_key(key)
            audio = bool(e.get("audio"))
            rows.append({
                "key": key, "title": e.get("title") or os.path.basename(path), "site": _site_of(url),
                "audio": audio, "fmt": (e.get("fmt") or "").upper(),
                "q": e.get("q") or (f"{e['height']}p" if e.get("height") and not audio else ""),
                "size": size, "at": e.get("at") or 0, "here": here, "url": url,
                "name": os.path.basename(path), "thumb": bool(e.get("th")) and e.get("th") != "-",
                "can_thumb": e.get("th") != "-",
            })
        return {"ok": True, "rows": rows, "missing": missing, "size": self._settings.get("library_size", "default"),
                "thumbs": self.library_thumb_info()}

    def _lib_entry(self, key: str) -> Optional[dict]:
        with self._lib_lock:
            e = self._lib().get(key)
        return e if isinstance(e, dict) else None

    # ---- row actions --------------------------------------------------------------
    def library_open(self, key: str) -> dict:
        e = self._lib_entry(key)
        if not e or not os.path.isfile(e["path"]):
            return {"ok": False, "error": "That file isn't there any more."}
        try:
            if os.name == "nt":
                os.startfile(e["path"])      # opens it in the default player
            else:
                subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", e["path"]])
            return {"ok": True}
        except Exception as ex:
            return {"ok": False, "error": str(ex)}

    def library_show(self, key: str) -> dict:
        e = self._lib_entry(key)
        if not e or not os.path.isfile(e["path"]):
            return {"ok": False, "error": "That file isn't there any more."}
        try:
            _reveal_path(e["path"])
            return {"ok": True}
        except Exception as ex:
            return {"ok": False, "error": str(ex)}

    def library_copy(self, key: str) -> dict:
        e = self._lib_entry(key)
        url = (e or {}).get("url") or _url_from_key(key)
        return {"ok": bool(url) and bool(_write_clipboard_text(url))}

    def library_page(self, key: str) -> dict:
        e = self._lib_entry(key)
        url = (e or {}).get("url") or _url_from_key(key)
        if urlparse(url).scheme not in ("http", "https"):
            return {"ok": False, "error": "No link was kept for this one."}
        webbrowser.open(url)
        return {"ok": True}

    def library_forget(self, keys) -> dict:
        """Take rows off the list. The files stay exactly where they are."""
        want = {k for k in (keys or []) if isinstance(k, str)}
        n = 0
        with self._lib_lock:
            lib = self._lib()
            objs = [lib[k] for k in want if k in lib]
            for k in list(lib):
                if k in want or any(lib[k] is o for o in objs):
                    self._drop_thumb(lib[k], lib, k)
                    lib.pop(k, None)
                    n += 1
            self._lib_save_locked()
        return {"ok": True, "n": n}

    def library_clean(self) -> dict:
        """Forget every row whose file is gone."""
        with self._lib_lock:
            lib = self._lib()
            gone = [k for k, e in lib.items() if isinstance(e, dict) and not os.path.isfile(e.get("path", ""))]
            for k in gone:
                self._drop_thumb(lib[k], lib, k)
                lib.pop(k, None)
            self._lib_save_locked()
        return {"ok": True, "n": len(gone)}

    def _lib_save_locked(self) -> None:
        try:
            _atomic_write_json(self._lib_path, {"v": 1, "items": self._lib()})
        except Exception:
            pass

    # ---- thumbnails ---------------------------------------------------------------
    @staticmethod
    def _thumb_url_for(entry: dict, given: str) -> str:
        """YouTube: the small 320x180 picture (about 15 KB) from the video ID. Elsewhere: the link the site gave us."""
        vid = youtube_id(entry.get("url") or "")
        if vid:
            return f"https://i.ytimg.com/vi/{vid}/mqdefault.jpg"
        return given if urlparse(given or "").scheme in ("http", "https") else ""

    def _thumb_fetch(self, entry: dict, given: str = "") -> bool:
        """Save a small local copy for this entry. True when there is one afterwards."""
        url = self._thumb_url_for(entry, given)
        if not url:
            return False
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Yanky/" + VERSION, "Accept": "image/*"})
            with urllib.request.urlopen(req, timeout=THUMB_TIMEOUT) as r:
                data = r.read(THUMB_MAX_BYTES + 1)
        except Exception:
            return False
        ext = _image_ext(data)
        if not ext or len(data) > THUMB_MAX_BYTES:
            return False
        name = hashlib.sha1((entry.get("path", "") + str(entry.get("at", ""))).encode("utf-8", "replace")).hexdigest()[:16] + ext
        try:
            os.makedirs(self._thumb_dir, exist_ok=True)
            tmp = os.path.join(self._thumb_dir, name + ".tmp")
            with open(tmp, "wb") as f:
                f.write(data)
            os.replace(tmp, os.path.join(self._thumb_dir, name))
        except OSError:
            return False
        entry["th"] = name
        return True

    def _thumb_fetch_later(self, entry: dict, given: str) -> None:
        """At the end of a download: fetch the picture without holding anything up."""
        def work() -> None:
            ok = self._thumb_fetch(entry, given)
            with self._lib_lock:
                if not ok and not entry.get("th"):
                    entry["th"] = "-" if not self._thumb_url_for(entry, given) else ""
                self._lib_save_locked()
        threading.Thread(target=work, daemon=True, name="yk-thumb").start()

    def _drop_thumb(self, entry: dict, lib: dict, key: str) -> None:
        name = entry.get("th") if isinstance(entry, dict) else ""
        if not name or name == "-" or any(o is not entry and isinstance(o, dict) and o.get("th") == name for o in lib.values()):
            return
        try:
            os.remove(os.path.join(self._thumb_dir, name))
        except OSError:
            pass

    def library_thumbs(self, keys) -> dict:
        """Pictures for the rows on screen, as small data addresses. Missing ones are fetched now (older rows)."""
        keys = [k for k in (keys or []) if isinstance(k, str)][:THUMBS_PER_CALL]
        todo = []
        for k in keys:
            e = self._lib_entry(k)
            if e and not self._thumb_path(e) and e.get("th") != "-":
                if not e.get("url"):
                    e["url"] = _url_from_key(k)
                todo.append(e)
        if todo:
            with ThreadPoolExecutor(max_workers=4) as pool:
                list(pool.map(lambda e: self._thumb_fetch(e), todo))
            with self._lib_lock:
                for e in todo:
                    if not self._thumb_path(e):
                        e["th"] = "-"
                self._lib_save_locked()
        out = {}
        for k in keys:
            e = self._lib_entry(k)
            p = self._thumb_path(e) if e else ""
            if p:
                try:
                    with open(p, "rb") as f:
                        out[k] = f"data:{_MIME.get(os.path.splitext(p)[1], 'image/jpeg')};base64," + base64.b64encode(f.read()).decode()
                except OSError:
                    pass
        return {"ok": True, "thumbs": out, "info": self.library_thumb_info()}

    def _thumb_path(self, entry: dict) -> str:
        name = entry.get("th") if isinstance(entry, dict) else ""
        if not name or name == "-":
            return ""
        p = os.path.join(self._thumb_dir, os.path.basename(name))
        return p if os.path.isfile(p) else ""

    def library_thumb_info(self) -> dict:
        n = total = 0
        try:
            for f in os.scandir(self._thumb_dir):
                if f.is_file() and not f.name.endswith(".tmp"):
                    n += 1
                    total += f.stat().st_size
        except OSError:
            pass
        return {"count": n, "bytes": total}

    def library_thumb_clear(self) -> dict:
        """Delete the saved pictures. They come back by themselves the next time the Library asks for them."""
        try:
            for f in os.scandir(self._thumb_dir):
                try:
                    os.remove(f.path)
                except OSError:
                    pass
        except OSError:
            pass
        with self._lib_lock:
            for e in self._lib().values():
                if isinstance(e, dict) and "th" in e:
                    e.pop("th", None)
            self._lib_save_locked()
        return {"ok": True, "thumbs": self.library_thumb_info()}


__all__ = ["LibraryMixin"]
