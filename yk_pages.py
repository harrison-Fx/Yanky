"""Reading the media a web page links to, and the keys the saved-files library uses."""

import os
import re
from urllib.parse import urlparse
from yk_archive import (youtube_id)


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


__all__ = [
    "PAGE_SCAN_MAX_BYTES",
    "PAGE_SCAN_MAX_ROWS",
    "_EMBED_RE",
    "_LIBRARY_MAX",
    "_MEDIA_AUDIO_EXT",
    "_MEDIA_VIDEO_EXT",
    "_lib_keys",
    "_lib_label",
    "_media_kind",
    "parse_page_media",
]
