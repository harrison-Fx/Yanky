"""Finding archived copies of private or deleted YouTube videos"""

import json
import os
import threading
import time
import urllib.error
import urllib.request
import webbrowser
from typing import Optional
from yk_base import (_atomic_write_json)
from yk_jobs import DownloadJob
from yk_winutil import (_write_clipboard_text)
from yk_archive import (
    ARCHIVE_API,
    ARCHIVE_FOUND_TTL,
    ARCHIVE_GAP,
    ARCHIVE_MAX_KEPT,
    ARCHIVE_NONE_TTL,
    ARCHIVE_TIMEOUT,
    _YT_ID_RE,
    _archive_summarise,
    gone_kind,
    youtube_id,
)


class ArchiveMixin:
    """Finding archived copies of private or deleted YouTube videos."""

    def _archive_load(self) -> dict:
        try:
            with open(self._archive_path, encoding="utf-8") as f:
                data = json.load(f)
            items = data.get("items") if isinstance(data, dict) and data.get("v") == 1 else None
            if isinstance(items, dict):
                return {k: v for k, v in items.items()
                        if _YT_ID_RE.match(k) and isinstance(v, dict) and isinstance(v.get("r"), dict)
                        and isinstance(v.get("t"), (int, float))}
        except Exception:
            pass
        return {}


    def _archive_fresh(self, entry: dict) -> bool:
        ttl = ARCHIVE_NONE_TTL if entry["r"].get("state") == "none" else ARCHIVE_FOUND_TTL
        return time.time() - entry["t"] < ttl


    def _archive_save(self) -> None:
        if not self._settings.get("archive_remember", True):
            return
        with self._archive_lock:
            live = {k: v for k, v in self._archive_cache.items() if self._archive_fresh(v)}
            if len(live) > ARCHIVE_MAX_KEPT:
                live = dict(sorted(live.items(), key=lambda kv: kv[1]["t"], reverse=True)[:ARCHIVE_MAX_KEPT])
            self._archive_cache = live
            try:
                _atomic_write_json(self._archive_path, {"v": 1, "items": live})
            except Exception:
                pass


    def _archive_enabled(self) -> bool:
        return bool(self._settings.get("archive_lookup", True))


    def _archive_lookup(self, vid: str, force: bool = False, save: bool = True) -> dict:
        """Cached answer, or one polite request to the service. {"ok", "r", "t", "cached"} or {"ok": False, "error"}."""
        with self._archive_lock:
            hit = self._archive_cache.get(vid)
        if hit and not force and self._archive_fresh(hit):
            return {"ok": True, "r": hit["r"], "t": hit["t"], "cached": True}
        base = os.environ.get("YANKY_ARCHIVE_BASE") or ARCHIVE_API
        with self._archive_net:                      # one at a time, with a gap, shared by single and bulk lookups
            wait = ARCHIVE_GAP - (time.time() - self._archive_last)
            if wait > 0:
                time.sleep(wait)
            try:
                raw = self._http_get(base + vid, ARCHIVE_TIMEOUT)
            except urllib.error.HTTPError as e:
                msg = ("The lookup service is busy right now. Try again in a minute." if e.code in (429, 503)
                       else f"The lookup service answered with an error ({e.code}).")
                return {"ok": False, "error": msg}
            except Exception:
                return {"ok": False, "error": "Couldn't reach the lookup service. It may be down, or your connection dropped."}
            finally:
                self._archive_last = time.time()
        try:
            res = _archive_summarise(vid, json.loads(raw.decode("utf-8", "replace")))
        except ValueError as e:
            return {"ok": False, "error": str(e)}
        except Exception:
            return {"ok": False, "error": "The lookup service sent something Yanky couldn't read."}
        now = time.time()
        with self._archive_lock:
            self._archive_cache[vid] = {"t": now, "r": res}
            for sv in res["services"]:
                for ln in sv["links"]:
                    self._archive_urls.add(ln["url"])
        if save:
            self._archive_save()
        return {"ok": True, "r": res, "t": now, "cached": False}


    def _archive_gate(self) -> Optional[dict]:
        if not self._archive_enabled():
            return {"ok": False, "error": "Archive lookup is turned off in Settings."}
        if self._settings.get("archive_ask", True) and not self._archive_ok:
            return {"ok": False, "need_consent": True}
        return None


    def _item_gone(self, job: "DownloadJob", idx: int) -> tuple[str, str]:
        """(kind, video id) when this failed playlist item is a gone YouTube video, else ('', '')."""
        it = job.items.get(idx)
        vid = youtube_id(job.item_urls.get(idx, ""))
        if not it or it["s"] != "failed" or not vid:
            return "", ""
        kind = gone_kind(it.get("e", ""))
        if not kind:
            t = (it.get("t") or "").strip().lower()
            kind = "private" if t == "[private video]" else "removed" if t == "[deleted video]" else ""
        return (kind, vid) if kind else ("", "")


    def archive_consent(self, never_ask: bool = False) -> dict:
        """The first-use screen was confirmed. Optionally: stop asking from now on."""
        self._archive_ok = True
        if never_ask and self._settings.get("archive_ask", True):
            self._settings["archive_ask"] = False
            self._save_settings()
        return {"ok": True, "settings": self._public_settings()}


    def _archive_reply(self, got: dict, label: str, kind: str) -> dict:
        if not got.get("ok"):
            return got
        return {"ok": True, "result": got["r"], "checked_at": got["t"], "cached": got["cached"],
                "label": label, "kind": kind}


    def find_archived_item(self, job_id: int, idx: int, force: bool = False) -> dict:
        """Archive lookup for one failed playlist item."""
        with self._lock:
            job = self._jobs.get(int(job_id))
        idx = int(idx)
        if not job:
            return {"ok": False, "error": "No such playlist"}
        kind, vid = self._item_gone(job, idx)
        if not vid:
            return {"ok": False, "error": "That item isn't a private or deleted YouTube video."}
        gate = self._archive_gate()
        if gate:
            return gate
        return self._archive_reply(self._archive_lookup(vid, bool(force)),
                                   f"Item {idx} in \u201c{job.title or 'this playlist'}\u201d", kind)


    def find_archived_job(self, job_id: int, force: bool = False) -> dict:
        """Archive lookup for a single link that failed as private or removed."""
        with self._lock:
            job = self._jobs.get(int(job_id))
        if not job or job.playlist:
            return {"ok": False, "error": "No such download"}
        kind = gone_kind(job.err_text) if job.state == "error" else ""
        vid = youtube_id(job.url)
        if not kind or not vid:
            return {"ok": False, "error": "That link isn't a private or deleted YouTube video."}
        gate = self._archive_gate()
        if gate:
            return gate
        return self._archive_reply(self._archive_lookup(vid, bool(force)), "This link", kind)


    def find_archived_url(self, url: str, force: bool = False) -> dict:
        """Archive lookup for a link the review sheet couldn't open because the video is gone."""
        vid = youtube_id(url)
        if not vid:
            return {"ok": False, "error": "That isn't a YouTube video link."}
        gate = self._archive_gate()
        if gate:
            return gate
        return self._archive_reply(self._archive_lookup(vid, bool(force)), "This link", "")


    def archive_open(self, url: str) -> dict:
        """Open one of the links from a result in the browser (only links the service gave)."""
        if url not in self._archive_urls:
            return {"ok": False, "error": "That link didn't come from a lookup."}
        try:
            webbrowser.open(url)
            return {"ok": True}
        except Exception as e:
            return {"ok": False, "error": str(e)}


    def archive_copy(self, url: str) -> dict:
        if url not in self._archive_urls:
            return {"ok": False, "error": "That link didn't come from a lookup."}
        return {"ok": _write_clipboard_text(url)}


    def archive_site(self) -> dict:
        try:
            webbrowser.open("https://findyoutubevideo.thetechrobo.ca/")
            return {"ok": True}
        except Exception:
            return {"ok": False}


    def archive_clear(self) -> dict:
        with self._archive_lock:
            self._archive_cache = {}
        try:
            os.remove(self._archive_path)
        except OSError:
            pass
        return {"ok": True}


    def archive_bulk_start(self, job_id: int) -> dict:
        """Look up every gone item of one playlist, one at a time. Stop any time; results stay."""
        with self._lock:
            job = self._jobs.get(int(job_id))
        if not job:
            return {"ok": False, "error": "No such playlist"}
        if self._archive_bulk.get("running"):
            return {"ok": False, "error": "A check is already running."}
        gate = self._archive_gate()
        if gate:
            return gate
        todo = [(i, v) for i in sorted(job.items) for k, v in [self._item_gone(job, i)] if v]
        if not todo:
            return {"ok": False, "error": "There are no private or deleted items to look up."}
        st = {"job": job.id, "total": len(todo), "done": 0, "cur": 0, "running": True, "stop": False, "note": ""}
        self._archive_bulk = st

        def run() -> None:
            bad = 0
            try:
                for idx, vid in todo:
                    if st["stop"] or self._quitting:
                        break
                    st["cur"] = idx
                    got = self._archive_lookup(vid, False, save=False)
                    st["done"] += 1
                    if got.get("ok"):
                        bad = 0
                    else:
                        bad += 1
                        if bad >= 3:
                            st["note"] = got.get("error", "The lookup service isn't answering.")
                            break
            finally:
                st["cur"] = 0
                st["running"] = False
                self._archive_save()

        threading.Thread(target=run, daemon=True).start()
        return {"ok": True, "total": len(todo)}


    def archive_bulk_stop(self) -> dict:
        self._archive_bulk["stop"] = True
        return {"ok": True}


    def _archive_chip(self, vid: str):
        """[state, copies, services] for a video that already has a saved answer, else None."""
        with self._archive_lock:
            hit = self._archive_cache.get(vid)
        if not hit or not self._archive_fresh(hit):
            return None
        r = hit["r"]
        return [r["state"], r["copies"], len(r["services"])]
