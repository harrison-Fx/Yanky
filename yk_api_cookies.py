"""Cookie profiles, sign-in windows and cookie refresh"""

import glob
import os
import re
import tempfile
import threading
import time
from typing import Optional
from yk_base import (_APP_DIR)
from yk_winutil import (_dpapi_decrypt, _dpapi_encrypt, _icon_later)
from yk_cookies import (
    SIGNIN_SITES,
    _MAX_COOKIE_FILE,
    _canon_domain,
    _expiry_to_epoch,
    _host_of,
    _registrable,
    _site_for_domain,
    analyze_cookies,
    parse_netscape,
    write_netscape,
)
from yk_jobs import (DownloadJob, _safe)


class CookiesMixin:
    """Cookie profiles, sign-in windows and cookie refresh."""

    def browse_cookie_file(self) -> Optional[str]:
        path = self._dialog("open", ("Text files (*.txt)", "All files (*.*)"))
        if path:
            self._picked_files.add(os.path.abspath(path))
        return path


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
