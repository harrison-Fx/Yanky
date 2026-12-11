"""Shared basics: where the app lives, settings defaults, constants, and small text/size/time helpers."""

import json
import os
import re
import subprocess
import sys


class _NotifyState:
    """Whether toast notifications (the optional winotify package) can be used. One shared holder, so
    installing winotify while Yanky runs is seen by every part of the app."""
    cls = None
    ok = False


try:
    from winotify import Notification as _WinNotifyClass
    _NotifyState.cls, _NotifyState.ok = _WinNotifyClass, True
except ImportError:
    pass


_APP_DIR: str = (
    os.path.dirname(sys.executable) if getattr(sys, "frozen", False)
    else os.path.dirname(os.path.abspath(__file__))
)


_FROZEN = bool(getattr(sys, "frozen", False))


_CODE_DIR: str = os.path.dirname(os.path.abspath(__file__))   # where yanky_web.py / yanky_ui.html live


# Self-update: GitHub is the server. update.json lists the version, notes and a SHA-256 per file.
UPDATE_BASE = os.environ.get("YANKY_UPDATE_BASE") or "https://raw.githubusercontent.com/harrison-Fx/Yanky/main/"


UPDATE_FILES = ("yanky_web.py", "yanky_ui.html")


UPDATE_EVERY = 20 * 3600       # automatic check at most this often


def _read_version() -> str:
    """The version lives as a plain `VERSION = "x.y.z"` line in yanky_web.py (the in-app updater of older
    installs looks for exactly that line), so it is read from there and never written down twice."""
    try:
        with open(os.path.join(_CODE_DIR, "yanky_web.py"), encoding="utf-8") as f:
            m = re.search(r'^VERSION = "([^"]+)"', f.read(), re.M)
        return m.group(1) if m else "0"
    except OSError:
        return "0"


VERSION = _read_version()


QUALITY_OPTIONS = ["Best", "1080p", "720p", "480p", "360p"]


# Audio: what to save as, and (for the formats that get re-encoded) how many kbps
AUDIO_FORMATS = ["original", "mp3", "m4a", "opus"]


AUDIO_FORMAT_LABELS = {"original": "Original", "mp3": "MP3", "m4a": "M4A", "opus": "Opus"}


AUDIO_QUALITIES = ["auto", "128", "192", "256", "320"]


AUDIO_AUTO_KBPS = 192     # "Auto": enough to keep everything a YouTube source has (about 128-160k)


# Parts of the Download block that can be shown on the main screen
QUICK_PARTS = ["mode", "quality", "audio_format", "playlist"]


# Which Settings section a setting belongs to (for the one-time "pin this?" nudge)
SETTING_SECTION = {
    "always_max": "quality_override", "always_preferred": "quality_override", "preferred_quality": "quality_override",
    "audio_format": "audio", "audio_quality": "audio", "embed_thumbnail": "audio",
    "cookies_browser": "cookies", "log_show_cookies": "logging",
}


NUDGE_AFTER = 3


# "Just download things" / "I want control" on the second welcome screen
STYLE_PRESETS = {
    "simple":  {"paste_flow": "now",    "quick_parts": ["mode", "quality", "audio_format"]},
    "control": {"paste_flow": "review", "quick_parts": list(QUICK_PARTS)},
}


BROWSER_OPTIONS = ["None", "Chrome", "Firefox", "Edge", "Brave", "Opera", "Vivaldi"]


# Everything that can be pinned to Quick options (a whole block or a single setting), in display order.
# "download" is always first. The Settings page lists the same ids (ui/js/58_registry.js).
CATEGORY_KEYS = ["download", "paste_flow", "playlist_folders", "playlist_workers", "quality_override", "audio",
                 "subtitles", "speed_limit", "proxy", "name_template", "clip_watch", "archive", "library_size",
                 "cookies", "ytdlp", "notifications", "logging"]


# Settings the "Reset this section" link may put back to their defaults (never folders, sign-ins or pins)
RESETTABLE = ("always_max", "always_preferred", "preferred_quality", "embed_thumbnail", "cookies_browser", "cookies_path",
              "notifications_enabled", "minimize_to_tray", "log_ytdlp_verbose", "log_show_command", "log_show_cookies",
              "log_show_states", "playlist_workers", "audio_format", "audio_quality", "playlist_folders", "paste_flow",
              "archive_lookup", "archive_ask", "archive_remember", "subs_enabled", "subs_mode", "subs_langs", "subs_auto",
              "chapters_embed", "speed_limit_kbps", "proxy_mode", "proxy_url", "name_template", "clip_watch", "library_size", "show_thumbs")


# Maps yt-dlp browser name -> Windows process filename for lock detection.
_BROWSER_PROCS: dict[str, str] = {
    "chrome":  "chrome.exe",
    "edge":    "msedge.exe",
    "firefox": "firefox.exe",
    "brave":   "brave.exe",
    "opera":   "opera.exe",
    "vivaldi": "vivaldi.exe",
}


# Every setting Yanky keeps in yanky_settings.json, with its default.
# Keys not listed here (e.g. the old mobile_* ones) are dropped on save.
SETTINGS_DEFAULTS: dict = {
    "download_dir":          os.path.join(os.path.expanduser("~"), "Downloads"),
    "always_max":            False,
    "always_preferred":      False,
    "preferred_quality":     "720p",
    "embed_thumbnail":       False,
    "cookies_browser":       "None",
    "cookies_path":          "",
    "cookie_profiles":       [],
    "notifications_enabled": True,
    "minimize_to_tray":      True,
    "ffmpeg_location":       "",
    "log_ytdlp_verbose":     False,
    "log_show_command":      True,
    "log_show_cookies":      True,
    "log_show_states":       False,
    "pinned_categories":     ["download"],
    "playlist_workers":      3,
    "audio_format":          "mp3",
    "audio_quality":         "auto",
    "quick_parts":           ["mode", "quality", "audio_format", "playlist"],
    "playlist_folders":      True,        # each playlist goes in its own folder, named after the playlist
    "auto_update_check":     True,        # look for a new Yanky once a day (just a look, never installs)
    "paste_flow":            "now",       # "now": start downloading | "review": show the options first
    "archive_lookup":        True,        # offer "Find archived copies" on private/deleted YouTube videos
    "archive_ask":           True,        # explain what is sent before the first lookup of a session
    "archive_remember":      True,        # keep lookup results between sessions (yanky_archive.json)
    "subs_enabled":          True,        # video downloads: save the video's own captions
    "subs_mode":             "embed",     # "embed" | "file" | "both"
    "subs_langs":            "en",        # comma-separated language codes
    "subs_auto":             False,       # also use YouTube's machine captions
    "chapters_embed":        True,        # add the video's chapter list to the file
    "speed_limit_kbps":      0,           # 0 = no limit; otherwise KB/s, shared between a playlist's workers
    "proxy_mode":            "system",    # "system" (as before) | "none" (never use one) | "custom"
    "proxy_url":             "",          # used when proxy_mode is "custom"
    "name_template":         "%(title)s [%(quality)s]",   # file names of single videos
    "clip_watch":            False,       # collect links as they are copied, to review together
    "library_size":          "default",   # row size everywhere: "compact" | "default"
    "library_cards":         "m",         # Library card size: "s" | "m" | "l"
    "show_thumbs":           True,        # pictures on queue and Library rows
}


DEFAULT_NAME_TEMPLATE = "%(title)s [%(quality)s]"
NAME_FIELDS = ("title", "uploader", "channel", "upload_date", "id", "quality")
PROXY_RE = re.compile(r"^(?:https?|socks4a?|socks5h?)://[^\s/]+(?::\d{1,5})?/?$", re.I)


def check_name_template(text: str) -> tuple:
    """(clean template, '') or ('', reason). Only %(field)s from a short list, no folders, no characters Windows refuses."""
    t = (text or "").strip()
    if not t:
        return DEFAULT_NAME_TEMPLATE, ""
    if len(t) > 150:
        return "", "That's too long for a file name."
    if "/" in t or "\\" in t:
        return "", "File names can't contain / or \\ (Yanky chooses the folder)."
    out, fields = [], []
    for part in re.split(r"(%\(\w+\)s)", t):
        m = re.fullmatch(r"%\((\w+)\)s", part)
        if m:
            if m.group(1) not in NAME_FIELDS:
                return "", "Unknown part %(" + m.group(1) + ")s. Use the Insert buttons."
            fields.append(m.group(1))
            out.append(part)
        elif "%" in part:
            return "", "A lone % can't be used. Use the Insert buttons for the changing parts."
        else:
            out.append(re.sub(r'[<>:"|?*\x00-\x1f]', "", part))
    if "title" not in fields and "id" not in fields:
        return "", "Include the title or the video ID, so files don't overwrite each other."
    return "".join(out).strip(), ""


# Packages the UI is allowed to ask pip to install / remove.
_PIP_ALLOWED = {
    "yt-dlp":    ["yt-dlp[default]"],  # [default] includes yt-dlp-ejs, needed for YouTube
    "pywebview": ["pywebview"],
    "tray":      ["pystray", "pillow"],
    "winotify":  ["winotify"],
}


# How long saved check results stay trusted
YTDLP_LATEST_TTL  = 24 * 3600      # ask PyPI for the newest yt-dlp at most once a day


YTDLP_RETRY_AFTER = 3600           # after a failed PyPI request, wait an hour before trying again


TOOL_REVERIFY_TTL = 7 * 24 * 3600  # re-run "ffmpeg -version" weekly even if the exe didn't change


# Programs the requirements check can install with winget (Windows' own installer).
# Both are "portable" packages: per-user, no admin prompt, linked into WinGet\Links.
_WINGET_ALLOWED = {
    "ffmpeg": ("Gyan.FFmpeg", "ffmpeg"),
    "deno":   ("DenoLand.Deno", "Deno"),
}


TERMINAL_STATES = ("done", "error", "cancelled")


# Passed to every yt-dlp run: stalled sockets and flaky fragments retry with growing waits
# instead of failing the whole download on the first hiccup.
RELIABILITY_ARGS = [
    "--retries", "10", "--fragment-retries", "10", "--extractor-retries", "3",
    "--retry-sleep", "http:exp=1:30", "--retry-sleep", "fragment:exp=1:30",
    "--socket-timeout", "30",
]


# Added for playlist items so a long run looks less like a scraper to the site
POLITE_ARGS = ["--sleep-interval", "1", "--max-sleep-interval", "4"]


PLAYLIST_WORKERS_MAX = 4


_LOG_MAX_LINES  = 2000  # log file is capped at this many lines (newest first)


_NO_WINDOW = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0


PERCENT_RE  = re.compile(r"\[download\]\s+([\d.]+)%")


SIZE_RE     = re.compile(r"\[download\].*?of\s+~?\s*([\d.]+\s*[A-Za-z]+)")


SPEED_RE    = re.compile(r"at\s+(\S+/s).*?ETA\s+(\S+)")


QUALITY_RE  = re.compile(r"\[(\d+p)\]")


DEST_RE     = re.compile(r"Destination:\s*(.+)$")


MERGER_RE   = re.compile(r'\[(?:Merger|ExtractAudio)\] (?:Merging formats into|Destination:) "?(.+?)"?$')


PLAYLIST_RE = re.compile(r"\[download\] Downloading item (\d+) of (\d+)")


FORMATS_RE  = re.compile(r"Downloading \d+ format\(s\):\s*(\S+)")   # "137+140" means video and audio are fetched separately


_SIZE_BYTES_RE = re.compile(r"([\d.]+)\s*([KMGT]?)i?B", re.I)


_INTERMEDIATE_FILE_RE = re.compile(r'\.\w{2,6}\.\w{2,4}$')


def _to_si(s: str) -> str:
    return s.replace("GiB", "GB").replace("MiB", "MB").replace("KiB", "KB")


def _size_to_bytes(text: str) -> float:
    m = _SIZE_BYTES_RE.search(text or "")
    if not m:
        return 0.0
    return float(m.group(1)) * (1024 ** "BKMGT".index((m.group(2) or "B").upper()))


def _fmt_size(n: float) -> str:
    for unit in ("KB", "MB", "GB"):
        n /= 1024
        if n < 1024:
            return f"{n:.1f} {unit}"
    return f"{n / 1024:.1f} TB"


def _atomic_write_json(path: str, data) -> None:
    """Write JSON so a crash or power cut can never leave a half-written file."""
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
        f.flush()
        try:
            os.fsync(f.fileno())
        except OSError:
            pass
    os.replace(tmp, path)


def _atomic_write_text(path: str, text: str) -> None:
    """Whole-file text write via a temp file, so a crash can't leave a half-written log."""
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(tmp, path)


_CLASS_RULES = [
    ("rate",      re.compile(r"HTTP Error 429|Too Many Requests|rate.?limit", re.I)),
    ("tool",      re.compile(r"ffmpeg.*not found|ffprobe.*not found|No supported JavaScript runtime|"
                             r"challenge solving failed|challenge solver script .* was skipped", re.I)),
    ("auth",      re.compile(r"Sign in to confirm|not a bot|HTTP Error 403|age.?restricted|login required|"
                             r"Private video|Video is private|members.only|Join this channel|"
                             r"confirm your age|cookies.*(expired|invalid)", re.I)),
    ("permanent", re.compile(r"Video unavailable|This video is unavailable|has been removed|account .*terminated|"
                             r"copyright|not available in your country|blocked it|HTTP Error 404|HTTP Error 410|"
                             r"Unsupported URL|does not exist|been deleted|No video formats found|"
                             r"Requested format is not available", re.I)),
    ("temp",      re.compile(r"HTTP Error 5\d\d|timed out|timeout|Connection (reset|aborted|refused|error)|"
                             r"Temporary failure|Network is unreachable|getaddrinfo|Unable to download|"
                             r"IncompleteRead|Remote end closed|SSL|EOF occurred|not found.*fragment|"
                             r"Name or service not known|Read error|Max retries exceeded|Broken pipe", re.I)),
]


def classify_error(text: str) -> str:
    """rate | tool | auth | permanent | temp. Unknown errors count as temp: they get retried a few times."""
    for kind, rx in _CLASS_RULES:
        if rx.search(text or ""):
            return kind
    return "temp"


_SPEED_BPS_RE = re.compile(r"([\d.]+)\s*([KMGT]?)i?B/s", re.I)


_FILE_PRINT_RE = re.compile(r"^YKFILE\|(.+)$")


_YK_THUMB_TAIL = re.compile(r"\|(https?://[^|\s]*|NA|None)$")


def _ykfile_thumb(line: str) -> str:
    """The thumbnail link at the end of a 'YKFILE|<path>|<height>|<ext>|<thumbnail>' line, or ''."""
    m = _YK_THUMB_TAIL.search(line.strip())
    return m.group(1) if m and m.group(1).startswith("http") else ""


def _parse_ykfile(line: str) -> tuple:
    """(path, height, ext) from 'YKFILE|<path>|<height>|<ext>[|<thumbnail>]'; older/shorter lines give just the path."""
    body = _YK_THUMB_TAIL.sub("", line.split("|", 1)[1].strip())
    parts = body.rsplit("|", 2)
    if len(parts) == 3 and re.fullmatch(r"[A-Za-z0-9]{1,6}", parts[2]) and re.fullmatch(r"\d{0,5}|NA|None", parts[1]):
        h = int(parts[1]) if parts[1].isdigit() else 0
        return parts[0].strip(), h, parts[2].lower()
    return body, 0, ""


_FMT_PRINT_RE = re.compile(r"^YKFMT\|([^|]*)\|([^|]*)\|([^|]*)\|([^|]*)")


def _speed_to_bps(text: str) -> float:
    m = _SPEED_BPS_RE.search(text or "")
    if not m:
        return 0.0
    return float(m.group(1)) * (1024 ** "BKMGT".index((m.group(2) or "B").upper()))


def _fmt_speed(bps: float) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if bps < 1024 or unit == "GB":
            return f"{bps:.1f}{unit}/s" if unit != "B" else f"{bps:.0f}B/s"
        bps /= 1024
    return ""


def _fmt_eta(sec: float) -> str:
    sec = int(max(0, sec))
    h, rem = divmod(sec, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


__all__ = [
    "AUDIO_AUTO_KBPS",
    "AUDIO_FORMATS",
    "AUDIO_FORMAT_LABELS",
    "AUDIO_QUALITIES",
    "BROWSER_OPTIONS",
    "CATEGORY_KEYS",
    "RESETTABLE",
    "DEST_RE",
    "FORMATS_RE",
    "MERGER_RE",
    "NUDGE_AFTER",
    "PERCENT_RE",
    "PLAYLIST_RE",
    "PLAYLIST_WORKERS_MAX",
    "POLITE_ARGS",
    "QUALITY_OPTIONS",
    "QUALITY_RE",
    "QUICK_PARTS",
    "RELIABILITY_ARGS",
    "DEFAULT_NAME_TEMPLATE",
    "NAME_FIELDS",
    "PROXY_RE",
    "SETTINGS_DEFAULTS",
    "SETTING_SECTION",
    "SIZE_RE",
    "SPEED_RE",
    "STYLE_PRESETS",
    "TERMINAL_STATES",
    "TOOL_REVERIFY_TTL",
    "UPDATE_BASE",
    "UPDATE_EVERY",
    "UPDATE_FILES",
    "VERSION",
    "YTDLP_LATEST_TTL",
    "YTDLP_RETRY_AFTER",
    "_APP_DIR",
    "_BROWSER_PROCS",
    "_CLASS_RULES",
    "_CODE_DIR",
    "_FILE_PRINT_RE",
    "_FMT_PRINT_RE",
    "_FROZEN",
    "_INTERMEDIATE_FILE_RE",
    "_LOG_MAX_LINES",
    "_NO_WINDOW",
    "_NotifyState",
    "_PIP_ALLOWED",
    "_SIZE_BYTES_RE",
    "_SPEED_BPS_RE",
    "_WINGET_ALLOWED",
    "_atomic_write_json",
    "_atomic_write_text",
    "_fmt_eta",
    "_fmt_size",
    "_fmt_speed",
    "check_name_template",
    "_parse_ykfile",
    "_ykfile_thumb",
    "_size_to_bytes",
    "_speed_to_bps",
    "_to_si",
    "classify_error",
]
