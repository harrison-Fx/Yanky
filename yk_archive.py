"""Spotting private or deleted YouTube videos and reading the archive lookup service's answer."""

import re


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


__all__ = [
    "ARCHIVE_API",
    "ARCHIVE_FOUND_TTL",
    "ARCHIVE_GAP",
    "ARCHIVE_MAX_KEPT",
    "ARCHIVE_NONE_TTL",
    "ARCHIVE_TIMEOUT",
    "_GONE_RULES",
    "_NOT_GONE_RE",
    "_YT_ID_RE",
    "_YT_URL_RE",
    "_archive_summarise",
    "gone_kind",
    "youtube_id",
]
