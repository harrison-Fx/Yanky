"""A download job, the playlist item pool, and building the yt-dlp command."""

import collections
import hashlib
import json
import os
import re
import subprocess
import sys
import threading
import time
from typing import Optional
from yk_base import (
    AUDIO_AUTO_KBPS,
    AUDIO_FORMATS,
    AUDIO_FORMAT_LABELS,
    AUDIO_QUALITIES,
    POLITE_ARGS,
    RELIABILITY_ARGS,
    _APP_DIR,
    _INTERMEDIATE_FILE_RE,
    _fmt_size,
)
from yk_archive import (gone_kind, youtube_id)
from yk_cookies import (SIGNIN_SITES, _canon_domain, _host_of, _registrable, _site_for_domain)


def _entry_url(e: dict) -> str:
    """Link for one flat playlist entry, or '' when yt-dlp didn't give a usable one."""
    e = e or {}
    u = e.get("url") or e.get("webpage_url") or ""
    if u.startswith("http"):
        return u
    if u and str(e.get("ie_key", "")).lower() == "youtube":
        return f"https://www.youtube.com/watch?v={u}"
    return ""


class _Pool:
    """Shared state of one playlist run: what is left, how many may run, and the circuit breaker."""

    def __init__(self, todo: list[int], want: int) -> None:
        self.lock = threading.Lock()
        self.todo = collections.deque(todo)
        self.want = want            # what the user asked for
        self.allowed = want         # what is allowed right now (drops after rate limits)
        self.stop_reason = ""       # set: everyone winds down and the job ends in error
        self.stop_kind = ""
        self.cool_until = 0.0
        self.trips = 0
        self.temp_streak = 0
        self.auth_streak = 0
        self.ok_streak = 0
        self.offline = False
        self.active: dict[int, subprocess.Popen] = {}
        self.durations: list[float] = []

    def stop(self, kind: str, reason: str) -> None:
        with self.lock:
            if not self.stop_reason:
                self.stop_kind, self.stop_reason = kind, reason

    def trip(self, seconds: float, once: bool = False) -> int:
        """Rate limit / run of failures: cool everyone down and go back to one at a time.
        once=True ignores the call while a cool-down is already running (0 = ignored), so several
        workers hitting the same 429 together count as one alarm."""
        with self.lock:
            if once and time.time() < self.cool_until:
                return 0
            self.trips += 1
            self.allowed = 1
            self.cool_until = max(self.cool_until, time.time() + seconds)
            self.ok_streak = 0
            return self.trips

    def success(self) -> None:
        with self.lock:
            self.temp_streak = self.auth_streak = 0
            self.ok_streak += 1
            if self.allowed < self.want and self.ok_streak >= 5:
                self.allowed += 1
                self.ok_streak = 0


_RESERVED_NAMES = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}


def _safe_dirname(name: str, fallback: str = "Playlist", limit: int = 80) -> str:
    """A playlist title made safe to use as a Windows folder name."""
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', " ", str(name or ""))
    name = re.sub(r"\s+", " ", name).strip(" .")
    if len(name) > limit:
        name = name[:limit].rstrip(" .")
    if not name or name.split(".")[0].upper() in _RESERVED_NAMES:
        return fallback
    return name


def _find_output_file(merge_output: Optional[str], destinations: list,
                      out_dir: str, quality: str) -> Optional[str]:
    """Find the real output file on disk (stdout decoding can mangle Unicode names)."""
    last_dest = destinations[-1] if destinations else None
    for path in filter(None, [merge_output, last_dest]):
        if os.path.exists(path):
            return path
    if quality and quality != "Best":
        tag = f"[{quality}]"
        try:
            candidates = [
                e.path for e in os.scandir(out_dir)
                if tag in e.name and not _INTERMEDIATE_FILE_RE.search(e.name)
            ]
            if candidates:
                return max(candidates, key=os.path.getmtime)
        except OSError:
            pass
    return merge_output or last_dest


# (pattern, short status label, hint text, opens cookie settings?)
_ERROR_HINTS = [
    (re.compile(r"challenge solving failed|challenge solver script .* was skipped|"
                r"No supported JavaScript runtime", re.I), "Solver missing",
     "YouTube needs yt-dlp's challenge solver. Open the Requirements check and fix "
     "\"YouTube challenge solver\", then retry.", False),
    (re.compile(r"HTTP Error 400: Bad Request", re.I), "Bad request",
     "YouTube rejected the request (400). This usually means stale cookies: sign in again.", True),
    (re.compile(r"Could not copy .+ cookie database", re.I), "Cookie DB locked",
     lambda job: (f"Cookie DB locked: close {(job.cookies_browser or 'browser').capitalize()} "
                  "and retry, or use Sign in (Settings → Cookies)."), True),
    (re.compile(r"Failed to decrypt with DPAPI", re.I), "Cookie decrypt failed",
     "Chrome/Edge 127+ encrypt cookies with keys yt-dlp can't read. Use Sign in "
     "(Settings → Cookies) instead.", True),
    (re.compile(r"No video could be found in this tweet", re.I), "Login required",
     "No video found: the post may be age-restricted or need login. Sign in to X to fix it.", True),
    (re.compile(r"HTTP Error 403", re.I), "Access denied",
     "Access denied (403): content may be age-restricted, geo-blocked, or need login.", True),
    (re.compile(r"HTTP Error 429", re.I), "Rate limited",
     "Rate limited (429): wait a few minutes before retrying.", False),
    (re.compile(r"HTTP Error 404", re.I), "Not found",
     "Not found (404): the URL may be wrong or the content was deleted.", False),
    (re.compile(r"Sign in to confirm you.re not a bot", re.I), "Bot check",
     "YouTube bot check: sign in to YouTube to get past it.", True),
    (re.compile(r"(This video is|Video) unavailable", re.I), "Unavailable",
     "Video unavailable: may be geo-blocked, deleted, or private.", False),
    (re.compile(r"(Video|Content) is private", re.I), "Private",
     "Private content: you need to be authorised to view it.", True),
    (re.compile(r"ffmpeg.*not found|No such file.*ffmpeg|ffprobe.*not found", re.I), "ffmpeg missing",
     "ffmpeg not found: install it or point Yanky to it in the Requirements check.", False),
    (re.compile(r"Unsupported URL", re.I), "Unsupported URL",
     "This link isn't a video page Yanky can read. Paste the video's own page link, not a home, search or profile page.", False),
    (re.compile(r"HTTP Error 401|rate-limit reached or login required|login required|Log in to|requires? (a )?login", re.I),
     "Login required", "This site wants you signed in to see this. Use Sign in (Settings \u2192 Cookies), then retry.", True),
    (re.compile(r"not available in your country|geo.?restrict|blocked (it )?in your country|HTTP Error 451", re.I),
     "Region blocked", "This isn't available where you are (region restriction). A VPN may be the only way around it.", False),
    (re.compile(r"Unable to extract|ExtractorError.*(report this|bug)|please report this issue", re.I),
     "Site changed", "yt-dlp can't read this site right now, usually because the site changed. Update yt-dlp "
                     "(Settings \u2192 yt-dlp & updates) and retry.", False),
    (re.compile(r"Requested format is not available", re.I), "Quality not offered",
     "This video doesn't offer that quality. Try Best, or pick another quality.", False),
    (re.compile(r"No video formats found|There is no video in this post|No media found|does not contain any video", re.I),
     "No video found", "Nothing downloadable was found at this link. It may be text or images only, or need a sign-in.", True),
    (re.compile(r"DRM|digital rights", re.I), "Protected (DRM)",
     "This video is copy-protected (DRM), so it can't be downloaded.", False),
    (re.compile(r"Premieres in|live event will begin|This live event|is not yet available|Waiting for stream", re.I),
     "Not live yet", "This stream or premiere hasn't started. Try again once it's live.", False),
    (re.compile(r"Unable to download (webpage|JSON)|getaddrinfo|Network is unreachable|Name or service not known|"
                r"Connection (reset|refused|aborted)|timed out", re.I),
     "Connection problem", "Couldn't reach the site. Check your internet connection and retry.", False),
]


def _is_twitter_url(url: str) -> bool:
    """x.com, twitter.com and the fixupx/fxtwitter/vxtwitter mirrors (see DOMAIN_ALIASES)."""
    return _canon_domain(_host_of(url)) == "x.com"


def _safe(fn, *args):
    try:
        return fn(*args)
    except Exception:
        return None


def quality_height(quality: str) -> int:
    """'720p' -> 720; 'Best' / anything else -> 0."""
    m = re.fullmatch(r"(\d{3,4})p", quality or "")
    return int(m.group(1)) if m else 0


def format_for_quality(quality: str, audio_only: bool) -> str:
    # The quality itself is applied with a sort (-S res:N, see build_command), not a filter:
    # a filter such as [height<=720] fails outright when nothing fits, while the sort takes
    # the best format at or below N and, if there is none, the closest one above.
    return "bestaudio/best" if audio_only else "bv*+ba/b"


ARCHIVE_DIR = os.path.join(_APP_DIR, "archives")


def _archive_path(job: "DownloadJob") -> str:
    """yt-dlp --download-archive file for one playlist job (ids of finished items)."""
    key = f"{job.url}|{int(job.audio_only)}|{job.out_dir}".encode("utf-8", "replace")
    return os.path.join(ARCHIVE_DIR, hashlib.sha1(key).hexdigest()[:16] + ".txt")


def _remove_archive(job: "DownloadJob") -> None:
    try:
        os.remove(_archive_path(job))
    except OSError:
        pass


_ITEM_TITLE_RES = [(re.compile(r"(\.f\d+)?\.\w{2,5}$"), ""), (re.compile(r"^\d+ - "), ""),
                   (re.compile(r" \[[^\]]*\]$"), "")]


def _title_from_dest(dest: str) -> str:
    name = os.path.basename(dest.replace("\\", "/"))
    for rx, sub in _ITEM_TITLE_RES:
        name = rx.sub(sub, name)
    return name.strip()


def _ytdlp_base() -> list[str]:
    """How to launch yt-dlp. YANKY_YTDLP_CMD (a JSON list) swaps in a stand-in for the tests."""
    raw = os.environ.get("YANKY_YTDLP_CMD")
    if raw:
        try:
            return [str(x) for x in json.loads(raw)]
        except (ValueError, TypeError):
            pass
    return [sys.executable, "-m", "yt_dlp"]


def _playlist_items_arg(job: "DownloadJob") -> str:
    """'1-3,5,8-10' for yt-dlp --playlist-items, leaving out the entries the user skipped."""
    skipped = {i for i, it in job.items.items() if it["s"] == "skipped"}
    if not skipped or not job.items:
        return ""
    keep = sorted(i for i in job.items if i not in skipped)
    out, start, prev = [], None, None
    for i in keep:
        if start is None:
            start = prev = i
        elif i == prev + 1:
            prev = i
        else:
            out.append(f"{start}-{prev}" if prev > start else str(start))
            start = prev = i
    if start is not None:
        out.append(f"{start}-{prev}" if prev > start else str(start))
    return ",".join(out)


def build_command(job: "DownloadJob", verbose: bool = False, ffmpeg_location: str = "",
                  extra_args: Optional[list[str]] = None, item: Optional[tuple] = None,
                  item_url: Optional[str] = None, cookies_path: Optional[str] = None,
                  name_template: str = "") -> list[str]:
    """item=(index, pad) builds the command for ONE playlist entry (the parallel path):
    numbered by us, no archive, a polite pause between requests and a machine-readable
    line with the format that was really picked. cookies_path overrides the job's cookies."""
    fmt = format_for_quality(job.quality, job.audio_only)
    quality_tag = (
        "audio" if job.audio_only else
        "%(height)sp" if (job.quality == "Best" or item) else
        job.quality
    )
    if item:
        outtmpl = os.path.join(job.save_dir, f"{item[0]:0{item[1]}d} - %(title)s [{quality_tag}].%(ext)s")
    elif job.playlist:
        outtmpl = os.path.join(job.save_dir, f"%(playlist_index)s - %(title)s [{quality_tag}].%(ext)s")
    else:
        name = (name_template or "%(title)s [%(quality)s]").replace("%(quality)s", quality_tag)
        outtmpl = os.path.join(job.out_dir, name + ".%(ext)s")

    playlist_flag = "--yes-playlist" if (job.playlist and not item) else "--no-playlist"
    cmd = _ytdlp_base() + ["--newline", playlist_flag, "-f", fmt, "-o", outtmpl] + RELIABILITY_ARGS
    if not job.audio_only and quality_height(job.quality):
        cmd += ["-S", f"res:{quality_height(job.quality)}"]
    if job.playlist and not item:
        cmd += ["--download-archive", _archive_path(job)]
        wanted = _playlist_items_arg(job)
        if wanted:
            cmd += ["--playlist-items", wanted]
    if item:
        cmd += POLITE_ARGS + ["--no-quiet", "--print",
                              "before_dl:YKFMT|%(width)s|%(height)s|%(acodec)s|%(abr)s"]
    else:
        cmd += ["--no-quiet"]
    # yt-dlp tells us the exact final path itself; the log-reading fallback stays for older builds
    cmd += ["--print", "after_move:YKFILE|%(filepath)s|%(height)s|%(ext)s|%(thumbnail)s"]
    if getattr(job, "referer", ""):
        cmd += ["--referer", job.referer]
    if verbose:
        cmd.append("-v")
    if ffmpeg_location:
        cmd += ["--ffmpeg-location", ffmpeg_location]
    if extra_args:
        cmd += extra_args

    if job.audio_only:
        fmt_a = job.audio_format if job.audio_format in AUDIO_FORMATS else "mp3"
        cmd += ["-x", "--audio-format", "best" if fmt_a == "original" else fmt_a, "--embed-metadata"]
        if fmt_a != "original":   # (an M4A / Opus source is copied as is, whatever the number says)
            kbps = AUDIO_AUTO_KBPS if job.audio_quality == "auto" else int(job.audio_quality or AUDIO_AUTO_KBPS)
            cmd += ["--audio-quality", f"{kbps}K"]
        if job.embed_thumbnail:
            cmd += ["--embed-thumbnail"]
    else:
        cmd += ["--merge-output-format", "mp4", "--concurrent-fragments", "4"]

    if cookies_path is not None:
        if cookies_path:
            cmd += ["--cookies", cookies_path]
    elif job.cookies_browser:
        cmd += ["--cookies-from-browser", job.cookies_browser.lower()]
    elif job.cookies_path:
        cmd += ["--cookies", job.cookies_path]

    if _is_twitter_url(job.url):
        cmd += ["--extractor-args", "twitter:api=legacy"]

    cmd.append(item_url or job.url)
    return cmd


class DownloadJob:
    _next_id = 1

    def __init__(self, url: str, quality: str, audio_only: bool, out_dir: str,
                 embed_thumbnail: bool = False, cookies_path: str = "",
                 cookies_browser: str = "", playlist: bool = False,
                 audio_format: str = "mp3", audio_quality: str = "auto") -> None:
        self.id = DownloadJob._next_id
        DownloadJob._next_id += 1
        self.url             = url
        self.quality         = quality
        self.audio_only      = audio_only
        self.out_dir         = out_dir
        self.folder_on       = False   # put a playlist in its own folder (set when queued)
        self.sub             = ""      # that folder's name, fixed once the playlist's title is known
        self.embed_thumbnail = embed_thumbnail
        self.cookies_path    = cookies_path
        self.cookies_browser = cookies_browser
        self.playlist        = playlist
        self.skip_indexes: set[int] = set()   # playlist entries unticked in Review first
        self.audio_format    = audio_format if audio_format in AUDIO_FORMATS else "mp3"
        self.audio_quality   = audio_quality if audio_quality in AUDIO_QUALITIES else "auto"

        self.title              = None
        self.state              = "queued"
        self.status             = "Queued"
        self.percent            = 0.0
        self.size               = ""
        self.speed              = ""
        self.eta                = ""
        self._two               = False   # video and audio come as two streams that get merged
        self._stage             = ""      # video / audio / merge, only while _two
        self._vp = self._ap     = 0.0     # percent of each stream
        self._vb = self._ab     = 0.0     # bytes of each stream (0 until yt-dlp says)
        self._merge_t0          = 0.0
        self.hint_label         = ""
        self.hint_text          = ""
        self.err_text           = ""     # yt-dlp's last ERROR line of a single video (for the archive lookup)
        self.hint_cookies       = False
        self._auto_refreshed    = False
        self.process            = None
        self.cancel_requested   = False
        self.pause_requested    = False
        self.destinations: list[str] = []
        self.final_path         = None
        self.final_size         = ""
        self._merge_output: Optional[str] = None
        self._yk_file: Optional[str] = None
        self._yk_height = 0
        self._yk_ext = ""
        self._yk_thumb = ""
        self.thumb = ""             # picture shown on the queue row, found when the link is looked up
        self.dup_note = ""
        self.hold_sizes: dict = {}      # height -> bytes, for the estimate on a held card
        self.hold_ready = False
        self.referer = ""               # the page a media link was found on (sent as the Referer)
        self.already_downloaded = False
        self.playlist_current   = 0
        self.playlist_total     = 0
        # Playlist tracker: index -> {"s": pending|active|done|failed, "t": title or None}
        self.items: dict[int, dict] = {}
        self._cur_item          = 0
        self._cur_error         = False
        self._cur_skip          = False
        self._cur_merged        = False
        self._cur_dests: list[str] = []
        # Parallel path: index -> link of each entry, the running processes, and the pool
        self.item_urls: dict[int, str] = {}
        self.procs: set = set()
        self.procs_lock = threading.Lock()
        self.pool_note = ""
        self._pool = None
        self.last_file = None
        self.bytes_done = 0

    # ---- playlist tracker -------------------------------------------------
    def item_counts(self) -> dict:
        c = {"done": 0, "failed": 0, "active": 0, "pending": 0, "paused": 0, "skipped": 0}
        for it in self.items.values():
            c[it["s"]] = c.get(it["s"], 0) + 1
        return c

    def overall_percent(self) -> float:
        c = self.item_counts()
        total = (self.playlist_total or len(self.items)) - c["skipped"]
        if total <= 0:
            return 100.0 if c["skipped"] else self.percent
        if self.item_urls:   # parallel: every running item adds its own share
            part = sum((it.get("p") or 0.0) / 100.0 for it in self.items.values() if it["s"] == "active")
        else:
            part = self.percent / 100.0 if c["active"] else 0.0
        return min(100.0, (c["done"] + part) / total * 100.0)

    @property
    def save_dir(self) -> str:
        """Where this job's files go: the download folder, plus the playlist's own folder if it has one."""
        return os.path.join(self.out_dir, self.sub) if self.sub else self.out_dir

    def apply_skips(self) -> None:
        for i in self.skip_indexes:
            it = self.items.get(i)
            if it is not None and it["s"] == "pending":
                it["s"] = "skipped"

    def begin_item(self, idx: int) -> None:
        self.end_item(final=False)
        it = self.items.setdefault(idx, {"s": "pending", "t": None})
        if it["s"] != "done":
            it["s"] = "active"
        self._cur_item = idx
        self._cur_error = self._cur_skip = self._cur_merged = False
        self._cur_dests = []

    def end_item(self, final: bool, rc: int = 0) -> None:
        """Settle the item that was running. Moving on to the next item means it finished
        or failed; at the end of the process only a clean exit (or a merge) counts as done."""
        it = self.items.get(self._cur_item)
        self._cur_item = 0
        if not it or it["s"] == "done" or it["s"] != "active":
            return
        if self._cur_error:
            it["s"] = "failed"
        elif self._cur_skip or self._cur_merged or not final or rc == 0:
            it["s"] = "done"
        else:
            it["s"] = "pending"   # interrupted (pause / cancel / crash): partial file is kept

    def reset_items_for_retry(self) -> None:
        for it in self.items.values():
            if it["s"] not in ("done", "skipped"):
                it["s"] = "pending"
                for k in ("p", "e", "n", "sp", "ctl", "force"):
                    it.pop(k, None)
        self._cur_item = 0

    @property
    def tag(self) -> str:
        if not self.audio_only:
            return self.quality
        label = AUDIO_FORMAT_LABELS[self.audio_format]
        if self.audio_format == "original":
            return label
        return f"{label} · " + ("Auto" if self.audio_quality == "auto" else f"{self.audio_quality}k")

    def reset_progress(self) -> None:
        self.percent = 0.0
        self.size = self.speed = self.eta = ""

    def _signin_target(self) -> dict:
        host = _host_of(self.url)
        key = _site_for_domain(host) if host else None
        if key:
            return {"target": key, "label": SIGNIN_SITES[key]["label"]}
        reg = _registrable(host)
        return {"target": reg, "label": reg} if reg else {}

    def _hold_estimate(self) -> str:
        """About how big the file will be at the chosen quality (video only; '' when unknown)."""
        if self.audio_only or not self.hold_sizes:
            return ""
        heights = sorted((int(h) for h in self.hold_sizes), reverse=True)
        q = quality_height(self.quality)
        h = next((x for x in heights if x >= q * 0.7 and x <= q), None) if q else heights[0]
        size = self.hold_sizes.get(str(h)) if h else 0
        return _fmt_size(size) if size else ""

    def seg_info(self) -> Optional[dict]:
        """Progress split into video / audio / merge for downloads that fetch two streams (None otherwise)."""
        if not (self._two and self._stage) or self.playlist or self.audio_only:
            return None
        if self._ab and self._vb:
            wv = self._vb / (self._vb + self._ab)
        elif self._vb:
            wv = 0.94                      # audio size isn't known until it starts: it's usually a few percent
        else:
            wv = 0.94
        wv = min(0.97, max(0.5, wv))
        merging = self._stage == "merge"
        total = self._vb + self._ab
        age = max(0.0, time.time() - self._merge_t0) if merging and self._merge_t0 else 0.0
        return {
            "stage": self._stage, "v": round(self._vp, 1), "a": round(self._ap, 1), "wv": round(wv, 3),
            "overall": 99.0 if merging else min(98.0, round(wv * self._vp + (1 - wv) * self._ap, 1)),  # 100% is for the finished file
            # yt-dlp doesn't report the merge, so the bar gets an estimate: how long copying this much usually takes
            "merge_age": round(age, 1), "merge_est": round(max(1.5, total / (120 * 1024 * 1024) + 1.0), 1),
        }

    def to_dict(self) -> dict:
        return {
            "id": self.id, "url": self.url, "title": self.title, "state": self.state, "thumb": self.thumb,
            "seg": self.seg_info() if self.state in ("downloading", "paused") else None,
            "status": self.status, "percent": round(self.percent, 1), "size": self.size,
            "speed": self.speed, "eta": self.eta, "tag": self.tag, "playlist": self.playlist,
            "playlist_current": self.playlist_current, "playlist_total": self.playlist_total,
            "overall": round(self.overall_percent(), 1) if self.playlist else 0,
            "counts": self.item_counts() if self.playlist else None,
            "parallel": bool(self.item_urls),
            "pool_note": self.pool_note,
            "hint_label": self.hint_label, "hint_text": self.hint_text,
            "hint_cookies": self.hint_cookies, "final_size": self.final_size,
            "signin_target": self._signin_target(),
            "already_downloaded": self.already_downloaded, "dup_note": self.dup_note,
            "hold_est": self._hold_estimate() if self.state == "held" else "", "hold_ready": self.hold_ready,
            "audio_only": self.audio_only, "audio_format": self.audio_format, "quality": self.quality,
            "page": self.state == "error" and not self.playlist and bool(re.search(r"Unsupported URL", self.err_text or "", re.I)),
            "has_file": bool(self.final_path and os.path.exists(self.final_path)),
            "gone": gone_kind(self.err_text) if self.state == "error" and not self.playlist
                    and youtube_id(self.url) else "",
        }


__all__ = [
    "ARCHIVE_DIR",
    "DownloadJob",
    "_ERROR_HINTS",
    "_ITEM_TITLE_RES",
    "_Pool",
    "_RESERVED_NAMES",
    "_archive_path",
    "_entry_url",
    "_find_output_file",
    "_is_twitter_url",
    "_playlist_items_arg",
    "_remove_archive",
    "_safe",
    "_safe_dirname",
    "_title_from_dest",
    "_ytdlp_base",
    "build_command",
    "format_for_quality",
    "quality_height",
]
