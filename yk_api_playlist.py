"""Playlists: the worker pool and per-item handling"""

import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from typing import Optional
from yk_base import (
    AUDIO_AUTO_KBPS,
    DEST_RE,
    MERGER_RE,
    PERCENT_RE,
    PLAYLIST_WORKERS_MAX,
    SPEED_RE,
    _FILE_PRINT_RE,
    _FMT_PRINT_RE,
    _INTERMEDIATE_FILE_RE,
    _NO_WINDOW,
    _fmt_eta,
    _fmt_size,
    _fmt_speed,
    _parse_ykfile,
    _ykfile_thumb,
    _speed_to_bps,
    classify_error,
)
from yk_winutil import (_kill_tree, _reveal_path, _write_clipboard_text)
from yk_jobs import (
    DownloadJob,
    _ERROR_HINTS,
    _Pool,
    _title_from_dest,
    build_command,
    quality_height,
)


class PlaylistMixin:
    """Playlists: the worker pool and per-item handling."""

    RATE_COOLDOWN = 120        # seconds after a 429; doubles each time


    BACKOFF = (5, 15, 45)      # waits between tries of one item (so 4 tries)


    STAGGER = 1.5              # seconds between the first requests of each worker


    NET_POLL = 5.0             # how often to look for the connection while it is down


    NET_WAIT_MAX = 900         # give up waiting for the connection after 15 minutes


    MAX_TRIPS = 4              # cool-downs before the playlist is stopped


    @staticmethod
    def _net_ok() -> bool:
        """True when the internet is reachable (plain TCP connect, nothing is sent)."""
        import socket
        for host in (("1.1.1.1", 443), ("8.8.8.8", 443)):
            try:
                socket.create_connection(host, timeout=3).close()
                return True
            except OSError:
                continue
        return False


    def _stopping(self, job: DownloadJob, pool: _Pool) -> bool:
        return job.cancel_requested or job.pause_requested or bool(pool.stop_reason)


    def _nap(self, job: DownloadJob, pool: _Pool, seconds: float) -> None:
        end = time.time() + seconds
        while time.time() < end and not self._stopping(job, pool):
            time.sleep(min(0.25, max(0.0, end - time.time())))


    def _pool_cookies(self, job: DownloadJob, n: int) -> tuple[list[str], bool, list[str]]:
        """A private cookie file per worker (yt-dlp rewrites the file it is given, so sharing
        one between processes would corrupt it). Browser cookies are read once, up front.
        Returns (paths, forced_single, temp_files_to_delete)."""
        made: list[str] = []
        src = job.cookies_path if job.cookies_path and os.path.isfile(job.cookies_path) else ""
        if not src and job.cookies_browser:
            try:
                from yt_dlp.cookies import extract_cookies_from_browser
                jar = extract_cookies_from_browser(job.cookies_browser.lower())
                fd, src = tempfile.mkstemp(suffix=".txt", prefix="yanky_ck_")
                os.close(fd)
                made.append(src)
                jar.save(src, ignore_discard=True, ignore_expires=True)
            except Exception as e:
                self._job_log(job, f"⚠ Couldn't read {job.cookies_browser.capitalize()} cookies once up "
                                   f"front ({e}). Downloading one item at a time instead.")
                return ([""] * n, True, made)
        if not src:
            return ([""] * n, False, made)
        paths = []
        for _ in range(n):
            fd, dst = tempfile.mkstemp(suffix=".txt", prefix="yanky_ck_")
            os.close(fd)
            shutil.copyfile(src, dst)
            made.append(dst)
            paths.append(dst)
        return (paths, False, made)


    def _pool_progress(self, job: DownloadJob, pool: _Pool) -> None:
        c = job.item_counts()
        total = (job.playlist_total or len(job.items)) - c["skipped"]
        job.playlist_current = c["done"]
        job.percent = job.overall_percent()
        bps = sum(it.get("sp", 0.0) for it in job.items.values() if it["s"] == "active")
        job.speed = _fmt_speed(bps) if bps else ""
        left = c["pending"] + c["active"]
        job.eta = ""
        if len(pool.durations) >= 2 and left:
            avg = sum(pool.durations) / len(pool.durations)
            job.eta = _fmt_eta(left * avg / max(1, min(pool.allowed, left)))
        if not pool.offline and job.state == "downloading":
            job.status = (f"{c['done']} of {total} saved"
                          + (f" · {c['active']} downloading" if c["active"] else "")
                          + (f" · {c['failed']} failed" if c["failed"] else ""))


    def _run_playlist_pool(self, job: DownloadJob) -> None:
        total = job.playlist_total or len(job.items)
        for i, it in job.items.items():
            if it["s"] != "done" and i not in job.item_urls:
                it["s"], it["e"] = "failed", "No link for this entry"
        for it in job.items.values():
            if it["s"] == "paused":      # resuming the playlist resumes items paused one by one
                it["s"] = "pending"
        todo = [i for i in sorted(job.items) if job.items[i]["s"] in ("pending", "active") and i in job.item_urls]
        for i in todo:
            job.items[i]["s"] = "pending"
        want = max(1, min(PLAYLIST_WORKERS_MAX, int(self._settings.get("playlist_workers", 3) or 1)))
        want = max(1, min(want, len(todo))) if todo else 1
        paths, single, made = self._pool_cookies(job, want if todo else 1)
        if single:
            want, paths = 1, [None]
        pool = _Pool(todo, want)
        job._pool = pool
        job.pool_note = ""
        pad = max(2, len(str(total)))
        if todo:
            self._job_log(job, f"Downloading {len(todo)} item(s), {want} at a time"
                               f" ({total - len(todo)} already saved)")
        try:
            threads = []
            for w in range(want):
                t = threading.Thread(target=self._pool_worker, args=(job, pool, w, pad, paths[w]), daemon=True)
                t.start()
                threads.append(t)
            for t in threads:
                t.join()
        finally:
            for f in made:
                try:
                    os.remove(f)
                except OSError:
                    pass
        job.speed = job.eta = ""
        job.process = None
        c = job.item_counts()
        job.percent = job.overall_percent()
        if job.cancel_requested:
            job.state, job.status = "cancelled", "Cancelled"
            self._job_log(job, "Cancelled, partial files of the running items removed")
        elif job.pause_requested:
            job.state, job.status = "paused", "Paused"
            self._job_log(job, "Paused")
        elif c["paused"] and not c["failed"] and not pool.stop_reason:
            job.state, job.status = "paused", f"{c['paused']} item(s) paused"
            self._job_log(job, job.status)
        elif job.items and c["done"] + c["skipped"] == len(job.items):
            job.state, job.percent = "done", 100.0
            job.status = "Done" + (f" · {c['skipped']} skipped" if c["skipped"] else "")
            job.final_path = job.last_file
            job.final_size = _fmt_size(job.bytes_done) if job.bytes_done else ""
            self._job_log(job, f"Done: {job.title} ({c['done']} items)")
            self._notify("Download complete", job.title or job.url)
        else:
            job.state = "error"
            left = len(job.items) - c["done"] - c["skipped"]
            if pool.stop_kind == "auth":
                job.hint_label, job.hint_cookies = "Sign-in needed", True
                job.hint_text = ("The site asked these items to sign in. Sign in (Settings → Cookies), "
                                 "then retry.")
            elif pool.stop_kind == "tool":
                for pat, hl, msg, ck in _ERROR_HINTS:
                    if pat.search(pool.stop_reason):
                        job.hint_label, job.hint_cookies = hl, ck
                        job.hint_text = msg(job) if callable(msg) else msg
                        break
            elif pool.stop_kind == "rate":
                job.hint_label = "Rate limited"
            elif pool.stop_kind == "net":
                job.hint_label = "Connection lost"
            job.status = job.hint_label or f"{c['failed']} failed"
            job.final_path = job.last_file
            note = (f"{c['done']} of {len(job.items)} saved"
                    + (f", {c['failed']} failed" if c["failed"] else "")
                    + (f". {pool.stop_reason}" if pool.stop_reason else "")
                    + f". Retry only fetches the remaining {left}.")
            job.hint_text = f"{job.hint_text} {note}".strip() if job.hint_text else note
            self._job_log(job, note)
            if pool.stop_kind == "tool":
                self._compute_requirements()
            if pool.stop_kind == "auth":
                self._maybe_auto_refresh(job)
        self._save_queue()


    def _pool_take(self, job: DownloadJob, pool: _Pool, wid: int) -> Optional[int]:
        while True:
            if self._stopping(job, pool):
                return None
            with pool.lock:
                if not pool.todo:
                    return None
                if wid < pool.allowed and time.time() >= pool.cool_until:
                    return pool.todo.popleft()
            time.sleep(0.25)


    def _pool_worker(self, job: DownloadJob, pool: _Pool, wid: int, pad: int, cookie_path) -> None:
        self._nap(job, pool, wid * self.STAGGER)
        while True:
            idx = self._pool_take(job, pool, wid)
            if idx is None:
                return
            try:
                self._run_item(job, pool, idx, pad, cookie_path)
            except Exception as e:   # one bad item must never take the pool down
                it = job.items[idx]
                it["s"], it["e"] = "failed", f"Internal error: {e}"
                self._job_log(job, f"✕ item {idx}: internal error {e}")
            self._pool_progress(job, pool)
            self._save_queue_soon()


    def _item_attempt(self, job: DownloadJob, pool: _Pool, idx: int, pad: int, cookie_path) -> dict:
        """One yt-dlp run for one item. Returns what happened."""
        it = job.items[idx]
        res = {"rc": None, "errors": [], "dests": [], "merge": None, "fmt": None, "started": False}
        cmd = build_command(job, verbose=self._settings["log_ytdlp_verbose"],
                            ffmpeg_location=self._settings.get("ffmpeg_location", ""),
                            extra_args=self._js_runtime()["args"] + self._sub_args(job)
                            + self._net_args(share=max(1, int(self._settings.get("playlist_workers") or 1))), item=(idx, pad),
                            item_url=job.item_urls[idx], cookies_path=cookie_path)
        if it.get("force"):
            cmd.insert(cmd.index("--newline"), "--force-overwrites")
        try:
            proc = subprocess.Popen(
                cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8",
                errors="replace", bufsize=1, creationflags=_NO_WINDOW,
                env=dict(os.environ, PYTHONIOENCODING="utf-8"))
        except Exception as e:
            res["errors"].append(f"Failed to start: {e}")
            res["rc"] = -1
            return res
        res["started"] = True
        with job.procs_lock:
            job.procs.add(proc)
        pool.active[idx] = proc
        try:
            for line in proc.stdout:
                line = line.rstrip("\n")
                if not line:
                    continue
                m = PERCENT_RE.search(line)
                if m:
                    it["p"] = float(m.group(1))
                    sm = SPEED_RE.search(line)
                    it["sp"] = _speed_to_bps(sm.group(1)) if sm else 0.0
                    self._pool_progress(job, pool)
                    continue
                fm = _FMT_PRINT_RE.match(line)
                if fm:
                    res["fmt"] = fm.groups()
                    continue
                if _FILE_PRINT_RE.match(line):
                    res["file"], res["height"], res["ext"] = _parse_ykfile(line)
                    res["thumb"] = _ykfile_thumb(line)
                    continue
                if self._settings["log_ytdlp_verbose"]:
                    self._job_log(job, f"[{idx}] {line.strip()}")
                if line.startswith("ERROR") or "ERROR:" in line[:40]:
                    res["errors"].append(line.strip())
                dm = DEST_RE.search(line)
                if dm:
                    dest = dm.group(1).strip().strip('"')
                    res["dests"].append(dest)
                    if not it.get("t"):
                        it["t"] = _title_from_dest(dest) or None
                mm = MERGER_RE.search(line)
                if line.startswith(("[Merger]", "[ExtractAudio]")) and mm:
                    res["merge"] = mm.group(1).strip()
            proc.wait()
            res["rc"] = proc.returncode
        finally:
            pool.active.pop(idx, None)
            with job.procs_lock:
                job.procs.discard(proc)
        return res


    @staticmethod
    def _item_file(job: DownloadJob, idx: int, pad: int, res: dict) -> Optional[str]:
        """The finished file of one item: what yt-dlp said, else the newest numbered file."""
        for path in filter(None, [res.get("file"), res.get("merge"), res["dests"][-1] if res["dests"] else None]):
            if os.path.isfile(path) and os.path.getsize(path) > 0:
                return path
        prefix = f"{idx:0{pad}d} - "
        try:
            found = [e.path for e in os.scandir(job.save_dir)
                     if e.name.startswith(prefix) and not _INTERMEDIATE_FILE_RE.search(e.name)
                     and not e.name.endswith((".part", ".ytdl")) and e.stat().st_size > 0]
            if found:
                return max(found, key=os.path.getmtime)
        except OSError:
            pass
        return None


    def _remove_partials(self, res: dict) -> None:
        for path in {p for d in res["dests"] for p in (d, d + ".part", d + ".ytdl")}:
            try:
                if os.path.exists(path):
                    os.remove(path)
            except OSError:
                pass


    def _item_label(self, job: DownloadJob, idx: int) -> str:
        t = job.items[idx].get("t") or "untitled"
        return f"{idx}/{job.playlist_total or len(job.items)} {t[:70]}"


    def _run_item(self, job: DownloadJob, pool: _Pool, idx: int, pad: int, cookie_path) -> None:
        it = job.items[idx]
        started = time.time()
        tries = 0
        net_wait = 0.0
        if it["s"] in ("skipped", "paused", "done"):   # changed by the user after it was picked
            return
        while True:
            if self._stopping(job, pool):
                it["s"], it["p"], it["sp"] = "pending", 0.0, 0.0
                return
            it["s"], it["p"], it["sp"] = "active", 0.0, 0.0
            res = self._item_attempt(job, pool, idx, pad, cookie_path)
            it["sp"] = 0.0

            if job.cancel_requested or job.pause_requested:   # paused / cancelled mid-item
                if job.cancel_requested:
                    self._remove_partials(res)
                it["s"], it["p"] = "pending", 0.0
                return

            path = self._item_file(job, idx, pad, res) if res["rc"] == 0 else None
            ctl = it.pop("ctl", None)
            if ctl and not path:                     # the user paused / skipped just this item
                if ctl == "skip":
                    self._remove_partials(res)
                it["s"], it["sp"] = ("skipped", 0.0) if ctl == "skip" else ("paused", 0.0)
                if ctl == "skip":
                    it["p"] = 0.0
                return
            if res["rc"] == 0 and path:
                it["s"], it["p"] = "done", 100.0
                it.pop("e", None)
                it.pop("force", None)
                it["f"] = path
                job.last_file = path
                self._lib_record(job.item_urls.get(idx, ""), path, res.get("height") or 0,
                                 res.get("ext") or os.path.splitext(path)[1][1:], job.audio_only, job.audio_format, it.get("t"),
                                 thumb_url=res.get("thumb") or "", audio_quality=job.audio_quality)
                try:
                    job.bytes_done += os.path.getsize(path)
                except OSError:
                    pass
                self._note_quality(job, it, res)
                pool.durations.append(time.time() - started)
                pool.success()
                done = job.item_counts()["done"]
                if self._settings["log_ytdlp_verbose"] or done % 10 == 0:
                    self._job_log(job, f"✓ {done}/{job.playlist_total or len(job.items)} saved")
                return

            err = " ".join(res["errors"][-3:]) or (
                "The download finished but its file is missing" if res["rc"] == 0 else f"Exited with code {res['rc']}")
            kind = classify_error(err)
            short = err[:160]

            if kind == "rate":
                n = pool.trip(self.RATE_COOLDOWN * (2 ** pool.trips), once=True)
                if n == 0:                              # another worker already raised the alarm
                    self._nap(job, pool, max(0.0, pool.cool_until - time.time()))
                    continue
                self._job_log(job, f"⚠ Rate limited at item {idx}: pausing {int(pool.cool_until - time.time())}s, "
                                   f"then one at a time")
                if n >= self.MAX_TRIPS:
                    pool.stop("rate", "The site keeps rate limiting. Wait a while, then retry")
                    it["s"] = "pending"
                    return
                job.pool_note = "Rate limited: slowed down"
                self._nap(job, pool, max(0.0, pool.cool_until - time.time()))
                continue
            if kind == "tool":
                it["s"], it["e"] = "failed", short
                pool.stop("tool", short)
                self._job_log(job, f"✕ {self._item_label(job, idx)}: {short}")
                return
            if kind == "auth":
                it["s"], it["e"] = "failed", short
                pool.auth_streak += 1
                self._job_log(job, f"✕ {self._item_label(job, idx)}: sign-in/age check")
                if pool.auth_streak >= 3 and not job.item_counts()["done"]:
                    pool.stop("auth", "Sign in to the site, then retry")
                return
            if kind == "permanent":
                it["s"], it["e"] = "failed", short
                self._job_log(job, f"✕ {self._item_label(job, idx)}: {short}")
                return

            # temporary: first make sure it isn't just the connection
            if not self._net_ok():
                if not pool.offline:
                    pool.offline = True
                    job.status = "Waiting for network"
                    self._job_log(job, "⚠ Connection lost: waiting for it to come back")
                start = time.time()
                while not self._net_ok() and not self._stopping(job, pool) \
                        and net_wait + (time.time() - start) < self.NET_WAIT_MAX:
                    self._nap(job, pool, self.NET_POLL)
                net_wait += time.time() - start
                if self._stopping(job, pool):
                    it["s"] = "pending"
                    return
                if self._net_ok():
                    if pool.offline:
                        pool.offline = False
                        self._job_log(job, "Connection is back: continuing")
                    continue          # does not use up a try
                pool.stop("net", "The connection didn't come back")
                it["s"] = "pending"
                return
            tries += 1
            it["n"] = tries
            if tries > len(self.BACKOFF):
                it["s"], it["e"] = "failed", short
                self._job_log(job, f"✕ {self._item_label(job, idx)}: gave up after {tries} tries ({short})")
                pool.temp_streak += 1
                if pool.temp_streak >= 5:
                    n = pool.trip(60 * pool.trips)
                    self._job_log(job, "⚠ Five items in a row failed: slowing down")
                    pool.temp_streak = 0
                    if n >= self.MAX_TRIPS:
                        pool.stop("net", "Too many items keep failing")
                return
            wait = self.BACKOFF[tries - 1]
            self._job_log(job, f"↻ {self._item_label(job, idx)}: try {tries + 1} in {wait}s ({short[:80]})")
            self._nap(job, pool, wait)


    @staticmethod
    def _audio_chip(job: DownloadJob, abr: str, path: str) -> str:
        """Audio chip, mirroring the video rule: nothing when the result is as asked.
        Original: the format it got (it differs from item to item). Converted: only when more
        than 192k was asked for but the source is clearly lower, then 'src 128k'."""
        if job.audio_format == "original":
            return os.path.splitext(path)[1].lstrip(".").lower() if path else ""
        try:
            src = float(abr)
        except (TypeError, ValueError):
            return ""
        asked = AUDIO_AUTO_KBPS if job.audio_quality == "auto" else int(job.audio_quality)
        if asked > 192 and src < asked * 0.9:
            return f"src {src:.0f}k"
        return ""


    def _note_quality(self, job: DownloadJob, it: dict, res: dict) -> None:
        """Remember what was really picked. A chip only exists when it differs from what was asked."""
        fmt = res.get("fmt")
        if not fmt:
            return
        w, h, acodec, abr = fmt
        try:
            got = min(int(w), int(h))
        except (TypeError, ValueError):
            got = 0
        want = 0 if job.audio_only else quality_height(job.quality)
        it["g"] = f"{got}p" if got else ""
        if want and got and (got > want or got < want * 0.7):
            it["q"] = f"{got}p"
        if job.audio_only:
            it["ac"], it["ab"] = acodec, abr
            it["q"] = self._audio_chip(job, abr, it.get("f", ""))


    def item_action(self, job_id: int, idx: int, action: str) -> dict:
        """Per-item buttons of the items overlay. Everything here touches ONE item; the rest of
        the playlist keeps going."""
        with self._lock:
            job = self._jobs.get(int(job_id))
        idx = int(idx)
        it = job.items.get(idx) if job else None
        if not job or it is None:
            return {"ok": False, "error": "No such item"}
        pool = job._pool if job.state == "downloading" else None
        url = job.item_urls.get(idx, "")

        def unqueue() -> None:
            if pool:
                with pool.lock:
                    try:
                        pool.todo.remove(idx)
                    except ValueError:
                        pass

        def enqueue(front: bool = True) -> None:
            for k in ("p", "e", "n", "sp", "ctl"):
                it.pop(k, None)
            it["s"] = "pending"
            if pool and not self._stopping(job, pool):
                with pool.lock:
                    if idx not in pool.todo:
                        (pool.todo.appendleft if front else pool.todo.append)(idx)
            elif job.state in ("error", "paused", "done", "cancelled") and job.item_urls:
                job.cancel_requested = job.pause_requested = False
                job.state, job.status = "queued", "Queued"
                job.hint_label = job.hint_text = ""
                job.hint_cookies = False
                self._job_queue.put(job)

        if action == "copy_url":
            return {"ok": _write_clipboard_text(url)}
        if action == "copy_error":
            return {"ok": _write_clipboard_text(it.get("e", "") or "")}
        if action in ("play", "show"):
            path = it.get("f", "")
            if not path or not os.path.exists(path):
                return {"ok": False, "error": "That file isn't there any more."}
            try:
                if action == "play":
                    if os.name == "nt":
                        os.startfile(path)
                    else:
                        subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", path])
                else:
                    _reveal_path(path)
                return {"ok": True}
            except Exception as e:
                return {"ok": False, "error": str(e)}
        state = it["s"]
        if action == "next" and state == "pending":
            unqueue()
            if pool:
                with pool.lock:
                    pool.todo.appendleft(idx)
        elif action in ("skip", "cancel"):
            if state == "active":
                it["ctl"] = "skip"
                pr = pool.active.get(idx) if pool else None
                if pr and pr.poll() is None:
                    _kill_tree(pr)
            elif state in ("pending", "paused", "failed"):
                unqueue()
                it["s"] = "skipped"
                it.pop("e", None)
        elif action == "pause":
            if state == "active":
                it["ctl"] = "pause"
                pr = pool.active.get(idx) if pool else None
                if pr and pr.poll() is None:
                    _kill_tree(pr)
            elif state == "pending":
                unqueue()
                it["s"] = "paused"
        elif action in ("resume", "retry", "unskip") and state in ("paused", "failed", "skipped", "pending"):
            enqueue()
        elif action == "redownload" and state == "done":
            it["force"] = True
            it.pop("q", None)
            enqueue()
        elif action == "remove":
            if state == "active":
                return {"ok": False, "error": "Cancel it first."}
            unqueue()
            job.items.pop(idx, None)
            job.item_urls.pop(idx, None)
            job.playlist_total = len(job.items)
        else:
            return {"ok": False, "error": f"Can't {action} an item that is {state}."}
        self._pool_progress(job, pool) if pool else None
        self._save_queue_soon()
        return {"ok": True}


    def get_job_items(self, job_id: int) -> dict:
        """Everything the items overlay needs for one playlist: [index, state, title, percent,
        quality chip, error, tries] per item, plus the counts."""
        with self._lock:
            job = self._jobs.get(int(job_id))
        if not job:
            return {"ok": False}
        on = self._archive_enabled()
        rows = []
        for i, it in sorted(job.items.items()):
            kind, vid = self._item_gone(job, i) if on and it["s"] == "failed" else ("", "")
            rows.append([i, it["s"], it.get("t"), round(it.get("p") or 0.0, 1), it.get("q", ""),
                         it.get("e", ""), it.get("n", 0), bool(it.get("f")),
                         kind, self._archive_chip(vid) if vid else None])
        bulk = self._archive_bulk
        return {"ok": True, "items": rows, "counts": job.item_counts(), "total": job.playlist_total,
                "state": job.state, "note": job.pool_note,
                "gone": sum(1 for r in rows if r[8]),
                "bulk": ({k: bulk.get(k) for k in ("total", "done", "cur", "running", "note")}
                         if bulk.get("job") == job.id else None)}
