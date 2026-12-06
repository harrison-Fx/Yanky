"""Windows-specific helpers: icons, message boxes, clipboard, cookie encryption, Explorer, process tree, window position."""

import ctypes
import importlib
import importlib.metadata
import importlib.util
import json
import os
import subprocess
import sys
import threading
import time
from typing import Optional
from yk_base import (_APP_DIR, _BROWSER_PROCS, _FROZEN, _NO_WINDOW, _atomic_write_json)
from yk_jobs import (_safe)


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


__all__ = [
    "ICON_ICO",
    "ICON_PNG",
    "_DpapiBlob",
    "_EXPLORER_PS",
    "_WIN_STATE_FILE",
    "_WindowStateSaver",
    "_apply_window_icon",
    "_bootstrap_webview",
    "_browser_running",
    "_desktop_dir",
    "_dpapi_decrypt",
    "_dpapi_encrypt",
    "_icon_later",
    "_is_usable_icon",
    "_keep_awake",
    "_kill_tree",
    "_load_window_state",
    "_msgbox",
    "_read_clipboard_text",
    "_refresh_path",
    "_resource_path",
    "_reveal_path",
    "_screen_bounds",
    "_set_app_id",
    "_write_clipboard_text",
]
