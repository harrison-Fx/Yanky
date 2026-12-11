"""Settings, quick options, the log and the saved queue"""

import collections
import datetime
import json
import os
import re
import threading
import time
from yk_base import (
    AUDIO_FORMATS,
    AUDIO_QUALITIES,
    BROWSER_OPTIONS,
    CATEGORY_KEYS,
    NUDGE_AFTER,
    PERCENT_RE,
    PLAYLIST_WORKERS_MAX,
    QUALITY_OPTIONS,
    QUICK_PARTS,
    SETTINGS_DEFAULTS,
    PROXY_RE,
    check_name_template,
    SETTING_SECTION,
    RESETTABLE,
    STYLE_PRESETS,
    _LOG_MAX_LINES,
    _atomic_write_json,
    _atomic_write_text,
    _fmt_size,
)
from yk_jobs import (DownloadJob)


class StateMixin:
    """Settings, quick options, the log and the saved queue."""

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
            return {"ok": False, "error": "Pick one of the listed qualities."}
        if key == "cookies_browser" and value not in BROWSER_OPTIONS:
            return {"ok": False, "error": "Pick one of the listed browsers."}
        if key == "paste_flow" and value not in ("now", "review", "hold"):
            return {"ok": False, "error": "Pick one of the listed choices."}
        if key == "audio_format" and value not in AUDIO_FORMATS:
            return {"ok": False, "error": "Pick one of the listed audio formats."}
        if key == "audio_quality" and value not in AUDIO_QUALITIES:
            return {"ok": False, "error": "Pick one of the listed audio qualities."}
        if key == "library_cards" and value not in ("s", "m", "l"):
            return {"ok": False, "error": "Pick one of the listed choices."}
        if key == "library_size" and value not in ("compact", "default"):
            return {"ok": False, "error": "Pick one of the listed choices."}
        if key == "speed_limit_kbps":
            try:
                value = int(value)
            except (TypeError, ValueError):
                return {"ok": False, "error": "Enter a number."}
            if value < 0 or value > 10_000_000:
                return {"ok": False, "error": "That speed isn't usable."}
        if key == "proxy_mode" and value not in ("system", "none", "custom"):
            return {"ok": False, "error": "Pick one of the listed choices."}
        if key == "proxy_url":
            value = value.strip()
            if value and not PROXY_RE.match(value):
                return {"ok": False, "error": "Use an address like http://host:8080 or socks5://host:1080."}
        if key == "name_template":
            value, why = check_name_template(value)
            if why:
                return {"ok": False, "error": why}
        if key == "subs_mode" and value not in ("embed", "file", "both"):
            return {"ok": False, "error": "Pick one of the listed choices."}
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
                return {"ok": False, "error": "Enter a whole number."}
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


    def _net_args(self, share: int = 1) -> list:
        """Speed limit and proxy for a yt-dlp run. share: how many runs go at once (the limit is divided between them)."""
        s, args = self._settings, []
        kb = int(s.get("speed_limit_kbps") or 0)
        if kb > 0:
            args += ["--limit-rate", f"{max(1, kb // max(1, share))}K"]
        mode = s.get("proxy_mode", "system")
        if mode == "custom" and s.get("proxy_url"):
            args += ["--proxy", s["proxy_url"]]
        elif mode == "none":
            args += ["--proxy", ""]
        return args

    def _proxy_opts(self) -> dict:
        """The same proxy choice for yt-dlp's Python API (looking a link up)."""
        mode = self._settings.get("proxy_mode", "system")
        if mode == "custom" and self._settings.get("proxy_url"):
            return {"proxy": self._settings["proxy_url"]}
        return {"proxy": ""} if mode == "none" else {}

    def proxy_test(self, mode: str = "", url: str = "") -> dict:
        """Fetch one tiny page the way a download would, so you know the proxy answers."""
        opts = {"quiet": True, "no_warnings": True, "socket_timeout": 10}
        mode = mode or self._settings.get("proxy_mode", "system")
        if mode == "custom":
            url = (url or self._settings.get("proxy_url") or "").strip()
            if not PROXY_RE.match(url):
                return {"ok": False, "error": "Enter the proxy address first."}
            opts["proxy"] = url
        elif mode == "none":
            opts["proxy"] = ""
        t0 = time.time()
        try:
            import yt_dlp
            with yt_dlp.YoutubeDL(opts) as ydl:
                ydl.urlopen("https://www.youtube.com/generate_204").close()
        except Exception as e:
            low = str(e).lower()
            if "timed out" in low or "timeout" in low:
                why = "It didn't answer in time."
            elif "proxy" in low or "refused" in low or "connect" in low:
                why = "Couldn't reach the proxy. Check the address and port, and that it's running."
            else:
                why = "Couldn't get through: " + re.sub(r"//[^/@\s]*@", "//***@", (str(e).splitlines() or ["no answer"])[0][:120])
            return {"ok": False, "error": why}
        return {"ok": True, "ms": int((time.time() - t0) * 1000)}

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


    def dismiss_subs_intro(self) -> dict:
        """The one-time 'subtitles and chapters' note, shown after the first video download."""
        self._cache_update(subs_intro_seen=True)
        self._settings_rev += 1
        return {"ok": True, "settings": self._public_settings()}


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


    def reset_settings(self, keys) -> dict:
        """Settings page, "Reset this section": put the listed settings back to their defaults."""
        if not isinstance(keys, (list, tuple)):
            return {"ok": False, "error": "Nothing to reset"}
        todo = [k for k in keys if k in RESETTABLE]
        for k in todo:
            d = SETTINGS_DEFAULTS[k]
            self._settings[k] = list(d) if isinstance(d, list) else d
        if todo:
            self._save_settings()
        return {"ok": True, "settings": self._public_settings(), "count": len(todo)}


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


    @staticmethod
    def _log_export_text(lines) -> str:
        """Log text for Copy / Save: only strings, capped, with any proxy login masked (the command log already does it; this is a second net)."""
        out = [str(x)[:2000] for x in (lines if isinstance(lines, (list, tuple)) else [])[:5000]]
        return re.sub(r"(://)[^/\s:@]+:[^@\s/]+@", r"\1***:***@", "\n".join(out))


    def log_copy(self, lines) -> dict:
        from yk_winutil import _write_clipboard_text
        return {"ok": bool(_write_clipboard_text(self._log_export_text(lines)))}


    def log_save(self, lines) -> dict:
        """Log panel, expanded view: write the shown lines to a .txt file the user picks."""
        text = self._log_export_text(lines)
        name = "yanky-log-" + datetime.date.today().isoformat() + ".txt"
        path = self._dialog("save", directory=self._settings.get("download_dir") or "", filename=name)
        if not path:
            return {"ok": False, "cancelled": True}
        try:
            with open(path, "w", encoding="utf-8", newline="\n") as f:
                f.write(text + "\n")
        except OSError as e:
            return {"ok": False, "error": f"Couldn't save the file: {e.strerror or e}"}
        return {"ok": True, "path": path}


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


    def _public_settings(self) -> dict:
        s = dict(self._settings)
        s["nudge"] = self._nudge()
        s["update"] = self._update_summary()
        s["defaults"] = {k: SETTINGS_DEFAULTS[k] for k in RESETTABLE}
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
        if self._settings["library_cards"] not in ("s", "m", "l"):
            self._settings["library_cards"] = "m"
        if self._settings["library_size"] not in ("compact", "default"):
            self._settings["library_size"] = "default"   # Comfy was removed; old saves fall back to Default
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
        elif "Exited with code" in text or "Failed" in text or "Error" in text:
            kind = "error"
        elif "⚠" in text:
            kind = "warn"
        elif re.search(r"(^|\s)Done: ", text):
            kind = "done"
        else:
            kind = "info"
        self._log_seq += 1
        jm = re.match(r"^#(\d+)\b", text)     # lines about one queue item start with its number
        self._log_entries.append({"seq": self._log_seq, "ts": ts, "text": text,
                                  "kind": kind, "history": history, "job": int(jm.group(1)) if jm else 0})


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


    def _effective_quality(self, per_item: str) -> str:
        if self._settings["always_max"]:
            return "Best"
        if self._settings["always_preferred"]:
            return self._settings["preferred_quality"]
        return per_item
