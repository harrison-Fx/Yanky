"""Review first, hold in queue, the page media grabber and the library of saved files"""

import json
import os
import re
import time
import urllib.error
import urllib.request
from typing import Optional
from urllib.parse import urlparse
from yk_base import (AUDIO_FORMATS, QUALITY_OPTIONS, VERSION, _atomic_write_json)
from yk_winutil import (_read_clipboard_text, _reveal_path)
from yk_archive import (gone_kind, youtube_id)
from yk_pages import (
    PAGE_SCAN_MAX_BYTES,
    _LIBRARY_MAX,
    _lib_keys,
    _lib_label,
    parse_page_media,
)
from yk_jobs import (DownloadJob, _is_twitter_url, _safe_dirname, quality_height)


INTAKE_MAX = 500     # most links one "Add links" sheet takes


class ReviewMixin:
    """Review first, hold in queue, the page media grabber and the library of saved files."""

    @staticmethod
    def _check_url(url: str) -> str:
        if not url:
            return "Paste a link first."
        if not url.startswith(("http://", "https://")):
            return "That doesn't look like a link (needs http:// or https://)."
        return ""


    _known_cache: dict = {}

    @classmethod
    def _known_site(cls, url: str):
        """True when yt-dlp has a site-specific extractor for this link, False when only its generic fallback
        would try it, None when that can't be told (yt-dlp isn't importable here)."""
        if url in cls._known_cache:
            return cls._known_cache[url]
        try:
            from yt_dlp.extractor import gen_extractor_classes
            res = any(ie.IE_NAME != "generic" and ie.suitable(url) for ie in gen_extractor_classes())
        except Exception:
            res = None
        if len(cls._known_cache) > 2000:
            cls._known_cache.clear()
        cls._known_cache[url] = res
        return res

    def clip_links(self) -> dict:
        """Web links in the clipboard text, each with whether yt-dlp knows the site. For the clipboard watcher."""
        try:
            text = _read_clipboard_text()
        except Exception:
            return {"ok": True, "links": []}
        if not text or len(text) > 20000:
            return {"ok": True, "links": []}
        out, seen = [], set()
        for m in re.findall(r"https?://[^\s<>\"'`]+", text):
            u = m.rstrip("),.;")
            if u not in seen and len(u) < 2000 and urlparse(u).hostname:
                seen.add(u)
                out.append({"url": u, "known": self._known_site(u)})
            if len(out) >= 50:
                break
        return {"ok": True, "links": out}

    def intake_check(self, urls: list) -> dict:
        """Look over a pile of dropped or pasted links before anything starts: which are links at all, which
        repeat an earlier one, which are already in the download folder, which point at a whole playlist."""
        rows, seen = [], {}
        for i, raw in enumerate((urls or [])[:INTAKE_MAX]):
            url = str(raw or "").strip()[:2000]
            row = {"url": url, "host": "", "bad": bool(self._check_url(url)), "dup": 0, "have": False, "playlist": False, "known": None}
            if not row["bad"]:
                host = (urlparse(url).hostname or "").lower()
                row["host"] = host[4:] if host.startswith("www.") else host
                keys = _lib_keys(url)
                key = keys[0] if keys else url
                if key in seen:
                    row["dup"] = seen[key] + 1
                else:
                    seen[key] = i
                row["have"] = bool(self._lib_find(url))
                row["known"] = self._known_site(url)
                row["playlist"] = bool(re.search(r"[?&]list=", url) and not re.search(r"[?&]v=", url)) or "/playlist" in url
            rows.append(row)
        return {"ok": True, "rows": rows, "truncated": len(urls or []) > INTAKE_MAX}

    def add_batch(self, urls: list, opts: Optional[dict] = None) -> dict:
        """Queue the links picked in the "Add links" sheet with one shared preset. opts: add_url's, plus
        subfolder (put them all in one folder), start (false: they wait in the queue until you start them)
        and playlist_urls (the links that are whole playlists, which download whole)."""
        o = dict(opts or {})
        start = bool(o.pop("start", False))
        folder = str(o.pop("subfolder", "") or "")
        pl_urls = set(o.pop("playlist_urls", []) or [])
        added, errors, intro = 0, [], False
        for url in (urls or [])[:INTAKE_MAX]:
            one = dict(o)
            one["playlist"] = url in pl_urls
            if folder:
                one["subfolder"] = folder
            if not start:
                one["hold"] = True
            r = self.add_url(url, one)
            if r and r.get("ok"):
                added += 1
                intro = intro or bool(r.get("subs_intro"))
            else:
                errors.append({"url": url, "error": (r or {}).get("error", "Couldn't add it.")})
        return {"ok": True, "added": added, "errors": errors, "subs_intro": intro}


    def _probe_info(self, url: str, noplaylist: bool, cookies_path: str, flat: bool, referer: str = "") -> dict:
        """Ask yt-dlp about a link without downloading (patched out in the tests)."""
        import yt_dlp
        opts: dict = {"quiet": True, "no_warnings": True, "noplaylist": noplaylist, "skip_download": True,
                      "extract_flat": "in_playlist" if flat else False, "socket_timeout": 30}
        if _is_twitter_url(url):
            opts["extractor_args"] = {"twitter": {"api": ["legacy"]}}
        if referer:
            opts["http_headers"] = {"Referer": referer}
        if cookies_path and not cookies_path.endswith(".bin") and os.path.isfile(cookies_path):
            opts["cookiefile"] = cookies_path
        opts.update(self._proxy_opts())
        with yt_dlp.YoutubeDL(opts) as ydl:
            return ydl.extract_info(url, download=False) or {}


    def preview_url(self, url: str, playlist: Optional[bool] = None) -> dict:
        """What 'Review first' shows: the video (title, length, the heights it really offers and
        rough sizes) or the playlist (every entry, to untick). Nothing is downloaded."""
        url = (url or "").strip()
        err = self._check_url(url)
        if err:
            return {"ok": False, "error": err}
        cb, cp = self._resolve_cookies(url)
        temp = ""
        try:
            if cp.endswith(".bin"):
                temp = self._decrypt_cookies_to_temp(cp)
                cp = temp
            pl = self._session["playlist"] if playlist is None else playlist
            info = self._probe_info(url, not pl, cp, pl)
        except Exception as e:
            msg = str(e).replace("ERROR: ", "").strip()
            gone = gone_kind(msg) if youtube_id(url) and self._archive_enabled() else ""
            return {"ok": False, "error": f"Couldn't look that link up: {msg[:200]}", "gone": gone,
                    "page": bool(re.search(r"Unsupported URL", msg, re.I))}
        finally:
            if temp:
                try:
                    os.remove(temp)
                except OSError:
                    pass
        entries = info.get("entries")
        if entries is not None:
            rows = []
            for i, e in enumerate(list(entries)[:2000], 1):
                e = e or {}
                eu = e.get("url") or e.get("webpage_url") or ""
                if not eu.startswith("http") and e.get("id") and str(e.get("ie_key", "")).lower() == "youtube":
                    eu = f"https://www.youtube.com/watch?v={e['id']}"
                rows.append([i, (e.get("title") or "").strip() or f"Item {i}", e.get("duration") or 0,
                             1 if eu and self._lib_find(eu) else 0])
            return {"ok": True, "kind": "playlist", "url": url, "title": (info.get("title") or "Playlist").strip(),
                    "uploader": (info.get("uploader") or info.get("channel") or "").strip(),
                    "count": len(rows), "entries": rows, "folder": _safe_dirname(info.get("title")),
                    "total_duration": sum(r[2] or 0 for r in rows)}
        by_h: dict[int, int] = {}
        audio_size = 0
        for f in info.get("formats") or []:
            size = f.get("filesize") or f.get("filesize_approx") or 0
            if f.get("vcodec") not in (None, "none") and (f.get("width") or f.get("height")):
                h = min(f.get("width") or 10 ** 6, f.get("height") or 10 ** 6)
                by_h[h] = max(by_h.get(h, 0), size)
            elif f.get("acodec") not in (None, "none") and f.get("vcodec") in (None, "none"):
                audio_size = max(audio_size, size)
        sizes = {str(h): (sz + audio_size if sz else 0) for h, sz in by_h.items()}
        return {"ok": True, "kind": "video", "url": url, "title": (info.get("title") or url).strip(),
                "uploader": (info.get("uploader") or info.get("channel") or "").strip(),
                "duration": info.get("duration") or 0, "thumb": info.get("thumbnail") or "",
                "heights": sorted(by_h, reverse=True), "sizes": sizes, "have": self._have_summary(url)}


    def _have_summary(self, url: str) -> Optional[dict]:
        e = self._lib_find(url)
        if not e:
            return None
        return {"audio": bool(e.get("audio")), "height": e.get("height") or 0, "fmt": e.get("fmt") or "",
                "label": _lib_label(e), "at": e.get("at") or 0, "name": os.path.basename(e["path"])}


    def reveal_saved(self, url: str) -> dict:
        """Show the file Yanky saved for this link in Explorer."""
        e = self._lib_find((url or "").strip())
        if not e:
            return {"ok": False, "error": "That file isn't there any more."}
        try:
            _reveal_path(e["path"])
            return {"ok": True}
        except Exception as ex:
            return {"ok": False, "error": str(ex)}


    # ---- page media ---------------------------------------------------------------
    def scan_page(self, url: str) -> dict:
        """Fetch one web page and list the media it links to. No scripts run, nothing is followed."""
        url = (url or "").strip()
        if urlparse(url).scheme not in ("http", "https") or not urlparse(url).hostname:
            return {"ok": False, "error": "That isn't a web address."}
        req = urllib.request.Request(url, headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36 Yanky/" + VERSION,
            "Accept": "text/html,application/xhtml+xml;q=0.9,*/*;q=0.5", "Accept-Language": "en"})
        try:
            with urllib.request.urlopen(req, timeout=15) as r:
                ctype = (r.headers.get("Content-Type") or "").lower()
                final = r.geturl()
                raw = r.read(PAGE_SCAN_MAX_BYTES)
                charset = r.headers.get_content_charset() or "utf-8"
        except urllib.error.HTTPError as e:
            return {"ok": False, "error": f"The site answered {e.code}. It may be blocking Yanky or asking you to sign in."}
        except Exception:
            return {"ok": False, "error": "Couldn't open the page. The site may be down or blocking Yanky."}
        if ctype.startswith(("video/", "audio/")):
            kind = "audio" if ctype.startswith("audio/") else "video"
            rows = [{"type": kind, "name": os.path.basename(urlparse(final).path) or final, "host": urlparse(final).hostname or "",
                     "url": final, "embed": False}]
        elif "html" in ctype or "xml" in ctype or not ctype:
            rows = parse_page_media(raw.decode(charset, "replace"), final)
        else:
            rows = []
        for i, row in enumerate(rows, 1):
            row["i"] = i
        return {"ok": True, "url": url, "page": final, "rows": rows}


    def check_media(self, url: str, referer: str = "") -> dict:
        """Ask yt-dlp whether one media link can be read (no download). status: playable | unreadable."""
        url = (url or "").strip()
        if urlparse(url).scheme not in ("http", "https"):
            return {"ok": False, "error": "Not a web address."}
        try:
            info = (self._probe_info(url, True, "", False, referer) if referer else self._probe_info(url, True, "", False)) or {}
        except Exception:
            return {"ok": True, "status": "unreadable"}
        heights = [f.get("height") for f in (info.get("formats") or []) if f.get("height")]
        return {"ok": True, "status": "playable", "height": max(heights) if heights else int(info.get("height") or 0),
                "duration": info.get("duration") or 0}


    # ---- hold in queue ------------------------------------------------------------
    def _hold_fetch(self, job: DownloadJob) -> None:
        """Fill a held card in: title and size estimate. Failure just leaves it plain; it can still be started."""
        try:
            r = self.preview_url(job.url, playlist=False)
        except Exception:
            r = {}
        if r.get("ok") and r.get("kind") == "video" and job.state == "held":
            job.title = r.get("title") or job.title
            th = r.get("thumb")
            if isinstance(th, str) and th.startswith(("http://", "https://")) and len(th) <= 600:
                job.thumb = th
            job.hold_sizes = {str(k): v for k, v in (r.get("sizes") or {}).items()}
        job.hold_ready = True
        self._save_queue()


    def hold_start(self, job_id: int) -> dict:
        with self._lock:
            job = self._jobs.get(int(job_id))
        if not job or job.state != "held":
            return {"ok": False, "error": "That item isn't on hold."}
        job.state, job.status = "queued", "Queued"
        self._job_queue.put(job)
        self._job_log(job, f"Started from hold: {job.title or job.url}")
        self._save_queue()
        return {"ok": True}


    def hold_start_all(self) -> dict:
        with self._lock:
            held = [j for j in self._jobs.values() if j.state == "held"]
        for job in reversed(held):          # oldest first (newest are at the front)
            self.hold_start(job.id)
        return {"ok": True, "started": len(held)}


    def hold_change(self, job_id: int, opts: dict) -> dict:
        """Change what a held item will download as: audio_only, quality, audio_format."""
        with self._lock:
            job = self._jobs.get(int(job_id))
        if not job or job.state != "held":
            return {"ok": False, "error": "That item isn't on hold."}
        o = opts or {}
        if "audio_only" in o:
            job.audio_only = bool(o["audio_only"])
        if o.get("quality") in QUALITY_OPTIONS:
            job.quality = self._effective_quality(o["quality"])
        if o.get("audio_format") in AUDIO_FORMATS:
            job.audio_format = o["audio_format"]
        self._save_queue()
        return {"ok": True}


    # ---- library: already downloaded? -------------------------------------------
    def _lib(self) -> dict:
        if getattr(self, "_lib_data", None) is None:
            try:
                with open(self._lib_path, encoding="utf-8") as f:
                    d = json.load(f)
                self._lib_data = d.get("items", {}) if isinstance(d, dict) else {}
            except Exception:
                self._lib_data = {}
        return self._lib_data


    def _lib_record(self, url: str, path: str, height: int, ext: str, audio: bool, audio_format: str, title: str,
                    thumb_url: str = "", audio_quality: str = "auto") -> None:
        if not path or not os.path.isfile(path):
            return
        try:
            size = os.path.getsize(path)
        except OSError:
            size = 0
        entry = {"path": path, "title": title or os.path.basename(path), "audio": bool(audio),
                 "height": 0 if audio else int(height or 0), "fmt": (audio_format if audio and audio_format != "original" else ext) or "",
                 "at": int(time.time()), "url": (url or "").strip()[:600], "size": size,
                 "q": (f"{int(height)}p" if height else "") if not audio else (f"{audio_quality}k" if str(audio_quality).isdigit() else "")}
        with self._lib_lock:
            lib = self._lib()
            for k in _lib_keys(url):
                lib.pop(k, None)
                lib[k] = entry          # newest last
            while len(lib) > _LIBRARY_MAX:
                lib.pop(next(iter(lib)))
            try:
                _atomic_write_json(self._lib_path, {"v": 1, "items": lib})
            except Exception:
                pass
        self._thumb_fetch_later(entry, thumb_url)


    def _lib_find(self, url: str) -> Optional[dict]:
        """The saved copy of this link, if its file is still there."""
        lib = self._lib()
        for k in _lib_keys(url):
            e = lib.get(k)
            if e and os.path.isfile(e.get("path", "")):
                return e
        return None


    @staticmethod
    def _lib_same(e: dict, audio_only: bool, quality: str, audio_format: str) -> bool:
        """Would downloading with these options just make the same file again?"""
        if bool(e.get("audio")) != bool(audio_only):
            return False
        if audio_only:
            return audio_format == "original" or not e.get("fmt") or e["fmt"] == audio_format
        h = quality_height(quality)
        return not h or not e.get("height") or e["height"] == h


    def clipboard_url(self) -> str:
        try:
            clip = _read_clipboard_text().strip()
        except Exception:
            return ""
        if clip.startswith(("http://", "https://")) and "\n" not in clip and len(clip) < 2000:
            with self._lock:
                if any(j.url == clip for j in self._jobs.values()):
                    return ""
            return clip
        return ""
