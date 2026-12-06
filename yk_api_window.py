"""The window, the tray icon and notifications"""

import os
import threading
from yk_base import (_NotifyState)
from yk_winutil import (ICON_ICO, ICON_PNG)


class WindowMixin:
    """The window, the tray icon and notifications."""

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
