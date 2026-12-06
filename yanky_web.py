"""
Yanky (web UI edition): a yt-dlp downloader whose window is an HTML page
(yanky_ui.html) drawn by pywebview, with this file as the engine underneath.

Same engine as yanky.py: download queue, per-item quality, audio-only,
playlists, cancel/pause/resume/retry, DPAPI-encrypted cookie profiles,
toast notifications and a tray icon. Mobile pairing has been removed.

Requirements:
    pip install yt-dlp pywebview
    ffmpeg on PATH (or pointed to from the Requirements check)
Optional:
    pip install pystray pillow    (tray icon)
    pip install winotify          (toast notifications)

Downloads run as `python -m yt_dlp` subprocesses so they can be reliably
cancelled or paused/resumed.
"""

import collections
import ctypes
import datetime
import os
import queue
import subprocess
import sys
import threading
import time
from typing import Optional
from urllib.parse import urlparse
if os.name == "nt":
    import ctypes.wintypes
from yk_base import (
    AUDIO_FORMATS,
    AUDIO_FORMAT_LABELS,
    AUDIO_QUALITIES,
    BROWSER_OPTIONS,
    DEST_RE,
    FORMATS_RE,
    MERGER_RE,
    PERCENT_RE,
    PLAYLIST_RE,
    QUALITY_OPTIONS,
    QUALITY_RE,
    QUICK_PARTS,
    SETTINGS_DEFAULTS,
    SIZE_RE,
    SPEED_RE,
    TERMINAL_STATES,
    _APP_DIR,
    _FILE_PRINT_RE,
    _FROZEN,
    _LOG_MAX_LINES,
    _NO_WINDOW,
    _NotifyState,
    _fmt_size,
    _parse_ykfile,
    _size_to_bytes,
    _to_si,
)
from yk_changelog import (
    CHANGELOG,
)
from yk_winutil import (
    ICON_PNG,
    _WindowStateSaver,
    _bootstrap_webview,
    _browser_running,
    _icon_later,
    _is_usable_icon,
    _keep_awake,
    _kill_tree,
    _load_window_state,
    _msgbox,
    _refresh_path,
    _resource_path,
    _reveal_path,
    _set_app_id,
    _write_clipboard_text,
)
from yk_cookies import (
    SIGNIN_SITES,
)
from yk_pages import (
    _lib_label,
)
from yk_jobs import (
    ARCHIVE_DIR,
    DownloadJob,
    _ERROR_HINTS,
    _entry_url,
    _find_output_file,
    _is_twitter_url,
    _remove_archive,
    _safe_dirname,
    _title_from_dest,
    build_command,
    format_for_quality,
    quality_height,
)
from yk_api_archive import (
    ArchiveMixin,
)
from yk_api_cookies import (
    CookiesMixin,
)
from yk_api_playlist import (
    PlaylistMixin,
)
from yk_api_requirements import (
    RequirementsMixin,
)
from yk_api_review import (
    ReviewMixin,
)
from yk_api_state import (
    StateMixin,
)
from yk_api_updater import (
    UpdaterMixin,
)
from yk_api_window import (
    WindowMixin,
)

VERSION = "1.8.1"    # keep this exact line: the updater of installed copies looks for it

# Everything the engine modules define is also reachable as yanky_web.<name> (the tests and old code use it).
from yk_base import *  # noqa: F401,F403
from yk_changelog import *  # noqa: F401,F403
from yk_winutil import *  # noqa: F401,F403
from yk_archive import *  # noqa: F401,F403
from yk_cookies import *  # noqa: F401,F403
from yk_pages import *  # noqa: F401,F403
from yk_jobs import *  # noqa: F401,F403



class Api(UpdaterMixin, CookiesMixin, RequirementsMixin, StateMixin, ReviewMixin, ArchiveMixin, PlaylistMixin, WindowMixin):
    def __init__(self) -> None:
        self._window = None
        self._tray = None
        self._quitting = False
        self._lock = threading.RLock()
        self._save_lock = threading.Lock()
        self._save_pending = False
        self._jobs: "collections.OrderedDict[int, DownloadJob]" = collections.OrderedDict()
        self._job_queue: queue.Queue = queue.Queue()
        self._last_progress_log: dict[int, float] = {}
        self._tasks: dict[str, dict] = {}
        self._signin: Optional[dict] = None
        self._signin_seq = 0
        self._picked_files: set[str] = set()
        self._refreshing: set[str] = set()
        self._settings_rev = 0
        self._req: Optional[dict] = None
        self._req_rev = 0
        self._req_lock = threading.RLock()
        self._checking = False
        self._update_busy = False

        self._log_path      = os.path.join(_APP_DIR, "yanky.log")
        self._queue_path    = os.path.join(_APP_DIR, "yanky_queue.json")
        self._lib_path = os.path.join(os.path.dirname(self._queue_path), "yanky_library.json")
        self._lib_lock = threading.Lock()
        self._lib_data = None
        self._settings_path = os.path.join(_APP_DIR, "yanky_settings.json")
        self._cookies_dir   = os.path.join(_APP_DIR, "cookies")
        self._cache_path    = os.path.join(_APP_DIR, "yanky_cache.json")
        self._cache_lock    = threading.Lock()
        self._archive_path  = os.path.join(_APP_DIR, "yanky_archive.json")
        self._archive_lock  = threading.Lock()       # the cache dict
        self._archive_net   = threading.Lock()       # one request at a time, spaced out
        self._archive_last  = 0.0
        self._archive_ok    = False                  # consent screen answered in this session
        self._archive_urls: set[str] = set()         # links the sheet may open or copy
        self._archive_bulk: dict = {}
        self._archive_cache: dict = self._archive_load()
        self._cache: dict   = self._load_cache()

        self._log_seq = 0
        self._log_entries: collections.deque = collections.deque(maxlen=600)
        self._log_file_lines: collections.deque = collections.deque(maxlen=_LOG_MAX_LINES)   # newest first
        self._log_dirty = False
        self._log_lock = threading.Lock()

        # Session-only quick choices (not saved, same as the tkinter version)
        self._session = {"quality": "Best", "audio_only": False, "playlist": False}

        self._settings = dict(SETTINGS_DEFAULTS)
        self._load_settings()
        self._load_log_history()

        _refresh_path()
        # Quick check from saved results (no network, and ffmpeg only runs if it changed),
        # so the window already has an answer the moment it asks.
        self._compute_requirements()

        threading.Thread(target=self._worker, daemon=True).start()
        self._load_queue()
        threading.Thread(target=self._background_startup, daemon=True).start()


    def get_state(self) -> dict:
        return {
            "version": VERSION,
            "settings": self._public_settings(),
            "session": dict(self._session),
            "qualities": QUALITY_OPTIONS,
            "audio_formats": [[k, AUDIO_FORMAT_LABELS[k]] for k in AUDIO_FORMATS],
            "audio_qualities": AUDIO_QUALITIES,
            "quick_parts": QUICK_PARTS,
            "browsers": BROWSER_OPTIONS,
            "winotify": _NotifyState.ok,
            "tray": self._tray is not None,
            "frozen": _FROZEN,
            "app_dir": _APP_DIR,
            "changelog": CHANGELOG,
            "plaintext_cookies": self._find_plaintext_cookie_files(),
            "signin_sites": [{"key": k, "label": v["label"]} for k, v in SIGNIN_SITES.items()],
        }


    def bootstrap(self) -> dict:
        """Everything the page needs to draw itself, in one call."""
        req = self._req or self._compute_requirements()
        first_run = not self._cache.get("first_run_done")
        open_check = first_run or (
            req["overall"] == "error" and req["error_signature"] != self._cache.get("acknowledged_errors")
        )
        return {"state": self.get_state(), "first_run": first_run, "open_check": open_check,
                "poll": self.poll(0, -1, -1)}


    def poll(self, log_after: int = 0, req_rev: int = -1, settings_rev: int = -1) -> dict:
        """Called by the page a few times a second."""
        with self._lock:
            jobs = [j.to_dict() for j in reversed(self._jobs.values())]  # newest first
        with self._log_lock:
            logs = [e for e in self._log_entries if e["seq"] > log_after]
        tasks = {k: {kk: vv for kk, vv in t.items() if kk != "lines"} | {"tail": t["lines"][-12:]}
                 for k, t in self._tasks.items()}
        out = {"jobs": jobs, "logs": logs, "tasks": tasks,
               "req_rev": self._req_rev, "checking": self._checking}
        if req_rev != self._req_rev:
            out["req"] = self._req
        out["settings_rev"] = self._settings_rev
        if settings_rev != self._settings_rev:
            out["settings"] = self._public_settings()
        st = self._signin
        out["signin"] = {k: v for k, v in st.items() if k != "window"} if st else None
        return out


    def browse_folder(self) -> Optional[str]:
        path = self._dialog("folder")
        if path:
            self.set_setting("download_dir", path)
        return path


    def add_url(self, url: str, opts: Optional[dict] = None) -> dict:
        """Queue a link. opts (from Review first) overrides the main-screen choices for this one
        download: quality, audio_only, audio_format, audio_quality, embed_thumbnail, playlist,
        skip (playlist entries to leave out)."""
        url = (url or "").strip()
        err = self._check_url(url)
        if err:
            return {"ok": False, "error": err}
        cb, cp = self._resolve_cookies(url)
        if cp and not os.path.isfile(cp):
            return {"ok": False, "error": f"Cookies file not found: {cp}. Fix it in Settings → Cookies."}
        o = opts or {}
        want_q = o.get("quality") if o.get("quality") in QUALITY_OPTIONS else self._session["quality"]
        quality = self._effective_quality(want_q)
        audio_only = bool(o["audio_only"]) if "audio_only" in o else self._session["audio_only"]
        playlist = bool(o["playlist"]) if "playlist" in o else self._session["playlist"]
        job = DownloadJob(
            url, quality, audio_only, self._settings["download_dir"],
            embed_thumbnail=bool(o["embed_thumbnail"]) if "embed_thumbnail" in o else self._settings["embed_thumbnail"],
            cookies_browser=cb, cookies_path=cp, playlist=playlist,
            audio_format=o.get("audio_format") if o.get("audio_format") in AUDIO_FORMATS else self._settings["audio_format"],
            audio_quality=o.get("audio_quality") if o.get("audio_quality") in AUDIO_QUALITIES else self._settings["audio_quality"],
        )
        job.folder_on = bool(self._settings.get("playlist_folders")) and playlist
        ref = str(o.get("referer") or "")
        job.referer = ref if urlparse(ref).scheme in ("http", "https") else ""
        try:
            job.skip_indexes = {int(i) for i in (o.get("skip") or [])}
        except (TypeError, ValueError):
            job.skip_indexes = set()
        hold = bool(o.get("hold"))
        have = None if playlist else self._lib_find(url)
        if have and self._lib_same(have, audio_only, quality, job.audio_format):
            # already in the folder: say so, point at it, don't download again
            job.state, job.status, job.percent = "done", "Already downloaded", 100.0
            job.already_downloaded, job.final_path, job.title = True, have["path"], have.get("title")
            job.dup_note = "Saved " + datetime.datetime.fromtimestamp(have.get("at") or time.time()).strftime("%d %b")
            with self._lock:
                self._jobs[job.id] = job
            self._log(f"Already downloaded: {url}")
            self._save_queue()
            return {"ok": True, "id": job.id, "duplicate": True}
        if have:     # same video, different resolution or format: allowed, and flagged
            job.dup_note = "Also in your folder as " + _lib_label(have)
        if hold:
            job.state, job.status = "held", "On hold"
            if o.get("title"):
                job.title, job.hold_ready = str(o["title"])[:300], True
            with self._lock:
                self._jobs[job.id] = job
            self._log(f"On hold: {url}")
            self._save_queue()
            if not job.playlist:
                threading.Thread(target=self._hold_fetch, args=(job,), daemon=True).start()
            return {"ok": True, "id": job.id, "held": True, "subs_intro": False}
        with self._lock:
            self._jobs[job.id] = job
        self._job_queue.put(job)
        tag = "Audio" if job.audio_only else ("Playlist" if job.playlist else quality)
        self._log(f"Queued: {url} [{tag}]")
        if self._settings["log_show_cookies"]:
            if cp:
                matched = next((p["name"] for p in self._settings["cookie_profiles"]
                                if p.get("path") == cp), None)
                self._log(f"Cookies: profile '{matched}'" if matched else "Cookies: fallback file")
            elif cb:
                self._log(f"Cookies: browser ({cb})")
        self._save_queue()
        intro = (not job.audio_only) and not self._cache.get("subs_intro_seen")
        return {"ok": True, "id": job.id, "subs_intro": bool(intro)}


    def job_action(self, job_id: int, action: str) -> dict:
        with self._lock:
            job = self._jobs.get(int(job_id))
        if not job:
            return {"ok": False, "error": "No such job"}
        if action == "cancel":
            self._cancel_job(job)
        elif action == "pause":
            self._pause_job(job)
        elif action == "resume":
            self._resume_job(job)
        elif action == "retry":
            self._retry_job(job)
        elif action == "remove":
            if job.state not in TERMINAL_STATES:
                self._cancel_job(job)
            with self._lock:
                self._jobs.pop(job.id, None)
            self._last_progress_log.pop(job.id, None)
            if job.playlist and job.state != "done":
                _remove_archive(job)   # dropping a half-done playlist forgets its progress too
            self._save_queue()
        elif action == "open":
            return self._open_folder(job)
        elif action == "copy_url":
            return {"ok": _write_clipboard_text(job.url)}
        elif action == "start":
            return self.hold_start(job.id)
        else:
            return {"ok": False, "error": f"Unknown action {action}"}
        return {"ok": True}


    def pause_all(self) -> dict:
        with self._lock:
            jobs = list(self._jobs.values())
        for job in jobs:
            if job.state == "downloading":
                self._pause_job(job)
            elif job.state == "queued":
                job.pause_requested = True
                job.state, job.status = "paused", "Paused"
        self._log("Paused all")
        self._save_queue()
        return {"ok": True}


    def resume_all(self) -> dict:
        with self._lock:
            jobs = [j for j in self._jobs.values() if j.state == "paused"]
        for job in reversed(jobs):  # oldest first
            self._resume_job(job)
        return {"ok": True}


    def clear_finished(self) -> dict:
        with self._lock:
            for jid in [j.id for j in self._jobs.values() if j.state in ("done", "cancelled")]:
                self._jobs.pop(jid, None)
        self._save_queue()
        return {"ok": True}


    def _background_startup(self) -> None:
        """Slow, non-urgent startup work, after the window is already usable."""
        try:
            import yt_dlp  # noqa: F401  (warm the import so the first "Fetching info" is quicker)
        except Exception:
            pass
        if self._update_due():
            self.check_update(manual=False)
        if self._ytdlp_latest_due():
            self._checking = True
            try:
                self._latest_ytdlp()
            finally:
                self._checking = False
            self._compute_requirements()


    def _dialog(self, kind: str, file_types: tuple = ()) -> Optional[str]:
        if not self._window:
            return None
        import webview
        fd = getattr(webview, "FileDialog", None)
        if kind == "folder":
            dtype = fd.FOLDER if fd else webview.FOLDER_DIALOG
            res = self._window.create_file_dialog(dtype)
        else:
            dtype = fd.OPEN if fd else webview.OPEN_DIALOG
            res = self._window.create_file_dialog(dtype, file_types=file_types)
        if not res:
            return None
        return res[0] if isinstance(res, (list, tuple)) else res


    @staticmethod
    def _terminate_process(job: DownloadJob) -> None:
        with job.procs_lock:
            procs = list(job.procs)
        if job.process:
            procs.append(job.process)
        for pr in procs:
            if pr.poll() is None:
                _kill_tree(pr)


    def _cancel_job(self, job: DownloadJob) -> None:
        if job.state in TERMINAL_STATES:
            return
        job.cancel_requested = True
        self._terminate_process(job)
        if job.state in ("queued", "resolving", "paused", "held"):
            job.state, job.status = "cancelled", "Cancelled"
            self._job_log(job, "Cancelled")
            self._save_queue()


    def _pause_job(self, job: DownloadJob) -> None:
        if job.state == "downloading":
            job.pause_requested = True
            self._terminate_process(job)


    def _resume_job(self, job: DownloadJob) -> None:
        if job.state == "paused" and not job.cancel_requested:
            job.pause_requested = False
            job.state, job.status = "queued", "Queued"
            self._job_log(job, "Resuming...")
            self._job_queue.put(job)


    def _retry_job(self, job: DownloadJob) -> None:
        if job.state not in ("error", "cancelled"):
            return
        job.state, job.status = "queued", "Queued"
        job.reset_progress()
        job.cancel_requested = job.pause_requested = False
        job.destinations = []
        job.already_downloaded = False
        job.playlist_current = 0   # items + archive are kept: a retry only fetches what is missing
        job.reset_items_for_retry()
        job.hint_label = job.hint_text = job.err_text = ""
        job.hint_cookies = False
        # Re-resolve cookies so profile changes take effect between attempts
        job.cookies_browser, job.cookies_path = self._resolve_cookies(job.url)
        self._last_progress_log.pop(job.id, None)
        self._job_log(job, f"Retrying: {job.title or job.url}")
        self._job_queue.put(job)


    def _open_folder(self, job: DownloadJob) -> dict:
        try:
            if job.final_path and os.path.exists(job.final_path):
                _reveal_path(job.final_path)
            else:
                _reveal_path(job.save_dir if os.path.isdir(job.save_dir) else job.out_dir)
            return {"ok": True}
        except Exception as e:
            return {"ok": False, "error": str(e)}


    @staticmethod
    def _cleanup_partial_files(job: DownloadJob) -> None:
        # In a playlist only the item in flight may be removed: earlier items are finished files
        dests = job._cur_dests if job.playlist else job.destinations
        for path in {p for d in dests for p in (d, d + ".part", d + ".ytdl")}:
            try:
                if os.path.exists(path):
                    os.remove(path)
            except Exception:
                pass


    def _worker(self) -> None:
        while True:
            job = self._job_queue.get()
            try:
                if job.state == "queued" and job.id in self._jobs:
                    _keep_awake(True)
                    try:
                        self._run_job(job)
                    finally:
                        _keep_awake(False)
                    self._save_queue()
            except Exception as e:
                job.state, job.status = "error", "Error"
                self._job_log(job, f"Internal error: {e}")
            self._job_queue.task_done()


    def _run_job(self, job: DownloadJob) -> None:
        log_states = self._settings["log_show_states"]
        if job.title is None:
            job.state, job.status = "resolving", "Fetching info"
            if log_states:
                self._job_log(job, "→ resolving")
            self._job_log(job, f"Fetching info for {job.url}")
            title = job.url
            try:
                import yt_dlp
                opts: dict = {"quiet": True, "no_warnings": True,
                              "noplaylist": not job.playlist, "skip_download": True,
                              "extract_flat": "in_playlist" if job.playlist else False}
                want_h = 0 if (job.audio_only or job.playlist) else quality_height(job.quality)
                if not job.playlist and not job.audio_only:
                    # Run the real format selection now, so a missing quality shows up here
                    opts["format"] = format_for_quality(job.quality, False)
                    if want_h:
                        opts["format_sort"] = [f"res:{want_h}"]
                if _is_twitter_url(job.url):
                    opts["extractor_args"] = {"twitter": {"api": ["legacy"]}}
                if job.cookies_path and not job.cookies_path.endswith(".bin"):
                    opts["cookiefile"] = job.cookies_path
                with yt_dlp.YoutubeDL(opts) as probe:
                    info      = probe.extract_info(job.url, download=False) or {}
                    raw_title = (info.get("title") or "").strip()
                    uploader  = (info.get("uploader") or info.get("uploader_id") or "").strip()
                    caption   = (info.get("description") or raw_title).strip()
                    if job.playlist:
                        entries = [e for e in (info.get("entries") or [])][:2000]
                        for i, e in enumerate(entries, 1):
                            it = job.items.setdefault(i, {"s": "pending", "t": None})
                            if not it["t"]:
                                it["t"] = ((e or {}).get("title") or "").strip() or None
                            url_i = _entry_url(e)
                            if url_i:
                                job.item_urls[i] = url_i
                        if entries:
                            job.playlist_total = len(entries)
                        job.apply_skips()
                        if job.folder_on and not job.sub:
                            job.sub = _safe_dirname(raw_title)
                    elif want_h:
                        got = min(info.get("width") or 0, info.get("height") or 0)
                        # 21:9 videos are a little shorter than their name (804 for "1080p"), so
                        # only call it a fallback when the gap is real
                        if got and (got > want_h or got < want_h * 0.7):
                            self._job_log(job, f"⚠ {want_h}p isn't available for this video: "
                                               f"using the closest one, {got}p")
                            job.quality = f"{got}p"
                    if raw_title:
                        title = f"[{uploader}] - {raw_title}" if uploader else raw_title
                    elif uploader or caption:
                        title = f"[{uploader}] - {caption}" if uploader and caption else (uploader or caption)
            except Exception as e:
                self._job_log(job, f"Could not resolve title: {e}")
            job.title = title
            self._job_log(job, f"Resolved title: {title}")

        if job.cancel_requested:
            job.state, job.status = "cancelled", "Cancelled"
            self._job_log(job, "Cancelled before starting")
            return
        if job.pause_requested:
            job.state, job.status = "paused", "Paused"
            return

        job.state, job.status = "downloading", "Starting"
        job.hint_label = job.hint_text = job.err_text = ""
        job.hint_cookies = False
        if log_states:
            self._job_log(job, "→ downloading")
        os.makedirs(job.save_dir, exist_ok=True)
        if job.playlist:
            os.makedirs(ARCHIVE_DIR, exist_ok=True)
            saved = job.item_counts()["done"]
            if saved:
                self._job_log(job, f"Resuming playlist: {saved} item(s) already saved will be skipped")

        if job.cookies_browser and _browser_running(job.cookies_browser):
            b = job.cookies_browser.capitalize()
            self._job_log(job, f"⚠ {b} is open: its cookie DB may be locked. "
                               f"Close {b} before retrying, or use Sign in instead.")

        orig_cookies_path = job.cookies_path
        temp_cookies: Optional[str] = None
        if job.cookies_path and job.cookies_path.endswith(".bin"):
            try:
                temp_cookies = self._decrypt_cookies_to_temp(job.cookies_path)
                job.cookies_path = temp_cookies
            except Exception as exc:
                self._job_log(job, f"⚠ Could not decrypt cookies: {exc}")
                job.cookies_path = ""

        try:
            if job.playlist and job.item_urls:
                self._run_playlist_pool(job)
                return
            try:
                cmd = build_command(job, verbose=self._settings["log_ytdlp_verbose"],
                                    ffmpeg_location=self._settings.get("ffmpeg_location", ""),
                                    extra_args=self._js_runtime()["args"] + self._sub_args(job))
                if self._settings["log_show_command"]:
                    shown = [("<cookies file>" if i > 0 and cmd[i - 1] == "--cookies" else c)
                             for i, c in enumerate(cmd[2:], start=2)]
                    self._job_log(job, f"cmd: {' '.join(shown)}")
                process = subprocess.Popen(
                    cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                    text=True, encoding="utf-8", errors="replace", bufsize=1,
                    creationflags=_NO_WINDOW,
                    env=dict(os.environ, PYTHONIOENCODING="utf-8"),
                )
            except Exception as e:
                job.state, job.status = "error", "Error"
                self._job_log(job, f"Failed to start download: {e}")
                return

            job.process = process
            self._read_output(job, process)
            process.wait()
            job.process = None
            self._last_progress_log.pop(job.id, None)
            job.speed = job.eta = ""
            if job.playlist:
                job.end_item(final=True, rc=process.returncode)

            if job.cancel_requested:
                self._cleanup_partial_files(job)
                job.state, job.status = "cancelled", "Cancelled"
                self._job_log(job, "Cancelled, partial file removed")
            elif job.pause_requested:
                job.state, job.status = "paused", "Paused"
                self._job_log(job, "Paused")
            elif process.returncode == 0:
                job.state = "done"
                job.percent = 100.0
                if job.playlist:
                    for it in job.items.values():
                        it["s"] = "done"
                    _remove_archive(job)   # finished: a later re-add downloads fresh
                job.final_path = _find_output_file(job._merge_output, job.destinations,
                                                   job.save_dir, job.quality)
                if job._yk_file and os.path.exists(job._yk_file):
                    job.final_path = job._yk_file
                if not job.playlist and not job.already_downloaded and job.final_path:
                    self._lib_record(job.url, job.final_path, job._yk_height, job._yk_ext or os.path.splitext(job.final_path)[1][1:],
                                     job.audio_only, job.audio_format, job.title)
                if job.already_downloaded:
                    job.status = "Already downloaded"
                else:
                    job.status = "Done"
                    if job.final_path:
                        try:
                            job.final_size = _fmt_size(os.path.getsize(job.final_path))
                        except OSError:
                            pass
                self._job_log(job, f"Done: {job.title}")
                if not job.already_downloaded:
                    self._notify("Download complete", job.title or job.url)
            else:
                job.state = "error"
                job.status = job.hint_label or "Error"
                self._job_log(job, f"Exited with code {process.returncode}")
                if job.playlist and job.items:
                    c = job.item_counts()
                    left = len(job.items) - c["done"]
                    note = (f"{c['done']} of {len(job.items)} saved"
                            + (f", {c['failed']} failed" if c["failed"] else "")
                            + f". Retry only fetches the remaining {left}.")
                    job.hint_text = f"{job.hint_text} {note}".strip()
                    self._job_log(job, note)
                if job.hint_label == "ffmpeg missing":
                    self._cache_update(tools={})  # forget the saved "ffmpeg works" result
                    self._compute_requirements()
                if job.hint_cookies:
                    self._maybe_auto_refresh(job)
                if job.hint_label == "Solver missing":
                    self._compute_requirements()
        finally:
            if temp_cookies:
                job.cookies_path = orig_cookies_path
                try:
                    os.remove(temp_cookies)
                except Exception:
                    pass


    def _read_output(self, job: DownloadJob, process: subprocess.Popen) -> None:
        last_logged = self._last_progress_log.get(job.id, -10)
        job._merge_output = None
        job._yk_file, job._yk_height, job._yk_ext = None, 0, ""
        job._two, job._stage, job._vp, job._ap, job._vb, job._ab, job._merge_t0 = False, "", 0.0, 0.0, 0.0, 0.0, 0.0
        for line in process.stdout:
            line = line.rstrip("\n")
            if not line:
                continue

            fp = _FILE_PRINT_RE.match(line)
            if fp:
                job._yk_file, job._yk_height, job._yk_ext = _parse_ykfile(line)
                continue

            pm = PLAYLIST_RE.search(line)
            if pm:
                job.playlist_current, job.playlist_total = int(pm.group(1)), int(pm.group(2))
                job.begin_item(job.playlist_current)
                job.reset_progress()
                last_logged = -10
                job.status = f"Item {job.playlist_current}/{job.playlist_total}"
                self._job_log(job, line.strip())
                continue

            fm = FORMATS_RE.search(line)
            if fm and not job.playlist and not job.audio_only:
                job._two = "+" in fm.group(1)
                job._stage = "video" if job._two else ""
                job._vp = job._ap = job._vb = job._ab = 0.0

            m = PERCENT_RE.search(line)
            if m:
                job.percent = float(m.group(1))
                sz, sm = SIZE_RE.search(line), SPEED_RE.search(line)
                if job._two and not job.playlist:
                    audio = len(job.destinations) >= 2
                    if audio:
                        job._vp, job._ap, job._stage = 100.0, job.percent, "audio"
                        if sz:
                            job._ab = _size_to_bytes(sz.group(1))
                    else:
                        job._vp, job._stage = job.percent, "video"
                        if sz:
                            job._vb = _size_to_bytes(sz.group(1))
                if sz:
                    job.size = _to_si(sz.group(1))
                if sm:
                    job.speed, job.eta = _to_si(sm.group(1)), sm.group(2)
                if job.status in ("Starting", "Queued") or job.status.startswith("Item "):
                    job.status = "Downloading"
                if job.percent - last_logged >= 10 or job.percent >= 99.9:
                    last_logged = job.percent
                    self._last_progress_log[job.id] = job.percent
                    self._job_log(job, line.strip())
                continue

            self._job_log(job, line.strip())
            if line.startswith("ERROR") and not job.playlist:
                job.err_text = line.strip()[:300]
            if job.playlist and job._cur_item:
                if line.startswith("ERROR"):
                    job._cur_error = True
                elif "already been recorded in the archive" in line or "has already been downloaded" in line:
                    job._cur_skip = True
            if not job.hint_label:
                for pat, label, msg, cookies in _ERROR_HINTS:
                    if pat.search(line):
                        job.hint_label, job.hint_cookies = label, cookies
                        job.hint_text = msg(job) if callable(msg) else msg
                        self._job_log(job, f"⚠ {job.hint_text}")
                        break
            dm = DEST_RE.search(line)
            if dm:
                dest = dm.group(1).strip().strip('"')
                job.destinations.append(dest)
                job._cur_dests.append(dest)
                it = job.items.get(job._cur_item) if job.playlist else None
                if it is not None and not it["t"]:
                    it["t"] = _title_from_dest(dest) or None
                if job.quality == "Best" and len(job.destinations) == 1:
                    qm = QUALITY_RE.search(os.path.basename(dest))
                    if qm:
                        job.quality = qm.group(1)
                if len(job.destinations) == 2 and not job.playlist:
                    job.status = "Downloading audio"
                    job.reset_progress()
                elif len(job.destinations) == 1 and not job.playlist:
                    job.status = "Downloading"
            if "has already been downloaded" in line:
                job.already_downloaded = True
            if line.startswith(("[Merger]", "[ExtractAudio]")):
                job._cur_merged = True
                job.status = "Processing"
                if job._two and line.startswith("[Merger]"):
                    job._vp = job._ap = 100.0
                    job._stage, job._merge_t0 = "merge", time.time()
                mm = MERGER_RE.search(line)
                if mm:
                    job._merge_output = mm.group(1).strip()


def main() -> None:
    webview = _bootstrap_webview()
    ui_path = _resource_path("yanky_ui.html")
    if not os.path.isfile(ui_path):
        _msgbox(f"yanky_ui.html is missing.\n\nIt must sit next to yanky_web.py:\n{_APP_DIR}",
                "Yanky can't start")
        raise SystemExit(1)

    _set_app_id()
    api = Api()
    geom = dict(width=1180, height=760)
    geom.update(_load_window_state())
    window = webview.create_window(
        "Yanky", url=ui_path, js_api=api,
        min_size=(380, 560), background_color="#141519", **geom,
    )
    _WindowStateSaver(window)
    api._attach_window(window)
    _icon_later("Yanky")
    api._setup_tray()
    if api._tray:
        api._compute_requirements()  # the tray row was checked before the tray existed
    # Not private: the sign-in windows keep their session in webdata\ so cookies
    # can be refreshed later without logging in again.
    start_args = dict(debug="--debug" in sys.argv, private_mode=False,
                      storage_path=os.path.join(_APP_DIR, "webdata"))
    # Window icon. Windows: never pass icon= to pywebview. It loads the file with .NET's
    # System.Drawing.Icon with no error handling, and if that throws, the main window never
    # opens (the v1.2.0 "only the tray shows up" bug). _icon_later() sets it with Win32 instead.
    # Linux (GTK/Qt) takes a PNG.
    import inspect
    if (os.name != "nt" and "icon" in inspect.signature(webview.start).parameters
            and _is_usable_icon(ICON_PNG)):
        start_args["icon"] = ICON_PNG
    webview.start(**start_args)
    api._shutdown()


if __name__ == "__main__":
    if os.name == "nt" and not _FROZEN and "--console" not in sys.argv:
        _pythonw = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
        if os.path.isfile(_pythonw) and "pythonw" not in sys.executable.lower():
            subprocess.Popen([_pythonw, os.path.abspath(__file__)] + sys.argv[1:])
            raise SystemExit(0)

    _mutex = None
    if os.name == "nt":
        _mutex = ctypes.windll.kernel32.CreateMutexW(None, True, "Global\\Yanky_SingleInstance")
        if ctypes.windll.kernel32.GetLastError() == 183:
            _msgbox("Yanky is already running.")
            raise SystemExit(0)
    try:
        main()
    except SystemExit:
        raise
    except Exception:
        import traceback
        err = traceback.format_exc()
        try:
            with open(os.path.join(_APP_DIR, "error.log"), "w", encoding="utf-8") as f:
                f.write(err)
        except Exception:
            pass
        _msgbox(err, "Yanky crashed")
    finally:
        if _mutex is not None:
            ctypes.windll.kernel32.CloseHandle(_mutex)
