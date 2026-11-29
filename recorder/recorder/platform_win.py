"""Windows 11 実装（pywin32 / uiautomation / mss）。"""
from __future__ import annotations

import concurrent.futures as cf
import ctypes
import ctypes.wintypes as wt
import logging
import threading
import time

import mss
import psutil
import win32clipboard
import win32con
import win32gui
import win32process
from PIL import Image

from .config import UIAConfig
from .platform_base import Platform

log = logging.getLogger(__name__)
user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32

# パスワードマネージャ等は「記録しないで」の印（ExcludeClipboardContentFromMonitorProcessing 等）を
# クリップボードに付ける。clipboard_read() はそれを見たら内容を読まない。
STD_FORMATS = {1: "text", 2: "bitmap", 7: "oemtext", 8: "dib", 13: "unicode",
               15: "files", 17: "dibv5"}


class LASTINPUTINFO(ctypes.Structure):
    _fields_ = [("cbSize", wt.UINT), ("dwTime", wt.DWORD)]


def _s(v, n):
    v = "" if v is None else str(v)
    return v[:n]


class _UIA:
    """UI Automation の呼び出しを専用スレッド1本に集約する。

    COMオブジェクトは作ったスレッドでしか触れないため、要素の取得も値の読み出しも
    すべてこのスレッドで行う。応答しないアプリで固まっても記録全体が止まらないよう、
    呼び出しはタイムアウト付き。前の呼び出しが終わっていなければ今回は諦める。
    """

    def __init__(self, cfg: UIAConfig):
        self.cfg = cfg
        self._ex = cf.ThreadPoolExecutor(max_workers=1, thread_name_prefix="uia",
                                         initializer=self._init)
        self._busy: cf.Future | None = None
        self._session_ctrl = None
        self.timeouts = 0
        self.skipped = 0

    def _init(self):
        import uiautomation as auto
        self.auto = auto
        self._com = auto.UIAutomationInitializerInThread()  # 参照を保持して COM を初期化したままにする

    def call(self, fn, *args):
        if self._busy is not None and not self._busy.done():
            self.skipped += 1
            return None
        fut = self._ex.submit(fn, *args)
        self._busy = fut
        try:
            return fut.result(timeout=self.cfg.timeout_sec)
        except cf.TimeoutError:
            self.timeouts += 1
            return None
        except Exception:
            log.debug("UIA呼び出し失敗", exc_info=True)
            return None

    # 以下はUIAスレッド内で動く
    def _describe(self, ctrl, with_path=True):
        if ctrl is None:
            return None
        d = {"name": _s(ctrl.Name, 200), "type": ctrl.ControlTypeName,
             "aid": _s(ctrl.AutomationId, 100), "class": _s(ctrl.ClassName, 100)}
        try:
            d["is_password"] = bool(ctrl.IsPassword)
        except Exception:
            d["is_password"] = None
        if with_path:
            path, p = [], ctrl
            for _ in range(self.cfg.path_depth):
                p = p.GetParentControl()
                if not p or p.ClassName == "#32769":      # デスクトップに到達
                    break
                path.append(f"{p.ControlTypeName}:{_s(p.Name, 60)}")
            d["path"] = list(reversed(path))
        return d

    def _element_at(self, x, y):
        return self._describe(self.auto.ControlFromPoint(x, y))

    def _begin_session(self):
        ctrl = self.auto.GetFocusedControl()
        self._session_ctrl = ctrl
        return self._describe(ctrl)

    def _read_value(self, max_len):
        ctrl = self._session_ctrl
        if ctrl is None:
            return None
        if ctrl.IsPassword:
            return None
        for pid in (self.auto.PatternId.ValuePattern, self.auto.PatternId.LegacyIAccessiblePattern):
            try:
                pat = ctrl.GetPattern(pid)
                if pat is not None:
                    v = pat.Value
                    if v is not None:
                        return str(v)[:max_len]
            except Exception:
                continue
        return None


class WindowsPlatform(Platform):
    def __init__(self, uia_cfg: UIAConfig):
        self.uia = _UIA(uia_cfg) if uia_cfg.enabled else None
        self._pname: dict[int, str] = {}
        self._tls = threading.local()

    # --- ウィンドウ
    def _process_name(self, pid: int) -> str:
        name = self._pname.get(pid)
        if name is None:
            try:
                name = psutil.Process(pid).name()
            except Exception:
                name = f"pid{pid}"
            if len(self._pname) > 512:
                self._pname.clear()
            self._pname[pid] = name
        return name

    def foreground(self):
        hwnd = win32gui.GetForegroundWindow()
        if not hwnd:
            return None
        try:
            title = win32gui.GetWindowText(hwnd)
            _, pid = win32process.GetWindowThreadProcessId(hwnd)
        except Exception:
            return None
        return {"hwnd": hwnd, "pid": pid, "process": self._process_name(pid), "title": title}

    def window_rect(self, hwnd):
        try:
            return win32gui.GetWindowRect(hwnd)
        except Exception:
            return None

    # --- UIA
    def element_at(self, x, y):
        return self.uia.call(self.uia._element_at, x, y) if self.uia else None

    def begin_text_session(self):
        return self.uia.call(self.uia._begin_session) if self.uia else None

    def read_text_session_value(self, max_len):
        return self.uia.call(self.uia._read_value, max_len) if self.uia else None

    # --- クリップボード
    def clipboard_seq(self):
        return user32.GetClipboardSequenceNumber()

    def clipboard_read(self, max_len):
        for _ in range(5):
            try:
                win32clipboard.OpenClipboard()
                break
            except Exception:
                time.sleep(0.05)
        else:
            return {"formats": [], "error": "busy"}
        try:
            names, fmt = [], 0
            while True:
                fmt = win32clipboard.EnumClipboardFormats(fmt)
                if not fmt:
                    break
                if fmt in STD_FORMATS:
                    names.append(STD_FORMATS[fmt])
                else:
                    try:
                        names.append(win32clipboard.GetClipboardFormatName(fmt))
                    except Exception:
                        names.append(str(fmt))
            if {"ExcludeClipboardContentFromMonitorProcessing", "Clipboard Viewer Ignore"} & set(names) \
                    or ("CanIncludeInClipboardHistory" in names and self._clip_history_denied()):
                return {"formats": [], "excluded": True}
            out = {"formats": names[:20]}
            if win32clipboard.IsClipboardFormatAvailable(win32con.CF_UNICODETEXT):
                text = win32clipboard.GetClipboardData(win32con.CF_UNICODETEXT)
                out["length"] = len(text)
                out["text"] = text[:max_len]
            elif win32clipboard.IsClipboardFormatAvailable(win32con.CF_HDROP):
                files = win32clipboard.GetClipboardData(win32con.CF_HDROP)
                out["files"] = list(files)[:50]
            return out
        finally:
            win32clipboard.CloseClipboard()

    def _clip_history_denied(self) -> bool:
        # CanIncludeInClipboardHistory = 0 なら「履歴に残すな」の意思表示
        try:
            fmt = win32clipboard.RegisterClipboardFormat("CanIncludeInClipboardHistory")
            data = win32clipboard.GetClipboardData(fmt)
            return isinstance(data, (bytes, bytearray)) and len(data) >= 4 and \
                int.from_bytes(data[:4], "little") == 0
        except Exception:
            return False

    # --- その他
    def idle_seconds(self):
        lii = LASTINPUTINFO(cbSize=ctypes.sizeof(LASTINPUTINFO))
        if not user32.GetLastInputInfo(ctypes.byref(lii)):
            return 0.0
        return ((kernel32.GetTickCount() - lii.dwTime) & 0xFFFFFFFF) / 1000.0

    def screenshot(self, rect):
        sct = getattr(self._tls, "sct", None)
        if sct is None:                     # mss はスレッドごとに作る
            sct = self._tls.sct = mss.mss()
        mons = sct.monitors[1:] or sct.monitors
        mon = mons[0]
        if rect:
            cx, cy = (rect[0] + rect[2]) // 2, (rect[1] + rect[3]) // 2
            for m in mons:
                if m["left"] <= cx < m["left"] + m["width"] and m["top"] <= cy < m["top"] + m["height"]:
                    mon = m
                    break
        shot = sct.grab(mon)
        return Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")

    def stats(self):
        if not self.uia:
            return {}
        return {"uia_timeouts": self.uia.timeouts, "uia_skipped": self.uia.skipped}


def acquire_single_instance(name: str = "Local\\PCRecorder") -> object | None:
    """二重起動防止。取得できたらハンドルを返す（プロセス終了まで保持すること）。"""
    import win32api
    import win32event
    import winerror
    h = win32event.CreateMutex(None, False, name)
    if win32api.GetLastError() == winerror.ERROR_ALREADY_EXISTS:
        return None
    return h
