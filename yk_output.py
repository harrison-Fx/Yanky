"""Reading yt-dlp's output, one line at a time, and turning it into job progress.

OutputParser has no threads or processes in it: give it lines, and it updates the job. That keeps the part of
Yanky that breaks most often (yt-dlp changes its wording) testable with plain strings."""

import os
import time
from typing import Callable

from yk_base import (
    DEST_RE, FORMATS_RE, MERGER_RE, PERCENT_RE, PLAYLIST_RE, QUALITY_RE, SIZE_RE, SPEED_RE,
    _FILE_PRINT_RE, _parse_ykfile, _ykfile_thumb, _size_to_bytes, _to_si,
)
from yk_jobs import _ERROR_HINTS, DownloadJob, _title_from_dest


class OutputParser:
    def __init__(self, job: DownloadJob, log: Callable[[DownloadJob, str], None],
                 last_logged: float = -10, remember: Callable[[float], None] = lambda p: None):
        self.job = job
        self._log = log                  # log(job, text): write a line to the job's log
        self._remember = remember        # remember(percent): the last progress % that was logged
        self._last_logged = last_logged
        job._merge_output = None
        job._yk_file, job._yk_height, job._yk_ext, job._yk_thumb = None, 0, "", ""
        job._two, job._stage, job._vp, job._ap, job._vb, job._ab, job._merge_t0 = False, "", 0.0, 0.0, 0.0, 0.0, 0.0

    def feed(self, line: str) -> None:
        job = self.job
        line = line.rstrip("\n")
        if not line:
            return

        fp = _FILE_PRINT_RE.match(line)
        if fp:
            job._yk_file, job._yk_height, job._yk_ext = _parse_ykfile(line)
            job._yk_thumb = _ykfile_thumb(line)
            return

        pm = PLAYLIST_RE.search(line)
        if pm:
            job.playlist_current, job.playlist_total = int(pm.group(1)), int(pm.group(2))
            job.begin_item(job.playlist_current)
            job.reset_progress()
            self._last_logged = -10
            job.status = f"Item {job.playlist_current}/{job.playlist_total}"
            self._log(job, line.strip())
            return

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
            if job.percent - self._last_logged >= 10 or job.percent >= 99.9:
                self._last_logged = job.percent
                self._remember(job.percent)
                self._log(job, line.strip())
            return

        self._log(job, line.strip())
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
                    self._log(job, f"⚠ {job.hint_text}")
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


__all__ = ["OutputParser"]
