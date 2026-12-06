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
import glob
import hashlib
import importlib
import importlib.metadata
import functools
import importlib.util
import json
import os
import queue
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
import webbrowser
from typing import Optional
from urllib.parse import urlparse

if os.name == "nt":
    import ctypes.wintypes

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

VERSION = "1.8.1"

CHANGELOG: list[dict] = [
    {
        "version": "1.8.1",
        "date": "2026-12-06",
        "notes": [
            "Split progress: a video that comes as separate video and audio streams now shows one bar in two parts (blue video, yellow audio, sized by their real byte share) with an overall percentage, so the bar no longer jumps back to 0% when the audio starts.",
            "A dot at the end of the bar pulses in the colour of the current step: blue for video, yellow for audio, purple while merging.",
            "While merging, the two parts close into one soft white bar and a purple fill runs across it. yt-dlp doesn't report merge progress, so that fill is an estimate that finishes when the merge does.",
            "Single-stream downloads, audio-only downloads and playlists keep their usual bar.",
        ],
    },
    {
        "version": "1.8.0",
        "date": "2026-12-05",
        "notes": [
            "Vertical layout: below about 760 px wide Yanky switches to one column (paste, quick options, log, then the queue), so it works as a narrow window snapped to the side of the screen. The window can now be as small as 380 px wide.",
            "Popups, the review sheet and settings open as bottom sheets in narrow windows; settings becomes a list that opens each section, with a back button.",
            "Wide windows are unchanged.",
        ],
    },
    {
        "version": "1.7.3",
        "date": "2026-12-05",
        "notes": [
            "Polish: custom checkboxes and radio buttons (gold, with a small tick animation), pressed and hover feedback on buttons, pills, rows and cards, a clearer keyboard focus ring, thin scrollbars, sheets that fade in, scrolling that stops at the edge of a list instead of moving the page, and gentle snapping in Settings and the queue. Respects the system's reduced-motion setting",
        ],
    },
    {
        "version": "1.7.2",
        "date": "2026-12-05",
        "notes": [
            "Page media: when a link is a web page rather than a video, Yanky offers Scan this page. It reads the page once (no scripts, no links followed) and lists the video and audio files and YouTube/Vimeo embeds it points at, in the same sheet style as a playlist. Tick what you want; Check selected is optional",
        ],
    },
    {
        "version": "1.7.1",
        "date": "2026-12-05",
        "notes": [
            "Hold in queue: a third choice under When I paste a link, and Add to queue in the Review sheet, park a link on a card that fills in its title and size. Change the quality or switch to audio there, then press Start (or Start held for all of them). Held items survive a restart",
            "Already downloaded: pasting a video you've already saved says so and offers Show in folder instead of downloading it again. A different resolution or format is still allowed and flagged. Playlists leave videos you already have unticked in Review first",
            "Subtitles and chapters: video downloads can embed the video's own captions (English by default) and chapter markers, or keep a separate .srt. Settings › Downloads has the controls; a note appears once after your first video download",
        ],
    },
    {
        "version": "1.7.0",
        "date": "2026-12-05",
        "notes": [
            "The in-app updater now replaces whichever code files the update feed lists (still checked against their SHA-256 and compiled first), and Restore previous puts back, or removes, exactly those. No visible change: it lets future versions add files without a new installer",
        ],
    },
    {
        "version": "1.6.9",
        "date": "2026-12-05",
        "notes": [
            "Cancel and pause now stop yt-dlp and the ffmpeg it started, so nothing keeps running or holding the file in the background",
            "Yanky takes the finished file's exact path from yt-dlp itself, so Show in folder lands on the right file (the old log reading stays as a fallback)",
            "The window remembers its size and position, and ignores a saved spot that is no longer on any screen",
        ],
    },
    {
        "version": "1.6.8",
        "date": "2026-12-05",
        "notes": [
            "Show in folder / Open folder now reuses the Explorer window that already has that folder open: it selects the file, brings the window forward (or flashes it if Windows won't allow focus) instead of opening a new window every time",
        ],
    },
    {
        "version": "1.6.7",
        "date": "2026-12-05",
        "notes": [
            "Small or zoomed windows: the left column (link box, quick options, log) now scrolls instead of cutting the log off, and the Customize popup stays on screen and closes with Esc",
        ],
    },
    {
        "version": "1.6.6",
        "date": "2026-12-05",
        "notes": [
            "Small windows: the archive results list scrolls instead of being cut off, and the playlist items list keeps a usable height (the whole panel scrolls when the window is very short)",
        ],
    },
    {
        "version": "1.6.5",
        "date": "2026-12-05",
        "notes": [
            "Find archived copies: for a private or deleted YouTube video, a button asks the free Find YouTube Video service (by TheTechRobo) whether archive sites hold a copy. It only looks when you press it, sends only the video ID, and never downloads from an archive",
            "Playlists get one \u201cFind archived copies\u201d button for all their gone items, checked one at a time. Results always carry a caution: a hijacked channel or a different upload can look like the original",
            "Settings \u2192 Downloads: switch it off, skip the explanation screen, remember results between sessions, or clear them",
        ],
    },
    {
        "version": "1.6.4",
        "date": "2026-12-05",
        "notes": [
            "Each playlist downloads into its own folder, named after the playlist (Settings → Downloads to turn it off). Items keep their numbers.",
            "Review first shows the folder a playlist will be saved to",
        ],
    },
    {
        "version": "1.6.3",
        "date": "2026-12-05",
        "notes": [
            "Lighter on your PC: the log is written once a second instead of on every line, and the window polls less when idle",
            "A damaged or hand-edited settings, queue or cache file can no longer stop Yanky from opening",
        ],
    },
    {
        "version": "1.6.2",
        "date": "2026-12-05",
        "notes": [
            "A \"new version available\" window pops up once per version, on the home screen, with Update now / Later",
        ],
    },
    {
        "version": "1.6.1",
        "date": "2026-12-05",
        "notes": [
            "Welcome: the \"how do you like to work\" choice now has icons and a clear highlight, and you must pick one to continue",
            "Fixed: Audio mode showed no options after choosing \"Just download things\"",
        ],
    },
    {
        "version": "1.6.0",
        "date": "2026-12-05",
        "notes": [
            "Update button: Settings → About checks the project's GitHub page and updates Yanky in place",
            "An \"Update to vX\" chip appears at the top when a new version exists (looked for once a day, never installed by itself)",
            "Every download is checked against a published checksum, and the previous version is kept so you can go back",
        ],
    },
    {
        "version": "1.5.0",
        "date": "2026-12-05",
        "notes": [
            "Playlists download several items at once, with retries, back-off and rate-limit handling",
            "A flaky connection pauses and resumes the playlist instead of failing items",
            "Every download retries stalled connections and fragments; the queue file can't be left half-written",
            "Your PC no longer goes to sleep in the middle of a download",
            "Playlist items open in an overlay: progress ring per item, skip / pause / retry / download next / re-download",
            "Audio: Video | Audio switch, MP3 / M4A / Opus / original, bitrates, embedded tags",
            "Review first (Settings → Downloads): see quality and playlist items before anything downloads",
            "Three-step welcome (Settings → About to run it again), a Customize menu for Quick options, and a one-time offer to pin settings you keep changing",
        ],
    },
    {
        "version": "1.4.0",
        "date": "2026-12-05",
        "notes": [
            "Playlists: per-item tracker (saved / downloading / failed) with an overall progress bar",
            "Retrying or resuming a playlist skips what is already saved instead of starting over",
            "Quality now checks what the video really offers and falls back to the closest one",
            "The queue tag and file name show the quality you actually got",
        ],
    },
    {
        "version": "1.2.0",
        "date": "2026-12-01",
        "notes": [
            "Sign in to YouTube, X, Instagram or any site inside Yanky: no cookie exporting",
            "Sign-ins refresh themselves and failed downloads retry once",
            "Drop a cookies.txt or a link anywhere on the window",
            "YouTube challenge solver check (yt-dlp-ejs + Deno/Node)",
            "Remembers slow startup checks; welcome check on first launch",
            "New icon, plus a desktop shortcut button in About",
            "1.2.1: fixed the window not opening (only the tray icon appeared)",
        ],
    },
    {
        "version": "1.1.0",
        "date": "2026-12-01",
        "notes": [
            "New HTML interface (pywebview) replaces tkinter",
            "Settings moved into a popup with pinnable sections",
            "Requirements check on launch, with install / locate fixes",
            "ffmpeg can be pointed to a folder instead of needing PATH",
            "Mobile pairing removed",
        ],
    },
    {
        "version": "1.0.0",
        "date": "2026-08-07",
        "notes": [
            "Initial release",
            "Download queue with per-item quality, audio-only, cancel/pause/resume",
            "Cookie profiles with DPAPI encryption and domain auto-matching",
            "Browser-lock detection with friendly error hints",
            "Newest-first queue ordering, live quality and size display",
        ],
    },
]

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
CATEGORY_KEYS = ["download", "quality_override", "audio", "cookies", "ytdlp",
                 "notifications", "logging"]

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
}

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


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------

def _resource_path(name: str) -> str:
    """Path to a file shipped with the app (inside the PyInstaller bundle when frozen)."""
    base = getattr(sys, "_MEIPASS", _APP_DIR)
    return os.path.join(base, name)


ICON_ICO = _resource_path("yanky.ico")
ICON_PNG = _resource_path("yanky.png")


def _set_app_id() -> None:
    """Give Yanky its own taskbar identity, so Windows shows Yanky's icon instead of Python's."""
    if os.name == "nt":
        _safe(ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID, "Yanky.Downloader")


def _apply_window_icon(title: str, tries: int = 40) -> None:
    """Put yanky.ico on this process's window with the given title (title bar + taskbar).

    Done with plain Win32 calls so it works whatever pywebview version is installed."""
    if os.name != "nt" or not os.path.isfile(ICON_ICO):
        return
    user32 = ctypes.windll.user32
    pid = os.getpid()
    WM_SETICON, ICON_SMALL, ICON_BIG = 0x0080, 0, 1
    IMAGE_ICON, LR_LOADFROMFILE = 1, 0x0010
    user32.LoadImageW.restype = ctypes.c_void_p
    user32.LoadImageW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_uint,
                                  ctypes.c_int, ctypes.c_int, ctypes.c_uint]
    user32.SendMessageW.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_void_p, ctypes.c_void_p]
    big = user32.LoadImageW(None, ICON_ICO, IMAGE_ICON, 48, 48, LR_LOADFROMFILE)
    small = user32.LoadImageW(None, ICON_ICO, IMAGE_ICON, 16, 16, LR_LOADFROMFILE)
    found: list = []
    proto = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)

    def each(hwnd, _):
        owner = ctypes.c_ulong()
        user32.GetWindowThreadProcessId(ctypes.c_void_p(hwnd), ctypes.byref(owner))
        if owner.value == pid:
            buf = ctypes.create_unicode_buffer(512)
            user32.GetWindowTextW(ctypes.c_void_p(hwnd), buf, 512)
            if buf.value == title:
                found.append(hwnd)
        return True

    for _ in range(tries):  # the window may not exist yet; keep looking for ~10 s
        found.clear()
        user32.EnumWindows(proto(each), 0)
        if found:
            for hwnd in found:
                user32.SendMessageW(hwnd, WM_SETICON, ICON_BIG, big)
                user32.SendMessageW(hwnd, WM_SETICON, ICON_SMALL, small)
            return
        time.sleep(0.25)


def _is_usable_icon(path: str) -> bool:
    """True only for an existing file that really is what its extension says (.ico / .png)."""
    try:
        with open(path, "rb") as fh:
            head = fh.read(8)
    except OSError:
        return False
    if path.lower().endswith(".ico"):
        return head[:4] == b"\x00\x00\x01\x00"
    return head == b"\x89PNG\r\n\x1a\n"


def _icon_later(title: str) -> None:
    threading.Thread(target=_apply_window_icon, args=(title,), daemon=True).start()


def _desktop_dir() -> str:
    if os.name == "nt":
        buf = ctypes.create_unicode_buffer(260)
        if ctypes.windll.shell32.SHGetFolderPathW(None, 0x0010, None, 0, buf) == 0:  # CSIDL_DESKTOPDIRECTORY
            return buf.value
    return os.path.join(os.path.expanduser("~"), "Desktop")


def _refresh_path() -> None:
    """Pick up programs installed while Yanky is running (winget adds them to the saved
    PATH, but a running process keeps the PATH it started with)."""
    if os.name != "nt":
        return
    parts: list[str] = []
    try:
        import winreg
        for root, key in ((winreg.HKEY_LOCAL_MACHINE,
                           r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment"),
                          (winreg.HKEY_CURRENT_USER, r"Environment")):
            try:
                with winreg.OpenKey(root, key) as k:
                    val, _ = winreg.QueryValueEx(k, "Path")
                    parts += [os.path.expandvars(x) for x in str(val).split(";") if x.strip()]
            except OSError:
                pass
    except ImportError:
        pass
    links = os.path.join(os.environ.get("LOCALAPPDATA", ""), "Microsoft", "WinGet", "Links")
    if os.path.isdir(links):
        parts.append(links)
    current = os.environ.get("PATH", "").split(os.pathsep)
    seen = {x.lower().rstrip("\\") for x in current}
    extra = [x for x in parts if x.lower().rstrip("\\") not in seen]
    if extra:
        os.environ["PATH"] = os.pathsep.join(current + extra)


def _msgbox(text: str, title: str = "Yanky", yes_no: bool = False) -> bool:
    """Native message box that works before (or without) the web window."""
    if os.name == "nt":
        flags = 0x04 if yes_no else 0x00  # MB_YESNO / MB_OK
        flags |= 0x40                     # MB_ICONINFORMATION
        res = ctypes.windll.user32.MessageBoxW(None, text, title, flags)
        return res == 6 if yes_no else True
    print(f"{title}: {text}")
    if yes_no:
        return input("[y/N] ").strip().lower().startswith("y")
    return True


def _browser_running(browser: str) -> bool:
    """Return True if the named browser's process is currently running (Windows only)."""
    if os.name != "nt":
        return False
    proc = _BROWSER_PROCS.get(browser.lower())
    if not proc:
        return False
    try:
        out = subprocess.check_output(
            ["tasklist", "/FI", f"IMAGENAME eq {proc}", "/NH"],
            text=True, creationflags=_NO_WINDOW,
        )
        return proc.lower() in out.lower()
    except Exception:
        return False


def _read_clipboard_text() -> str:
    """Read Unicode text from the Windows clipboard without tkinter."""
    if os.name != "nt":
        return ""
    CF_UNICODETEXT = 13
    user32, kernel32 = ctypes.windll.user32, ctypes.windll.kernel32
    user32.GetClipboardData.restype = ctypes.c_void_p
    kernel32.GlobalLock.restype = ctypes.c_void_p
    kernel32.GlobalLock.argtypes = [ctypes.c_void_p]
    kernel32.GlobalUnlock.argtypes = [ctypes.c_void_p]
    if not user32.OpenClipboard(None):
        return ""
    try:
        handle = user32.GetClipboardData(CF_UNICODETEXT)
        if not handle:
            return ""
        ptr = kernel32.GlobalLock(handle)
        if not ptr:
            return ""
        try:
            return ctypes.wstring_at(ptr)
        finally:
            kernel32.GlobalUnlock(handle)
    finally:
        user32.CloseClipboard()


def _write_clipboard_text(text: str) -> bool:
    if os.name != "nt":
        return False
    GMEM_MOVEABLE, CF_UNICODETEXT = 0x0002, 13
    user32, kernel32 = ctypes.windll.user32, ctypes.windll.kernel32
    kernel32.GlobalAlloc.restype = ctypes.c_void_p
    kernel32.GlobalLock.restype = ctypes.c_void_p
    kernel32.GlobalLock.argtypes = [ctypes.c_void_p]
    kernel32.GlobalUnlock.argtypes = [ctypes.c_void_p]
    user32.SetClipboardData.argtypes = [ctypes.c_uint, ctypes.c_void_p]
    data = (text + "\0").encode("utf-16-le")
    if not user32.OpenClipboard(None):
        return False
    try:
        user32.EmptyClipboard()
        h = kernel32.GlobalAlloc(GMEM_MOVEABLE, len(data))
        p = kernel32.GlobalLock(h)
        ctypes.memmove(p, data, len(data))
        kernel32.GlobalUnlock(h)
        return bool(user32.SetClipboardData(CF_UNICODETEXT, h))
    finally:
        user32.CloseClipboard()


# ---------------------------------------------------------------------------
# DPAPI (cookie profile encryption, current Windows user only)
# ---------------------------------------------------------------------------

class _DpapiBlob(ctypes.Structure):
    _fields_ = [("cbData", ctypes.c_uint32), ("pbData", ctypes.POINTER(ctypes.c_char))]


def _dpapi_encrypt(data: bytes) -> bytes:
    if os.name != "nt":
        return data
    buf = ctypes.create_string_buffer(data, len(data))
    inp = _DpapiBlob(len(data), buf)
    out = _DpapiBlob()
    if not ctypes.windll.crypt32.CryptProtectData(
        ctypes.byref(inp), None, None, None, None, 0x1, ctypes.byref(out)
    ):
        raise RuntimeError("DPAPI encryption failed")
    result = ctypes.string_at(out.pbData, out.cbData)
    ctypes.windll.kernel32.LocalFree(out.pbData)
    return result


def _dpapi_decrypt(data: bytes) -> bytes:
    if os.name != "nt":
        return data
    buf = ctypes.create_string_buffer(data)
    inp = _DpapiBlob(ctypes.sizeof(buf), buf)
    out = _DpapiBlob()
    if not ctypes.windll.crypt32.CryptUnprotectData(
        ctypes.byref(inp), None, None, None, None, 0x1, ctypes.byref(out)
    ):
        raise RuntimeError("DPAPI decryption failed")
    result = ctypes.string_at(out.pbData, out.cbData)
    ctypes.windll.kernel32.LocalFree(out.pbData)
    # Profiles saved by older versions carry a trailing NUL byte
    return result[:-1] if result.endswith(b"\x00") else result


# ---------------------------------------------------------------------------
# yt-dlp output parsing
# ---------------------------------------------------------------------------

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


def _keep_awake(on: bool) -> None:
    """Ask Windows not to sleep while downloads run (per calling thread)."""
    if os.name != "nt":
        return
    try:
        ES_CONTINUOUS, ES_SYSTEM_REQUIRED = 0x80000000, 0x00000001
        ctypes.windll.kernel32.SetThreadExecutionState(
            ES_CONTINUOUS | ES_SYSTEM_REQUIRED if on else ES_CONTINUOUS)
    except Exception:
        pass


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


# ---- archive lookup (Find YouTube Video, by TheTechRobo) ---------------------------------------
# Only a video ID is ever sent, and only after the user presses a button. Nothing is downloaded
# from an archive. The service is free and publishes no rate limits, so lookups are spaced out.
ARCHIVE_API       = "https://findyoutubevideo.thetechrobo.ca/api/v5/"
ARCHIVE_GAP       = 1.5                 # seconds between two requests to the service
ARCHIVE_TIMEOUT   = 20
ARCHIVE_FOUND_TTL = 30 * 24 * 3600      # a found result is trusted this long
ARCHIVE_NONE_TTL  = 24 * 3600           # "nothing found" goes stale fast: archives keep growing
ARCHIVE_MAX_KEPT  = 500

_YT_ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")
_YT_URL_RE = re.compile(
    r"^https?://(?:www\.|m\.|music\.)?(?:youtube\.com/(?:watch\?(?:[^#]*&)?v=|shorts/|embed/|live/|v/)|youtu\.be/)"
    r"([A-Za-z0-9_-]{11})(?![A-Za-z0-9_-])", re.I)
_GONE_RULES = [
    ("private",    re.compile(r"Private video|Video is private|This video is private", re.I)),
    ("terminated", re.compile(r"account .*terminated|channel .*terminated|account associated .* is closed", re.I)),
    ("removed",    re.compile(r"has been removed|removed by the uploader|been deleted|video (is )?no longer available|"
                              r"Video unavailable|This video is unavailable|This video isn't available any more", re.I)),
]
# Looks like "gone" but is something else (a restriction, not a disappearance): never offer a lookup for these.
_NOT_GONE_RE = re.compile(r"blocked it|copyright|not available in your country|geo|age.?restricted|confirm your age|"
                          r"Sign in to confirm|not a bot|members.only|Join this channel|HTTP Error 429|"
                          r"live event will begin|Premieres in", re.I)


def youtube_id(url: str) -> str:
    """The 11-character video ID of a YouTube link, or '' (also for IDs that aren't YouTube's)."""
    m = _YT_URL_RE.match((url or "").strip())
    return m.group(1) if m else ""


def gone_kind(text: str) -> str:
    """private | removed | terminated when a yt-dlp error says the video no longer exists, else ''."""
    t = text or ""
    if not t or _NOT_GONE_RE.search(t):
        return ""
    for kind, rx in _GONE_RULES:
        if rx.search(t):
            return kind
    return ""


def _archive_summarise(vid: str, data: dict) -> dict:
    """Boil the service's answer down to what the sheet shows. Unknown or missing fields count as absent."""
    if not isinstance(data, dict):
        raise ValueError("The lookup service sent something unexpected.")
    if str(data.get("status", "")).startswith("bad"):
        raise ValueError("That isn't a valid video ID.")
    keys = data.get("keys")
    if not isinstance(keys, list):
        raise ValueError("The lookup service sent something unexpected.")
    services, nothing, errors = [], 0, 0
    for k in keys:
        if not isinstance(k, dict):
            continue
        links = []
        for a in (k.get("available") or []):
            if not isinstance(a, dict):
                continue
            u = str(a.get("url") or "")
            if not re.match(r"^https?://", u, re.I):
                continue
            links.append({"url": u[:600], "title": str(a.get("title") or "")[:140], "note": str(a.get("note") or "")[:200]})
        found = bool(k.get("archived")) or bool(links)
        if k.get("error") and not found:
            errors += 1
            continue
        if not found:
            nothing += 1
            continue
        tags = ["Info only" if k.get("metaonly") else "Video copy"]
        if k.get("comments"):
            tags.append("Comments")
        services.append({"name": str(k.get("name") or "Unknown")[:60], "tags": tags,
                         "note": str(k.get("note") or "")[:240], "links": links[:6],
                         "updated": str(k.get("lastupdated") or "")[:40]})
    copies = sum(1 for sv in services if "Video copy" in sv["tags"])
    return {"id": vid, "services": services, "nothing": nothing, "errors": errors, "copies": copies,
            "state": "copy" if copies else "info" if services else "none"}


_SPEED_BPS_RE = re.compile(r"([\d.]+)\s*([KMGT]?)i?B/s", re.I)
_FILE_PRINT_RE = re.compile(r"^YKFILE\|(.+)$")


def _parse_ykfile(line: str) -> tuple:
    """(path, height, ext) from 'YKFILE|<path>|<height>|<ext>'; older/shorter lines give just the path."""
    body = line.split("|", 1)[1].strip()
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
    (re.compile(r"This video is unavailable", re.I), "Unavailable",
     "Video unavailable: may be geo-blocked, deleted, or private.", False),
    (re.compile(r"(Video|Content) is private", re.I), "Private",
     "Private content: you need to be authorised to view it.", True),
    (re.compile(r"ffmpeg.*not found|No such file.*ffmpeg|ffprobe.*not found", re.I), "ffmpeg missing",
     "ffmpeg not found: install it or point Yanky to it in the Requirements check.", False),
    (re.compile(r"Unsupported URL", re.I), "Unsupported URL",
     "URL not supported: yt-dlp has no extractor for this site.", False),
]

def _is_twitter_url(url: str) -> bool:
    """x.com, twitter.com and the fixupx/fxtwitter/vxtwitter mirrors (see DOMAIN_ALIASES)."""
    return _canon_domain(_host_of(url)) == "x.com"


# ---------------------------------------------------------------------------
# Cookies: sites Yanky can sign in to, and cookies.txt reading/writing
# ---------------------------------------------------------------------------

# Sites with a one-click "Sign in" button. "auth" lists cookies that only exist
# while you're logged in, used to tell "signed in" apart from "just visited".
SIGNIN_SITES: dict[str, dict] = {
    "youtube": {
        "label": "YouTube", "domains": "youtube.com",
        "login_url": "https://accounts.google.com/ServiceLogin?service=youtube"
                     "&continue=https%3A%2F%2Fwww.youtube.com%2F",
        "check_url": "https://www.youtube.com/",
        "auth": ["SAPISID", "__Secure-3PSID", "__Secure-1PSID"],
    },
    "x": {
        "label": "X", "domains": "x.com",
        "login_url": "https://x.com/i/flow/login",
        "check_url": "https://x.com/home",
        "auth": ["auth_token"],
    },
    "instagram": {
        "label": "Instagram", "domains": "instagram.com",
        "login_url": "https://www.instagram.com/accounts/login/",
        "check_url": "https://www.instagram.com/",
        "auth": ["sessionid"],
    },
}

# Links on these hosts use another site's cookies (youtu.be → youtube.com, etc.)
DOMAIN_ALIASES: dict[str, str] = {
    "youtu.be": "youtube.com", "youtube-nocookie.com": "youtube.com",
    "twitter.com": "x.com", "fixupx.com": "x.com", "fxtwitter.com": "x.com",
    "vxtwitter.com": "x.com", "instagr.am": "instagram.com",
}

_MAX_COOKIE_FILE = 5 * 1024 * 1024


@functools.lru_cache(maxsize=1024)
def _registrable(host: str) -> str:
    """'www.music.youtube.com' -> 'youtube.com', 'bbc.co.uk' stays 'bbc.co.uk'."""
    host = (host or "").lower().strip().strip(".").removeprefix("www.")
    parts = host.split(".")
    if len(parts) >= 3 and len(parts[-1]) == 2 and parts[-2] in ("co", "com", "net", "org", "ac", "gov", "edu"):
        return ".".join(parts[-3:])
    return ".".join(parts[-2:]) if len(parts) >= 2 else host


def _canon_domain(host: str) -> str:
    reg = _registrable(host)
    return DOMAIN_ALIASES.get(reg, reg)


@functools.lru_cache(maxsize=1024)
def _site_for_domain(domain: str) -> Optional[str]:
    canon = _canon_domain(domain)
    for key, site in SIGNIN_SITES.items():
        if canon in [d.strip() for d in site["domains"].split(",")]:
            return key
    return None


@functools.lru_cache(maxsize=2048)
def _host_of(url: str) -> str:
    try:
        return urlparse(url).netloc.lower().split("@")[-1].split(":")[0]
    except Exception:
        return ""


def _expiry_to_epoch(value) -> int:
    """Cookie expiry (epoch number or an HTTP date string) -> epoch seconds, 0 = session cookie."""
    if value in (None, "", 0):
        return 0
    if isinstance(value, (int, float)):
        return int(value) if value > 315532800 else 0  # before 1980 = session / unset
    year = re.search(r"\b(\d{4})\b", str(value))
    if year and int(year.group(1)) < 1971:  # .NET "no expiry" is year 0001
        return 0
    try:
        import email.utils
        ts = int(email.utils.parsedate_to_datetime(str(value)).timestamp())
        return ts if ts > 315532800 else 0
    except Exception:
        return 0


def parse_netscape(text: str) -> list[dict]:
    """Read a Netscape/Mozilla cookies.txt (the format yt-dlp and browser extensions use)."""
    cookies = []
    for raw in text.splitlines():
        line = raw.strip("\r\n")
        httponly = False
        if line.startswith("#HttpOnly_"):
            line, httponly = line[len("#HttpOnly_"):], True
        if not line.strip() or line.startswith("#"):
            continue
        parts = line.split("\t")
        if len(parts) < 7:
            continue
        domain, _flag, path, secure, expires, name = parts[:6]
        value = "\t".join(parts[6:])
        try:
            exp = int(float(expires))
        except ValueError:
            exp = 0
        cookies.append({"domain": domain.strip(), "path": path or "/", "secure": secure.upper() == "TRUE",
                        "expires": exp, "name": name, "value": value, "httponly": httponly})
    return cookies


def write_netscape(cookies: list[dict]) -> str:
    lines = ["# Netscape HTTP Cookie File", "# Saved by Yanky", ""]
    for c in cookies:
        domain = c["domain"]
        prefix = "#HttpOnly_" if c.get("httponly") else ""
        lines.append("\t".join([
            prefix + domain, "TRUE" if domain.startswith(".") else "FALSE", c.get("path") or "/",
            "TRUE" if c.get("secure") else "FALSE", str(int(c.get("expires") or 0)),
            c["name"], c.get("value", ""),
        ]))
    return "\n".join(lines) + "\n"


def analyze_cookies(cookies: list[dict]) -> dict:
    """What a set of cookies is for, and whether it looks signed in."""
    counts: dict[str, int] = {}
    for c in cookies:
        reg = _registrable(c["domain"])
        if reg:
            counts[reg] = counts.get(reg, 0) + 1
    domains = sorted(counts, key=lambda d: -counts[d])
    site_key = next((k for k in (_site_for_domain(d) for d in domains) if k), None)
    site = SIGNIN_SITES.get(site_key) if site_key else None
    auth, expires_at = None, None
    if site:
        site_domains = {d.strip() for d in site["domains"].split(",")}
        auth_cookies = [c for c in cookies if c["name"] in site["auth"] and c.get("value")
                        and _canon_domain(c["domain"]) in site_domains]
        auth = bool(auth_cookies)
        exps = [c["expires"] for c in auth_cookies if c.get("expires")]
        expires_at = min(exps) if exps else None
        # Put the site's own domain first so the profile name/domains make sense
        main = site["domains"].split(",")[0].strip()
        domains = [main] + [d for d in domains if d != main and _canon_domain(d) != main]
    name = site["label"] if site else (domains[0] if domains else "")
    return {"count": len(cookies), "domains": domains, "site": site_key,
            "name": name, "auth": auth, "expires_at": expires_at}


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
                  item_url: Optional[str] = None, cookies_path: Optional[str] = None) -> list[str]:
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
        outtmpl = os.path.join(job.out_dir, f"%(title)s [{quality_tag}].%(ext)s")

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
    cmd += ["--print", "after_move:YKFILE|%(filepath)s|%(height)s|%(ext)s"]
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


# ---------------------------------------------------------------------------
# Download job
# ---------------------------------------------------------------------------

def _kill_tree(pr: subprocess.Popen) -> None:
    """Stop a process and everything it started (yt-dlp leaves ffmpeg behind otherwise)."""
    if os.name == "nt":
        try:
            subprocess.run(["taskkill", "/PID", str(pr.pid), "/T", "/F"], capture_output=True,
                           timeout=8, creationflags=0x08000000)
            if pr.poll() is not None:
                return
        except Exception:
            pass
    try:
        pr.terminate()
    except Exception:
        pass


_EXPLORER_PS = r"""
$t = $env:YANKY_PATH
$isf = Test-Path -LiteralPath $t -PathType Leaf
$dir = if ($isf) { Split-Path -Parent $t } else { $t }
$dir = $dir.TrimEnd('\').ToLower()
$sh = New-Object -ComObject Shell.Application
foreach ($w in $sh.Windows()) {
  try { $p = $w.Document.Folder.Self.Path } catch { continue }
  if ($p -and $p.TrimEnd('\').ToLower() -eq $dir) {
    if ($isf) { $it = $w.Document.Folder.ParseName((Split-Path -Leaf $t)); if ($it) { $w.Document.SelectItem($it, 29) } }
    $w.HWND; break
  }
}
"""


def _reveal_path(path: str) -> None:
    """Show a file or folder in Explorer, reusing a window that already has that folder open
    (select the file, bring the window forward, flash it if Windows won't let us focus it).
    Opens a new window only when none is showing the folder."""
    if os.name != "nt":
        subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open",
                          path if os.path.isdir(path) else os.path.dirname(path)])
        return
    hwnd = 0
    try:
        env = dict(os.environ, YANKY_PATH=os.path.normpath(path))
        out = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", _EXPLORER_PS],
                             capture_output=True, text=True, timeout=5, env=env,
                             creationflags=0x08000000).stdout.strip()
        hwnd = int(out.split()[0]) if out else 0
    except Exception:
        hwnd = 0
    if hwnd:
        try:
            u = ctypes.windll.user32
            if u.IsIconic(hwnd):
                u.ShowWindow(hwnd, 9)           # SW_RESTORE
            if not u.SetForegroundWindow(hwnd):  # Windows refused to steal focus: flash instead
                class _FW(ctypes.Structure):
                    _fields_ = [("cbSize", ctypes.c_uint), ("hwnd", ctypes.c_void_p), ("dwFlags", ctypes.c_uint),
                                ("uCount", ctypes.c_uint), ("dwTimeout", ctypes.c_uint)]
                u.FlashWindowEx(ctypes.byref(_FW(ctypes.sizeof(_FW), hwnd, 15, 3, 0)))
            return
        except Exception:
            pass
    if os.path.isfile(path):
        subprocess.Popen(["explorer", "/select,", os.path.normpath(path)])
    else:
        os.startfile(path)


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
            "id": self.id, "url": self.url, "title": self.title, "state": self.state,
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


# ---------------------------------------------------------------------------
# The engine + JavaScript API
#
# pywebview exposes every public method of this object to the page as
# window.pywebview.api.<name>(...). Everything internal starts with "_"
# so it stays hidden from JavaScript.
# ---------------------------------------------------------------------------

class Api:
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

    # ======================================================================
    # JavaScript API: state
    # ======================================================================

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

    # ======================================================================
    # JavaScript API: settings
    # ======================================================================

    def _sub_args(self, job: DownloadJob) -> list:
        """yt-dlp options for the video's own captions and chapters. Video only; audio ignores them.
        Embed-only drops the caption files afterwards; 'file' and 'both' keep them as .srt next to the video."""
        if job.audio_only:
            return []
        st, a = self._settings, []
        if st.get("subs_enabled"):
            mode = st.get("subs_mode", "embed")
            a += ["--write-subs", "--sub-langs", st.get("subs_langs") or "en", "--sub-format", "srt/best"]
            if st.get("subs_auto"):
                a.append("--write-auto-subs")
            if mode in ("file", "both"):
                a += ["--convert-subs", "srt"]
            if mode in ("embed", "both"):
                a.append("--embed-subs")
            if mode == "embed":
                a += ["--compat-options", "no-keep-subs"]
        if st.get("chapters_embed"):
            a.append("--embed-chapters")
        return a

    def set_setting(self, key: str, value) -> dict:
        if key not in SETTINGS_DEFAULTS or key in ("cookie_profiles", "pinned_categories", "quick_parts"):
            return {"ok": False, "error": f"Unknown setting: {key}"}
        default = SETTINGS_DEFAULTS[key]
        if isinstance(default, bool):
            value = bool(value)
        elif isinstance(default, str):
            value = str(value or "")
        if key == "preferred_quality" and value not in QUALITY_OPTIONS[1:]:
            return {"ok": False, "error": "Invalid quality"}
        if key == "cookies_browser" and value not in BROWSER_OPTIONS:
            return {"ok": False, "error": "Invalid browser"}
        if key == "paste_flow" and value not in ("now", "review", "hold"):
            return {"ok": False, "error": "Invalid choice"}
        if key == "audio_format" and value not in AUDIO_FORMATS:
            return {"ok": False, "error": "Invalid audio format"}
        if key == "audio_quality" and value not in AUDIO_QUALITIES:
            return {"ok": False, "error": "Invalid audio quality"}
        if key == "subs_mode" and value not in ("embed", "file", "both"):
            return {"ok": False, "error": "Invalid choice"}
        if key == "subs_langs":
            toks = [c for c in re.split(r"[\s,;]+", value) if c]
            codes = [c for c in toks if re.fullmatch(r"[A-Za-z]{2,3}(-[A-Za-z0-9]{2,8})*", c) and c.lower() != "all"]
            if not codes or len(codes) != len(toks):
                return {"ok": False, "error": "Use language codes such as en or ms, separated by commas."}
            value = ",".join(dict.fromkeys(c for c in codes[:8]))
        if key == "playlist_workers":
            try:
                value = max(1, min(PLAYLIST_WORKERS_MAX, int(value)))
            except (TypeError, ValueError):
                return {"ok": False, "error": "Invalid number"}
        changed = self._settings.get(key) != value
        self._settings[key] = value
        sec = SETTING_SECTION.get(key)
        if changed and sec and sec not in self._settings.get("pinned_categories", []):
            counts = dict(self._cache.get("nudge_counts") or {})
            counts[sec] = counts.get(sec, 0) + 1
            self._cache_update(nudge_counts=counts)
        # Always-max and always-preferred are mutually exclusive
        if key == "always_max" and value:
            self._settings["always_preferred"] = False
        if key == "always_preferred" and value:
            self._settings["always_max"] = False
        self._save_settings()
        return {"ok": True, "settings": self._public_settings()}

    def set_quality_override(self, mode: str) -> dict:
        """mode: 'off' | 'max' | 'preferred'"""
        self._settings["always_max"] = mode == "max"
        self._settings["always_preferred"] = mode == "preferred"
        self._save_settings()
        return {"ok": True, "settings": self._public_settings()}

    def set_session(self, key: str, value) -> dict:
        if key == "quality" and value in QUALITY_OPTIONS:
            self._session["quality"] = value
        elif key in ("audio_only", "playlist"):
            self._session[key] = bool(value)
        return dict(self._session)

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

    def dismiss_subs_intro(self) -> dict:
        """The one-time 'subtitles and chapters' note, shown after the first video download."""
        self._cache_update(subs_intro_seen=True)
        self._settings_rev += 1
        return {"ok": True, "settings": self._public_settings()}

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

    def _nudge(self) -> str:
        """A Settings section the user keeps changing but hasn't pinned (asked about once)."""
        done = set(self._cache.get("nudged") or [])
        for sec, n in (self._cache.get("nudge_counts") or {}).items():
            if n >= NUDGE_AFTER and sec not in done and sec not in self._settings.get("pinned_categories", []):
                return sec
        return ""

    def answer_nudge(self, section: str, pin: bool) -> dict:
        done = list(self._cache.get("nudged") or [])
        if section not in done:
            done.append(section)
        self._cache_update(nudged=done)
        if pin and section in CATEGORY_KEYS and section not in self._settings["pinned_categories"]:
            self.toggle_pin(section)
        return {"ok": True, "state": self.get_state()}

    def dismiss_tip(self) -> dict:
        self._cache_update(tip_dismissed=True)
        return {"ok": True}

    def apply_style(self, style: str) -> dict:
        """Welcome screen 2: pick a starting point. Everything stays changeable in Settings."""
        preset = STYLE_PRESETS.get(style)
        if not preset:
            return {"ok": False}
        self._settings["paste_flow"] = preset["paste_flow"]
        self._settings["quick_parts"] = list(preset["quick_parts"])
        pins = [k for k in self._settings.get("pinned_categories", []) if k != "download"]
        self._settings["pinned_categories"] = ["download"] + pins
        self._save_settings()
        return {"ok": True, "settings": self._public_settings()}

    def toggle_quick_part(self, key: str) -> dict:
        """Show / hide one part of the Download block on the main screen (Customize popover)."""
        if key not in QUICK_PARTS:
            return {"ok": False}
        parts = list(self._settings.get("quick_parts", []))
        if key in parts:
            parts.remove(key)
        else:
            parts.append(key)
        self._settings["quick_parts"] = [k for k in QUICK_PARTS if k in parts]
        self._save_settings()
        return {"ok": True, "settings": self._public_settings()}

    def toggle_pin(self, key: str) -> dict:
        if key not in CATEGORY_KEYS:
            return {"ok": False}
        pins = list(self._settings.get("pinned_categories", []))
        if key in pins:
            pins.remove(key)
        else:
            pins.append(key)
        self._settings["pinned_categories"] = [k for k in CATEGORY_KEYS if k in pins]
        self._save_settings()
        return {"ok": True, "settings": self._public_settings()}

    def browse_folder(self) -> Optional[str]:
        path = self._dialog("folder")
        if path:
            self.set_setting("download_dir", path)
        return path

    def browse_cookie_file(self) -> Optional[str]:
        path = self._dialog("open", ("Text files (*.txt)", "All files (*.*)"))
        if path:
            self._picked_files.add(os.path.abspath(path))
        return path

    # ======================================================================
    # JavaScript API: cookie profiles
    #
    # Three ways in, easiest first:
    #   1. sign_in("youtube")  - log in inside a Yanky window; cookies are
    #      captured and saved by themselves (no extension, browser can stay open)
    #   2. drop or pick a cookies.txt - name and domains are filled in from it
    #   3. fallback browser / file (old behaviour, under "Advanced")
    # ======================================================================

    def inspect_cookie_file(self, path: str) -> dict:
        try:
            if os.path.getsize(path) > _MAX_COOKIE_FILE:
                return {"ok": False, "error": "That file is too big to be a cookies.txt."}
            with open(path, "rb") as fh:
                text = self._decode_cookie_bytes(fh.read())
        except Exception as e:
            return {"ok": False, "error": f"Couldn't read the file: {e}"}
        res = self._inspect_text(text)
        res["path"] = path
        res["file"] = os.path.basename(path)
        return res

    def inspect_cookie_text(self, text: str) -> dict:
        if not isinstance(text, str) or len(text) > _MAX_COOKIE_FILE:
            return {"ok": False, "error": "That file is too big to be a cookies.txt."}
        return self._inspect_text(text)

    def add_cookie_profile(self, name: str, domains: str, path: str) -> dict:
        path = (path or "").strip()
        if not path or not os.path.isfile(path):
            return {"ok": False, "error": "Select a valid cookies .txt file."}
        try:
            with open(path, "rb") as fh:
                text = self._decode_cookie_bytes(fh.read())
        except Exception as exc:
            return {"ok": False, "error": f"Couldn't read the file: {exc}"}
        res = self._store_profile(name, domains, text, source="file")
        if res.get("ok"):
            res["can_delete"] = self._is_deletable(path)
        return res

    def add_cookie_profile_text(self, name: str, domains: str, text: str) -> dict:
        if not isinstance(text, str) or len(text) > _MAX_COOKIE_FILE:
            return {"ok": False, "error": "That file is too big to be a cookies.txt."}
        return self._store_profile(name, domains, text, source="file")

    def import_plaintext_file(self, path: str) -> dict:
        """One click: turn a cookies .txt sitting next to Yanky into an encrypted profile."""
        if os.path.abspath(path) not in {os.path.abspath(p) for p in self._find_plaintext_cookie_files()}:
            return {"ok": False, "error": "That file isn't one of the cookie files next to Yanky."}
        info = self.inspect_cookie_file(path)
        if not info.get("ok"):
            return info
        res = self.add_cookie_profile(info["name"], info["domains_text"], path)
        if res.get("ok"):
            res["warning"] = info.get("warning", "")
        return res

    def delete_cookie_txt(self, path: str) -> dict:
        """Delete a plaintext cookies .txt after it was encrypted (user-clicked)."""
        if not self._is_deletable(path):
            return {"ok": False, "error": "Yanky only deletes cookie files it found or you picked."}
        try:
            os.remove(path)
        except Exception as e:
            return {"ok": False, "error": f"Couldn't delete it: {e}"}
        self._picked_files.discard(os.path.abspath(path))
        self._log(f"Deleted plaintext cookies file: {os.path.basename(path)}")
        self._compute_requirements()
        return {"ok": True}

    def remove_cookie_profile(self, index: int) -> dict:
        profiles = self._settings["cookie_profiles"]
        if 0 <= index < len(profiles):
            self._delete_managed_cookie_file(profiles[index].get("path", ""))
            removed = profiles.pop(index)
            self._save_settings()
            self._log(f"Cookie profile removed: {removed.get('name', '')}")
            self._compute_requirements()
        return {"ok": True, "settings": self._public_settings()}

    def clear_cookie_profiles(self) -> dict:
        for p in self._settings["cookie_profiles"]:
            self._delete_managed_cookie_file(p.get("path", ""))
        self._settings["cookie_profiles"] = []
        self._save_settings()
        self._compute_requirements()
        return {"ok": True, "settings": self._public_settings()}

    # --- in-app sign-in -----------------------------------------------------

    def sign_in(self, target: str, retry_job_id: int = 0) -> dict:
        """Open a login window for a known site ("youtube") or any URL."""
        if not self._window:
            return {"ok": False, "error": "Sign-in needs Yanky's window."}
        cur = self._signin
        if cur and cur["status"] in ("open", "saving"):
            return {"ok": False, "error": f"Finish or cancel the {cur['label']} sign-in first."}
        target = (target or "").strip()
        if target in SIGNIN_SITES:
            site = SIGNIN_SITES[target]
            key, label, url = target, site["label"], site["login_url"]
        else:
            url = target if target.startswith(("http://", "https://")) else "https://" + target
            host = _host_of(url)
            if "." not in host:
                return {"ok": False, "error": "Enter a site address, like example.com"}
            key = _site_for_domain(host)
            if key:
                site = SIGNIN_SITES[key]
                label, url = site["label"], site["login_url"]
            else:
                label = _registrable(host)
        import webview
        self._signin_seq += 1
        st = {"id": self._signin_seq, "site": key, "label": label, "url": url, "status": "open",
              "message": "", "retry_job": int(retry_job_id or 0), "profile": ""}
        try:
            win = webview.create_window(f"Sign in to {label} · Yanky", url=url, width=520, height=760)
            _icon_later(f"Sign in to {label} · Yanky")
        except Exception as e:
            return {"ok": False, "error": f"Couldn't open the sign-in window: {e}"}
        st["window"] = win
        win.events.closed += lambda: self._signin_closed(st)
        self._signin = st
        self._log(f"Sign-in window opened for {label}")
        if key:
            threading.Thread(target=self._signin_watch, args=(st,), daemon=True).start()
        return {"ok": True}

    def sign_in_done(self) -> dict:
        """'I'm signed in' button: save whatever the sign-in window has now."""
        st = self._signin
        if not st or st["status"] != "open":
            return {"ok": False, "error": "No sign-in is open."}
        cookies = self._collect_cookies(st["window"])
        if not cookies:
            st["message"] = "No cookies yet. Finish logging in, wait for the site to load, then try again."
            return {"ok": False, "error": st["message"]}
        site = SIGNIN_SITES.get(st["site"]) if st["site"] else None
        if site and not self._has_auth(site, cookies):
            st["message"] = (f"Doesn't look signed in to {site['label']} yet. Finish logging in until "
                             f"you see your account, then try again.")
            return {"ok": False, "error": st["message"]}
        self._finish_signin(st, cookies)
        return {"ok": st["status"] == "saved", "error": st["message"] if st["status"] != "saved" else ""}

    def sign_in_cancel(self) -> dict:
        st = self._signin
        if st and st["status"] == "open":
            st["status"] = "cancelled"
            self._destroy_later(st.get("window"))
        return {"ok": True}

    def refresh_profile(self, index: int) -> dict:
        """Re-read cookies from Yanky's saved sign-in session, without showing a window."""
        profiles = self._settings["cookie_profiles"]
        if not (0 <= index < len(profiles)):
            return {"ok": False, "error": "No such profile"}
        prof = profiles[index]
        if prof.get("source") != "signin":
            return {"ok": False, "error": "Only profiles made with Sign in can refresh themselves."}
        if prof.get("name") in self._refreshing:
            return {"ok": True}

        def run():
            ok = self._refresh_profile_blocking(prof)
            self._log(f"{prof.get('name')}: " + ("sign-in refreshed" if ok else "signed out, sign in again"))
        threading.Thread(target=run, daemon=True).start()
        return {"ok": True}

    # ======================================================================
    # JavaScript API: queue
    # ======================================================================

    @staticmethod
    def _check_url(url: str) -> str:
        if not url:
            return "Paste a link first."
        if not url.startswith(("http://", "https://")):
            return "That doesn't look like a link (needs http:// or https://)."
        return ""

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

    def _lib_record(self, url: str, path: str, height: int, ext: str, audio: bool, audio_format: str, title: str) -> None:
        if not path or not os.path.isfile(path):
            return
        entry = {"path": path, "title": title or os.path.basename(path), "audio": bool(audio),
                 "height": 0 if audio else int(height or 0), "fmt": (audio_format if audio and audio_format != "original" else ext) or "",
                 "at": int(time.time())}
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

    def clear_log(self) -> dict:
        with self._log_lock:
            self._log_entries.clear()
            self._log_file_lines.clear()
            try:
                with open(self._log_path, "w", encoding="utf-8"):
                    pass
            except Exception:
                pass
        return {"ok": True}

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

    # ======================================================================
    # JavaScript API: requirements, installs, updates
    # ======================================================================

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
                "update_available": installed != latest}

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

    # ======================================================================
    # Internals: settings, log, queue persistence
    # ======================================================================

    def _public_settings(self) -> dict:
        s = dict(self._settings)
        s["nudge"] = self._nudge()
        s["update"] = self._update_summary()
        s["tip_open"] = not self._cache.get("tip_dismissed")
        s["subs_intro"] = not self._cache.get("subs_intro_seen")
        s["cookie_profiles"] = [
            {"name": p.get("name", ""), "domains": p.get("domains", ""),
             "encrypted": p.get("path", "").endswith(".bin"),
             "file": os.path.basename(p.get("path", "")),
             "exists": os.path.isfile(p.get("path", "")),
             "source": p.get("source", "file"), "site": p.get("site", ""),
             "captured_at": p.get("captured_at"), "auth": p.get("auth"),
             "expires_at": p.get("expires_at"), "count": p.get("count"),
             "refreshing": p.get("name", "") in self._refreshing}
            for p in self._settings["cookie_profiles"]
        ]
        return s

    def _load_settings(self) -> None:
        try:
            with open(self._settings_path, encoding="utf-8") as f:
                saved = json.load(f)
        except Exception:
            return
        if not isinstance(saved, dict):
            return
        for k, default in SETTINGS_DEFAULTS.items():
            if k in saved and isinstance(saved[k], type(default)):
                self._settings[k] = saved[k]
        # Old saves may list the removed "mobile" category
        self._settings["pinned_categories"] = [
            k for k in CATEGORY_KEYS if k in self._settings.get("pinned_categories", [])
        ]
        self._settings["cookie_profiles"] = list(self._settings["cookie_profiles"])
        self._settings["quick_parts"] = [k for k in QUICK_PARTS if k in self._settings.get("quick_parts", [])]
        if self._settings["quick_parts"] == ["mode", "quality"]:
            # the first "Just download things" preset left Audio mode with no options to show
            self._settings["quick_parts"] = ["mode", "quality", "audio_format"]
        if self._settings["paste_flow"] not in ("now", "review"):
            self._settings["paste_flow"] = "now"
        self._settings["playlist_workers"] = max(1, min(PLAYLIST_WORKERS_MAX, self._settings["playlist_workers"]))
        if self._settings["audio_format"] not in AUDIO_FORMATS:
            self._settings["audio_format"] = "mp3"
        if self._settings["audio_quality"] not in AUDIO_QUALITIES:
            self._settings["audio_quality"] = "auto"

    def _save_settings(self) -> None:
        self._settings_rev += 1
        try:
            _atomic_write_json(self._settings_path, {k: self._settings[k] for k in SETTINGS_DEFAULTS})
        except Exception:
            pass

    def _load_log_history(self) -> None:
        try:
            with open(self._log_path, "r", encoding="utf-8") as f:
                self._log_file_lines = collections.deque(f.readlines()[:_LOG_MAX_LINES], maxlen=_LOG_MAX_LINES)
        except Exception:
            self._log_file_lines = collections.deque(maxlen=_LOG_MAX_LINES)
        for line in reversed(list(self._log_file_lines)[:150]):
            self._push_log_entry(line.rstrip("\n"), history=True)
        self._log("---- new session ----")

    def _push_log_entry(self, line: str, history: bool = False) -> None:
        m = re.match(r"^\[(\d\d:\d\d:\d\d)\] (.*)$", line)
        ts, text = (m.group(1), m.group(2)) if m else ("", line)
        if PERCENT_RE.search(text):
            kind = "progress"
        elif "⚠" in text or "Exited with code" in text or "Failed" in text or "Error" in text:
            kind = "error"
        elif re.search(r"(^|\s)Done: ", text):
            kind = "done"
        else:
            kind = "info"
        self._log_seq += 1
        self._log_entries.append({"seq": self._log_seq, "ts": ts, "text": text,
                                  "kind": kind, "history": history})

    def _log(self, message: str) -> None:
        timestamp = datetime.datetime.now().strftime("%H:%M:%S")
        line = f"[{timestamp}] {message}"
        with self._log_lock:
            self._push_log_entry(line)
            self._log_file_lines.appendleft(line + "\n")
            if self._log_dirty:
                return
            self._log_dirty = True
        # Many lines arrive per second while playlists download: write the file once a second, not once a line
        t = threading.Timer(1.0, self._flush_log)
        t.daemon = True
        t.start()

    def _flush_log(self) -> None:
        with self._log_lock:
            self._log_dirty = False
            lines = list(self._log_file_lines)
        try:
            _atomic_write_text(self._log_path, "".join(lines))
        except Exception:
            pass

    def _job_log(self, job: DownloadJob, message: str) -> None:
        self._log(f"#{job.id} {message}")

    def _save_queue(self) -> None:
        with self._lock:
            items = [{
                "url": j.url, "quality": j.quality, "audio_only": j.audio_only,
                "out_dir": j.out_dir, "embed_thumbnail": j.embed_thumbnail,
                "folder_on": j.folder_on, "sub": j.sub,
                "cookies_browser": j.cookies_browser, "cookies_path": j.cookies_path,
                "playlist": j.playlist, "audio_format": j.audio_format, "audio_quality": j.audio_quality,
                "title": j.title, "state": j.state,
                "percent": j.percent, "final_path": j.final_path,
                "already_downloaded": j.already_downloaded, "dup_note": j.dup_note,
                "hold_sizes": j.hold_sizes, "hold_ready": j.hold_ready, "referer": j.referer,
                "items": {str(i): [it["s"], it["t"], it.get("q", ""), it.get("f", "")] for i, it in j.items.items()},
                "item_urls": {str(i): u for i, u in j.item_urls.items()},
                "playlist_total": j.playlist_total,
            } for j in self._jobs.values()]
        try:
            _atomic_write_json(self._queue_path, items)
        except Exception:
            pass

    def _save_queue_soon(self) -> None:
        """Coalesced save for the many small updates a playlist makes (at most one a second)."""
        with self._save_lock:
            if self._save_pending:
                return
            self._save_pending = True

        def later() -> None:
            time.sleep(1.0)
            with self._save_lock:
                self._save_pending = False
            self._save_queue()
        threading.Thread(target=later, daemon=True).start()

    def _load_queue(self) -> None:
        try:
            with open(self._queue_path, encoding="utf-8") as f:
                saved = json.load(f)
        except Exception:
            return
        requeue = {"queued", "resolving", "downloading"}
        labels = {"done": "Done", "error": "Error", "cancelled": "Cancelled", "paused": "Paused", "held": "On hold"}
        if not isinstance(saved, list):
            self._log("The saved queue wasn't readable, so it was ignored.")
            return
        for item in saved:
            try:
                self._restore_job(item, requeue, labels)
            except Exception as e:      # one bad entry must never stop Yanky from opening
                self._log(f"Skipped an unreadable queue entry ({type(e).__name__}).")

    def _restore_job(self, item, requeue: set, labels: dict) -> None:
        if not isinstance(item, dict) or not item.get("url"):
            return
        cb = item.get("cookies_browser", "")
        job = DownloadJob(
            url=item["url"], quality=item.get("quality", "Best"),
            audio_only=item.get("audio_only", False),
            out_dir=item.get("out_dir", self._settings["download_dir"]),
            embed_thumbnail=item.get("embed_thumbnail", False),
            cookies_browser="" if cb == "None" else cb,
            cookies_path=item.get("cookies_path", ""),
            playlist=item.get("playlist", False),
            audio_format=item.get("audio_format", "mp3"), audio_quality=item.get("audio_quality", "auto"),
        )
        job.folder_on          = bool(item.get("folder_on", False))
        job.sub                = str(item.get("sub") or "")
        job.title              = item.get("title")
        job.already_downloaded = item.get("already_downloaded", False)
        job.dup_note           = str(item.get("dup_note") or "")
        job.hold_sizes         = item.get("hold_sizes") if isinstance(item.get("hold_sizes"), dict) else {}
        job.hold_ready         = bool(item.get("hold_ready"))
        job.referer            = str(item.get("referer") or "")
        job.percent            = item.get("percent", 0.0)
        job.final_path         = item.get("final_path")
        job.playlist_total     = item.get("playlist_total", 0)
        for k, v in (item.get("items") or {}).items():
            try:
                job.items[int(k)] = {"s": v[0] if v[0] in ("done", "skipped") else "pending", "t": v[1]}
                if len(v) > 2 and v[2]:
                    job.items[int(k)]["q"] = v[2]
                if len(v) > 3 and v[3]:
                    job.items[int(k)]["f"] = v[3]
            except (ValueError, IndexError, TypeError):
                pass
        for k, u in (item.get("item_urls") or {}).items():
            try:
                job.item_urls[int(k)] = str(u)
            except (ValueError, TypeError):
                pass
        state = item.get("state", "queued")
        job.state = "queued" if state in requeue else state
        if job.state == "done":
            if job.already_downloaded:
                job.status = "Already downloaded"
            else:
                job.status = "Done"
                if job.final_path:
                    try:
                        job.final_size = _fmt_size(os.path.getsize(job.final_path))
                    except OSError:
                        pass
        else:
            job.status = labels.get(job.state, "Queued")
        with self._lock:
            self._jobs[job.id] = job
        if job.state == "queued":
            self._job_queue.put(job)
            self._log(f"Restored: {job.title or job.url}")

    # ======================================================================
    # Internals: cookies, quality, ffmpeg, pip
    # ======================================================================

    def _delete_managed_cookie_file(self, path: str) -> None:
        """Delete an encrypted profile file only if it lives in Yanky's own cookies folder."""
        try:
            if path and os.path.isfile(path) and \
                    os.path.commonpath([os.path.abspath(path), self._cookies_dir]) == self._cookies_dir:
                os.remove(path)
        except Exception:
            pass

    def _find_plaintext_cookie_files(self) -> list[str]:
        """Netscape-format cookie .txt files sitting in the app folder."""
        found = []
        for path in glob.glob(os.path.join(_APP_DIR, "*.txt")):
            try:
                with open(path, "r", encoding="utf-8", errors="ignore") as fh:
                    head = fh.read(4096)
            except Exception:
                continue
            if "Netscape HTTP Cookie File" in head or re.search(r"\t(TRUE|FALSE)\t/", head):
                found.append(path)
        return sorted(found)

    def _decrypt_cookies_to_temp(self, encrypted_path: str) -> str:
        with open(encrypted_path, "rb") as fh:
            plaintext = _dpapi_decrypt(fh.read())
        # Re-encode UTF-16 exports to UTF-8 so yt-dlp reads every cookie line.
        if plaintext[:2] in (b'\xff\xfe', b'\xfe\xff') or (len(plaintext) > 1 and plaintext[1] == 0):
            for enc in ("utf-16", "utf-16-le", "utf-16-be"):
                try:
                    plaintext = plaintext.decode(enc).encode("utf-8")
                    break
                except (UnicodeDecodeError, ValueError):
                    continue
        fd, tmp = tempfile.mkstemp(suffix=".txt", prefix="yanky_ck_")
        os.close(fd)
        try:
            with open(tmp, "wb") as fh:
                fh.write(plaintext)
        except Exception:
            try:
                os.remove(tmp)
            except Exception:
                pass
            raise
        return tmp

    def _resolve_cookies(self, url: str) -> tuple[str, str]:
        """(cookies_browser, cookies_path): matching profile > fallback file > fallback browser."""
        profile = self._profile_for_url(url)
        if profile:
            path = profile.get("path", "").strip()
            if path and os.path.isfile(path):
                return ("", path)
        global_path = self._settings["cookies_path"].strip()
        if global_path:
            return ("", global_path)
        cb = self._settings["cookies_browser"]
        if cb and cb != "None":
            return (cb, "")
        return ("", "")

    def _effective_quality(self, per_item: str) -> str:
        if self._settings["always_max"]:
            return "Best"
        if self._settings["always_preferred"]:
            return self._settings["preferred_quality"]
        return per_item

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
    def _fetch_latest_ytdlp() -> Optional[str]:
        try:
            with urllib.request.urlopen("https://pypi.org/pypi/yt-dlp/json", timeout=8) as r:
                return json.loads(r.read())["info"]["version"]
        except Exception:
            return None

    # ======================================================================
    # Internals: saved check results (yanky_cache.json)
    #
    # The cheap checks (is a package importable, does a file exist) run every
    # time because they take milliseconds. The slow ones are remembered:
    #   - newest yt-dlp on PyPI: asked at most once a day, in the background
    #   - "ffmpeg -version" / "ffprobe -version": run once, then trusted until
    #     the exe changes (path, size or date) or a week passes
    #   - first-run done, which problems were already shown, hidden warnings
    # ======================================================================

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
        elif latest and latest != ytv:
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

    # ======================================================================
    # Internals: cookie profiles and in-app sign-in
    # ======================================================================

    @staticmethod
    def _decode_cookie_bytes(data: bytes) -> str:
        if data[:2] in (b"\xff\xfe", b"\xfe\xff") or (len(data) > 1 and data[1] == 0):
            for enc in ("utf-16", "utf-16-le", "utf-16-be"):
                try:
                    return data.decode(enc)
                except (UnicodeDecodeError, ValueError):
                    continue
        return data.decode("utf-8-sig", errors="replace")

    def _inspect_text(self, text: str) -> dict:
        cookies = parse_netscape(text)
        if not cookies:
            stripped = text.lstrip()
            hint = (" It looks like JSON: export as \"Netscape\" / cookies.txt instead."
                    if stripped.startswith(("[", "{")) else "")
            return {"ok": False, "error": "No cookies found in that file." + hint}
        a = analyze_cookies(cookies)
        site = SIGNIN_SITES.get(a["site"]) if a["site"] else None
        warning = ""
        if site and a["auth"] is False:
            warning = (f"This file has {site['label']} cookies but no sign-in ones: it was probably "
                       f"exported while signed out. It may not help.")
        elif a["expires_at"] and a["expires_at"] < time.time():
            warning = "The sign-in cookies in this file have already expired."
        domains_text = site["domains"] if site else ", ".join(a["domains"][:4])
        return {"ok": True, **a, "domains_text": domains_text, "warning": warning}

    def _is_deletable(self, path: str) -> bool:
        ap = os.path.abspath(path or "")
        found = {os.path.abspath(p) for p in self._find_plaintext_cookie_files()}
        return os.path.isfile(ap) and (ap in found or ap in self._picked_files)

    def _store_profile(self, name: str, domains: str, text: str, source: str,
                       site: Optional[str] = None, signin_url: str = "") -> dict:
        name, domains = (name or "").strip(), (domains or "").strip()
        cookies = parse_netscape(text)
        if not cookies:
            return {"ok": False, "error": "No cookies found: is it a Netscape-format cookies.txt?"}
        a = analyze_cookies(cookies)
        site = site or a["site"]
        if not name:
            name = a["name"] or "Cookies"
        if not domains:
            domains = SIGNIN_SITES[site]["domains"] if site else ", ".join(a["domains"][:4])
        if not domains:
            return {"ok": False, "error": "Enter at least one domain."}

        profiles = self._settings["cookie_profiles"]
        dom_key = {_canon_domain(d) for d in domains.split(",") if d.strip()}
        # Signing in again / re-importing the same site replaces the old profile
        idx = next((i for i, p in enumerate(profiles)
                    if (site and p.get("site") == site) or
                    {_canon_domain(d) for d in p.get("domains", "").split(",") if d.strip()} == dom_key), None)

        if (idx is not None and a["auth"] is False and profiles[idx].get("auth") is True
                and os.path.isfile(profiles[idx].get("path", ""))):
            return {"ok": False, "kept": True,
                    "error": f"Kept your signed-in {profiles[idx].get('name')}: this file has no sign-in "
                             f"cookies, so it would have made things worse."}

        os.makedirs(self._cookies_dir, exist_ok=True)
        safe = re.sub(r"[^\w\-]", "_", name).strip("_") or "profile"
        dest = os.path.join(self._cookies_dir, f"{safe}.bin")
        old_path = profiles[idx].get("path", "") if idx is not None else ""
        i = 1
        while os.path.isfile(dest) and os.path.abspath(dest) != os.path.abspath(old_path):
            dest = os.path.join(self._cookies_dir, f"{safe}_{i}.bin")
            i += 1
        try:
            blob = _dpapi_encrypt(text.encode("utf-8"))
            tmp = dest + ".tmp"
            with open(tmp, "wb") as fh:
                fh.write(blob)
            os.replace(tmp, dest)
        except Exception as exc:
            return {"ok": False, "error": f"Could not encrypt the cookies: {exc}"}
        if old_path and os.path.abspath(old_path) != os.path.abspath(dest):
            self._delete_managed_cookie_file(old_path)

        prof = {"name": name, "domains": domains, "path": dest, "source": source, "site": site or "",
                "captured_at": int(time.time()), "auth": a["auth"], "expires_at": a["expires_at"],
                "count": a["count"]}
        if source == "signin":
            prof["signin_url"] = signin_url or (SIGNIN_SITES[site]["check_url"] if site else "")
        if idx is not None:
            profiles[idx] = prof
        else:
            profiles.append(prof)
        self._save_settings()
        self._log(f"Cookie profile {'updated' if idx is not None else 'added'}: {name} ({domains}, {a['count']} cookies)")
        self._compute_requirements()
        return {"ok": True, "settings": self._public_settings(), "name": name,
                "replaced": idx is not None, "auth": a["auth"]}

    def _profile_for_url(self, url: str) -> Optional[dict]:
        host = _host_of(url).removeprefix("www.")
        if not host:
            return None
        canon = _canon_domain(host)
        for profile in self._settings["cookie_profiles"]:
            for raw in profile.get("domains", "").split(","):
                d = raw.strip().lower().removeprefix("www.")
                if d and (host == d or host.endswith("." + d) or canon == _canon_domain(d)):
                    return profile
        return None

    def _collect_cookies(self, window) -> list[dict]:
        """Cookies the given pywebview window has for its current page (HttpOnly included)."""
        try:
            raw = window.get_cookies() or []
        except Exception:
            return []
        try:
            fallback_host = _host_of(window.get_current_url() or "")
        except Exception:
            fallback_host = ""
        out = []
        for jar in raw:
            try:
                items = list(jar.items())
            except Exception:
                continue
            for name, m in items:
                out.append({
                    "domain": m["domain"] or fallback_host, "path": m["path"] or "/",
                    "secure": bool(m["secure"]), "httponly": bool(m["httponly"]),
                    "expires": _expiry_to_epoch(m["expires"]), "name": name, "value": m.value,
                })
        return out

    @staticmethod
    def _has_auth(site: Optional[dict], cookies: list[dict]) -> bool:
        if not site:
            return bool(cookies)
        names = {c["name"] for c in cookies if c.get("value")}
        return any(a in names for a in site["auth"])

    def _signin_watch(self, st: dict) -> None:
        """For known sites: notice the login finishing and save by ourselves."""
        site = SIGNIN_SITES[st["site"]]
        time.sleep(3)
        while st["status"] == "open":
            cookies = self._collect_cookies(st["window"])
            if cookies and self._has_auth(site, cookies):
                time.sleep(1.5)  # let the site finish setting its cookies
                if st["status"] == "open":
                    self._finish_signin(st, self._collect_cookies(st["window"]) or cookies)
                return
            time.sleep(2)

    def _finish_signin(self, st: dict, cookies: list[dict]) -> None:
        with self._lock:
            if st["status"] != "open":
                return
            st["status"] = "saving"
        site = SIGNIN_SITES.get(st["site"]) if st["site"] else None
        try:
            current = st["window"].get_current_url() or st["url"]
        except Exception:
            current = st["url"]
        if site:
            name, domains, url = site["label"], site["domains"], site["check_url"]
        else:
            name = domains = _registrable(_host_of(current)) or st["label"]
            url = current
        res = self._store_profile(name, domains, write_netscape(cookies), source="signin",
                                  site=st["site"], signin_url=url)
        if res.get("ok"):
            st["status"], st["profile"] = "saved", res["name"]
            st["message"] = f"Signed in to {st['label']}. Downloads from {domains} will use it."
            self._destroy_later(st.get("window"))
            job = self._jobs.get(st["retry_job"]) if st["retry_job"] else None
            if job and job.state == "error":
                self._job_log(job, "Signed in, retrying")
                self._retry_job(job)
        else:
            st["status"], st["message"] = "open", res.get("error", "Couldn't save the sign-in.")

    def _signin_closed(self, st: dict) -> None:
        if st["status"] == "open":
            st["status"] = "cancelled"
            st["message"] = "Sign-in window closed before you were signed in."

    @staticmethod
    def _destroy_later(window) -> None:
        if window:
            threading.Thread(target=lambda: _safe(window.destroy), daemon=True).start()

    def _refresh_profile_blocking(self, prof: dict) -> bool:
        """Load the site invisibly with Yanky's saved web session and re-capture its cookies."""
        site = SIGNIN_SITES.get(prof.get("site") or "")
        url = prof.get("signin_url") or (site["check_url"] if site else "")
        if not url or not self._window:
            return False
        name = prof.get("name", "")
        self._refreshing.add(name)
        self._settings_rev += 1
        ok = False
        try:
            import webview
            loaded = threading.Event()
            win = webview.create_window("Yanky", url=url, hidden=True, width=900, height=700)
            win.events.loaded += lambda: loaded.set()
            loaded.wait(30)
            time.sleep(2.5)
            cookies = self._collect_cookies(win)
            _safe(win.destroy)
            ok = bool(cookies) and self._has_auth(site, cookies)
            if ok:
                self._store_profile(name, prof.get("domains", ""), write_netscape(cookies),
                                    source="signin", site=prof.get("site") or None, signin_url=url)
            else:
                prof["auth"] = False
                self._save_settings()
        except Exception as e:
            self._log(f"Refreshing {name} failed: {e}")
        finally:
            self._refreshing.discard(name)
            self._settings_rev += 1
        return ok

    def _maybe_auto_refresh(self, job: DownloadJob) -> None:
        """A download failed asking for login: if Yanky made that sign-in, refresh it and retry once."""
        prof = self._profile_for_url(job.url)
        if job._auto_refreshed or not prof or prof.get("source") != "signin":
            return
        job._auto_refreshed = True
        job.hint_text = f"Refreshing your {prof.get('name')} sign-in and retrying…"

        def run():
            ok = self._refresh_profile_blocking(prof)
            if ok and job.state == "error":
                self._job_log(job, "Sign-in refreshed, retrying")
                self._retry_job(job)
            elif not ok:
                job.hint_text = f"Your {prof.get('name')} sign-in has expired. Sign in again to fix it."
        threading.Thread(target=run, daemon=True).start()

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

    # ======================================================================
    # Internals: job control
    # ======================================================================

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

    def _notify(self, title: str, message: str) -> None:
        if not self._settings["notifications_enabled"]:
            return
        if _NotifyState.ok:
            try:
                icon = ICON_PNG if os.path.isfile(ICON_PNG) else ""
                _NotifyState.cls(app_id="Yanky", title=title, msg=message, icon=icon).show()
                return
            except Exception:
                pass
        if self._tray:
            try:
                self._tray.notify(message, title)
            except Exception:
                pass

    # ======================================================================
    # Internals: background worker
    # ======================================================================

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

    # ======================================================================
    # Internals: parallel playlist downloads
    #
    # One yt-dlp process per playlist item, up to `playlist_workers` at once.
    # Each item is its own small job: it retries on its own (with back-off),
    # a rate limit slows the whole pool down, a lost connection pauses it, and
    # a run of failures stops it instead of grinding through hundreds of items.
    # What is already saved is never fetched again.
    # ======================================================================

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
                            extra_args=self._js_runtime()["args"] + self._sub_args(job), item=(idx, pad),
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
                                 res.get("ext") or os.path.splitext(path)[1][1:], job.audio_only, job.audio_format, it.get("t"))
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

    # ======================================================================
    # JavaScript API: archive lookup (private / deleted YouTube videos)
    #
    # Looks a video ID up on findyoutubevideo.thetechrobo.ca, which asks archive sites whether
    # they hold a copy. Only the ID is sent, only on a button press; nothing is ever downloaded
    # from an archive. Results say what the service reported, never that a copy is "the original":
    # a video can vanish because its channel was hijacked, and a copy can be a different upload.
    # ======================================================================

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

    # ======================================================================
    # Window lifecycle, tray
    # ======================================================================

    def _attach_window(self, window) -> None:
        self._window = window
        window.events.closing += self._on_closing

    def _on_closing(self):
        if self._quitting:
            return True
        if self._tray and self._settings.get("minimize_to_tray", True):
            threading.Thread(target=self._window.hide, daemon=True).start()
            return False  # cancel the close, just hide
        self._shutdown()
        return True

    def _shutdown(self) -> None:
        self._quitting = True
        self._flush_log()
        with self._lock:
            jobs = list(self._jobs.values())
        for job in jobs:
            if job.state == "downloading":
                job.pause_requested = True  # restored as queued next launch
                self._terminate_process(job)
        self._save_settings()
        self._save_queue()
        if self._tray:
            try:
                self._tray.stop()
            except Exception:
                pass

    def _quit_app(self, *_) -> None:
        self._shutdown()
        if self._window:
            self._window.destroy()

    def _show_window(self, *_) -> None:
        if self._window:
            self._window.show()
            self._window.restore()

    def _setup_tray(self) -> None:
        try:
            import pystray
            from PIL import Image, ImageDraw
        except ImportError:
            return
        try:
            img = Image.open(ICON_ICO if os.path.isfile(ICON_ICO) else ICON_PNG)
            if hasattr(img, "size") and img.format == "ICO":
                img.size = (64, 64)  # pick the 64 px picture out of the .ico
            img = img.convert("RGBA")
        except Exception:
            img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
            ImageDraw.Draw(img).rounded_rectangle([4, 4, 60, 60], 14, fill="#F0B454")
        menu = pystray.Menu(
            pystray.MenuItem("Show Yanky", self._show_window, default=True),
            pystray.MenuItem("Quit", self._quit_app),
        )
        self._tray = pystray.Icon("Yanky", img, "Yanky", menu)
        threading.Thread(target=self._tray.run, daemon=True).start()


# ---------------------------------------------------------------------------
# Startup
# ---------------------------------------------------------------------------

def _bootstrap_webview():
    """pywebview draws the window, so it has to be checked before anything else."""
    try:
        import webview
        return webview
    except ImportError:
        pass
    if _FROZEN:
        _msgbox("This build is missing pywebview. Rebuild the EXE with pywebview included.",
                "Yanky can't start")
        raise SystemExit(1)
    if not _msgbox("Yanky's window needs the pywebview package, which isn't installed.\n\n"
                   "Install it now? (runs: pip install pywebview)", "Yanky setup", yes_no=True):
        raise SystemExit(1)
    proc = subprocess.run([sys.executable, "-m", "pip", "install", "pywebview"],
                          capture_output=True, text=True, creationflags=_NO_WINDOW)
    importlib.invalidate_caches()
    try:
        import webview
        return webview
    except ImportError:
        tail = "\n".join((proc.stdout + proc.stderr).strip().splitlines()[-8:])
        _msgbox("pywebview couldn't be installed.\n\nTry running:  pip install pywebview\n\n" + tail,
                "Yanky setup failed")
        raise SystemExit(1)


# ---------------------------------------------------------------------------
# Library: what Yanky has already saved (so a second paste can say so)
# ---------------------------------------------------------------------------
_LIBRARY_MAX = 5000


def _lib_keys(url: str) -> list:
    """Keys a saved video can be found by: the YouTube video ID, else the link without tracking noise.
    Never the title."""
    url = (url or "").strip()
    vid = youtube_id(url)
    if vid:
        return [f"yt:{vid}"]
    try:
        p = urlparse(url)
        host = (p.hostname or "").lower()
        host = host[4:] if host.startswith("www.") else host
        if not host:
            return []
        q = "&".join(sorted(x for x in p.query.split("&") if x and not x.lower().startswith(("utm_", "fbclid", "si=", "feature="))))
        return [f"u:{host}{p.path.rstrip('/')}" + (f"?{q}" if q else "")]
    except Exception:
        return []


def _lib_label(e: dict) -> str:
    if e.get("audio"):
        return (e.get("fmt") or "audio").upper() + " audio"
    return " ".join(x for x in (f"{e['height']}p" if e.get("height") else "", (e.get("fmt") or "").upper()) if x) or "video"


# ---------------------------------------------------------------------------
# Page media: list the video/audio a web page links to (one fetch, nothing followed)
# ---------------------------------------------------------------------------
_MEDIA_VIDEO_EXT = ("mp4", "webm", "mkv", "mov", "m4v", "avi", "ogv", "m3u8", "mpd", "flv")
_MEDIA_AUDIO_EXT = ("mp3", "m4a", "aac", "ogg", "oga", "opus", "wav", "flac")
_EMBED_RE = re.compile(r"^(?:https?:)?//(?:www\.)?(?:youtube(?:-nocookie)?\.com/embed/|player\.vimeo\.com/video/)([\w-]{6,})", re.I)
PAGE_SCAN_MAX_BYTES = 3 * 1024 * 1024
PAGE_SCAN_MAX_ROWS = 200


def _media_kind(url: str) -> str:
    ext = os.path.splitext(urlparse(url).path)[1].lower().lstrip(".")
    return "video" if ext in _MEDIA_VIDEO_EXT else "audio" if ext in _MEDIA_AUDIO_EXT else ""


def parse_page_media(html: str, page_url: str) -> list:
    """Media a page's HTML points at: <video>/<audio>/<source>, direct links, og:video/og:audio and
    YouTube/Vimeo embeds. Returns [{type, name, host, url, embed}]. Scripts are not run and nothing is followed."""
    from html.parser import HTMLParser
    from urllib.parse import urljoin

    found: list = []
    seen: set = set()
    base = [page_url]

    def add(raw: str, kind: str, parent: str = "") -> None:
        raw = (raw or "").strip()
        if not raw or raw.startswith(("data:", "blob:", "javascript:", "#")) or len(found) >= PAGE_SCAN_MAX_ROWS:
            return
        full = urljoin(base[0], raw)
        if urlparse(full).scheme not in ("http", "https"):
            return
        m = _EMBED_RE.match(raw) or _EMBED_RE.match(full)
        if m:
            vid = m.group(1)
            yt = "vimeo" not in full.lower()
            full = f"https://www.youtube.com/watch?v={vid}" if yt else f"https://vimeo.com/{vid}"
            name, embed = f"{'YouTube' if yt else 'Vimeo'} embed · {vid[:11]}", True
        else:
            kind = _media_kind(full) or kind
            if not kind:
                return
            name, embed = os.path.basename(urlparse(full).path) or urlparse(full).netloc, False
        if full in seen:
            return
        seen.add(full)
        found.append({"type": kind, "name": name, "host": (urlparse(full).hostname or "").removeprefix("www."),
                      "url": full, "embed": embed})

    class P(HTMLParser):
        def __init__(self):
            super().__init__(convert_charrefs=True)
            self.stack: list = []

        def handle_starttag(self, tag, attrs):
            a = {k.lower(): (v or "") for k, v in attrs}
            if tag == "base" and a.get("href"):
                base[0] = urljoin(page_url, a["href"])
            elif tag in ("video", "audio"):
                self.stack.append(tag)
                add(a.get("src", ""), tag)
            elif tag == "source":
                parent = self.stack[-1] if self.stack else ""
                t = (a.get("type") or "").lower()
                add(a.get("src", ""), "audio" if t.startswith("audio") or parent == "audio" else "video" if (t.startswith("video") or parent == "video") else "")
            elif tag == "a":
                add(a.get("href", ""), "")
            elif tag == "iframe":
                src = a.get("src") or a.get("data-src") or ""
                if _EMBED_RE.match(src):
                    add(src, "video")
            elif tag == "meta":
                prop = (a.get("property") or a.get("name") or "").lower()
                if prop in ("og:video", "og:video:url", "og:video:secure_url"):
                    add(a.get("content", ""), "video")
                elif prop in ("og:audio", "og:audio:url", "og:audio:secure_url"):
                    add(a.get("content", ""), "audio")

        def handle_endtag(self, tag):
            if tag in ("video", "audio") and self.stack:
                self.stack.pop()

    try:
        P().feed(html)
    except Exception:
        pass
    return found


_WIN_STATE_FILE = os.path.join(_APP_DIR, "window_state.json")


def _screen_bounds() -> Optional[tuple]:
    """Left, top, right, bottom of all monitors together (Windows only)."""
    if os.name != "nt":
        return None
    try:
        u = ctypes.windll.user32
        l, t, w, h = (u.GetSystemMetrics(i) for i in (76, 77, 78, 79))
        return (l, t, l + w, t + h) if w > 0 and h > 0 else None
    except Exception:
        return None


def _load_window_state() -> dict:
    """The saved window rectangle, only if some monitor still shows it. Else {} (default placement)."""
    try:
        with open(_WIN_STATE_FILE, encoding="utf-8") as f:
            st = json.load(f)
        x, y, w, h = (int(st[k]) for k in ("x", "y", "width", "height"))
    except Exception:
        return {}
    if w < 380 or h < 560 or w > 10000 or h > 10000:
        return {}
    b = _screen_bounds()
    if b and (x + 120 < b[0] or x > b[2] - 120 or y < b[1] - 10 or y > b[3] - 80):
        return {"width": w, "height": h}   # keep the size, let the system place it
    return {"x": x, "y": y, "width": w, "height": h}


class _WindowStateSaver:
    """Remembers where the window was left. Writes are debounced so dragging doesn't hammer the disk."""

    def __init__(self, window) -> None:
        self.window, self._timer = window, None
        for name in ("resized", "moved"):
            ev = getattr(window.events, name, None)
            if ev is not None:
                try:
                    ev += self._changed
                except Exception:
                    pass

    def _changed(self, *_a) -> None:
        if self._timer:
            self._timer.cancel()
        self._timer = threading.Timer(1.0, self.save)
        self._timer.daemon = True
        self._timer.start()

    def save(self) -> None:
        try:
            w = self.window
            if getattr(w, "maximized", False) or getattr(w, "minimized", False):
                return
            st = {"x": int(w.x), "y": int(w.y), "width": int(w.width), "height": int(w.height)}
            if st["width"] >= 380 and st["height"] >= 560:
                _atomic_write_json(_WIN_STATE_FILE, st)
        except Exception:
            pass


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
