"""Cookie file parsing and analysis, and the sites Yanky can sign in to."""

import functools
import re
from typing import Optional
from urllib.parse import urlparse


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


__all__ = [
    "DOMAIN_ALIASES",
    "SIGNIN_SITES",
    "_MAX_COOKIE_FILE",
    "_canon_domain",
    "_expiry_to_epoch",
    "_host_of",
    "_registrable",
    "_site_for_domain",
    "analyze_cookies",
    "parse_netscape",
    "write_netscape",
]
