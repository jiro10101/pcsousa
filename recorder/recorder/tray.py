"""タスクトレイ表示（S-06 記録中であることを常に表示）と操作メニュー。"""
from __future__ import annotations

import logging
import os
import sys
import threading

import pystray
from PIL import Image, ImageDraw

log = logging.getLogger(__name__)

COLORS = {"recording": (220, 40, 40), "task": (240, 150, 0), "paused": (140, 140, 140)}


def _icon(state: str) -> Image.Image:
    img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.ellipse((6, 6, 58, 58), fill=COLORS[state] + (255,), outline=(255, 255, 255, 255), width=4)
    if state == "paused":
        d.rectangle((22, 18, 29, 46), fill="white")
        d.rectangle((35, 18, 42, 46), fill="white")
    return img


IS_MAC = sys.platform == "darwin"


def open_path(path: str) -> None:
    if IS_MAC:
        from . import macui
        macui.open_path(path)
    else:
        os.startfile(path)


def ask_task_name(callback) -> None:
    """タスク名を尋ねる小さなダイアログ（別スレッドで Tk を起動。macOS は osascript）。"""
    def run():
        if IS_MAC:
            from . import macui
            name = macui.ask_text("タスク名（例: note記事を投稿）", "タスクの目印")
            if name and name.strip():
                callback(name.strip())
            return
        import tkinter as tk
        from tkinter import simpledialog
        root = tk.Tk()
        root.withdraw()
        root.attributes("-topmost", True)
        name = simpledialog.askstring("タスクの目印", "タスク名（例: note記事を投稿）", parent=root)
        root.destroy()
        if name and name.strip():
            callback(name.strip())
    threading.Thread(target=run, name="task-dialog", daemon=True).start()


class Tray:
    def __init__(self, recorder, token: str, on_quit, open_timeline):
        self.rec = recorder
        self.token = token
        self.on_quit = on_quit
        self.open_timeline = open_timeline
        self.icon = pystray.Icon("PCRecorder", _icon("recording"), "PC Recorder: 記録中",
                                 menu=self._menu())
        recorder.on_state_change = self.refresh
        recorder.on_message = self.notify

    def _state(self) -> str:
        if self.rec.paused:
            return "paused"
        return "task" if self.rec.task else "recording"

    def _label(self, _item=None) -> str:
        if self.rec.paused:
            return "状態: 一時停止中"
        if self.rec.task:
            return f"状態: 記録中（タスク: {self.rec.task['name']}）"
        return "状態: 記録中"

    def _menu(self):
        M = pystray.MenuItem
        return pystray.Menu(
            M(self._label, None, enabled=False),
            pystray.Menu.SEPARATOR,
            M(lambda _: "再開" if self.rec.paused else "一時停止",
              lambda: self.rec.command("pause_toggle"), default=True),
            M("タスク開始…", lambda: ask_task_name(lambda n: self.rec.command("task_start", n)),
              enabled=lambda _: self.rec.task is None),
            M("タスク終了", lambda: self.rec.command("task_end"),
              enabled=lambda _: self.rec.task is not None),
            pystray.Menu.SEPARATOR,
            M("今日のタイムラインを開く", lambda: threading.Thread(
                target=self.open_timeline, daemon=True).start()),
            M("拡張機能用トークンをコピー", self._copy_token),
            M("今すぐ書き出す", lambda: self.rec.command("export_now")),
            M("書き出し先を開く", self._open_export),
            M("書き出し先を選ぶ…", self._choose_export),
            M("データフォルダを開く", lambda: open_path(self.rec.cfg.data_dir)),
            pystray.Menu.SEPARATOR,
            M("記録を終了", self._quit),
        )

    def refresh(self, _rec=None):
        state = self._state()
        self.icon.icon = _icon(state)
        self.icon.title = "PC Recorder: " + self._label().removeprefix("状態: ")
        try:
            self.icon.update_menu()
        except Exception:
            pass

    def notify(self, title: str, text: str) -> None:
        """Windows の通知（トースト）、macOS の通知センターで知らせる。"""
        if IS_MAC:
            from . import macui
            threading.Thread(target=macui.notify, args=("pcsousa: " + title, text),
                             daemon=True).start()
            return
        try:
            self.icon.notify(text or " ", "pcsousa: " + title)
        except Exception:
            log.debug("通知を出せませんでした", exc_info=True)

    def _open_export(self):
        out = self.rec.cfg.export.out_dir
        if not out:
            self.notify("書き出し先がありません", "「書き出し先を選ぶ…」で決めてください")
            return
        try:
            os.makedirs(out, exist_ok=True)
            open_path(out)
        except Exception as ex:
            log.exception("書き出し先を開けませんでした: %s", out)
            self.notify("書き出し先を開けませんでした", f"{out}\n{type(ex).__name__}: {ex}")

    def _choose_export(self):
        def run():
            if IS_MAC:
                from . import macui
                d = macui.choose_folder("書き出し先のフォルダ（解析側の incoming フォルダなど）")
                if d:
                    self.rec.command("set_export_dir", os.path.normpath(d))
                return
            import tkinter as tk
            from tkinter import filedialog
            root = tk.Tk()
            root.withdraw()
            root.attributes("-topmost", True)
            d = filedialog.askdirectory(parent=root, title="書き出し先のフォルダ（Google ドライブの同期フォルダなど）",
                                        initialdir=self.rec.cfg.export.out_dir or None)
            root.destroy()
            if d:
                self.rec.command("set_export_dir", os.path.normpath(d))
        threading.Thread(target=run, name="export-dialog", daemon=True).start()

    def _copy_token(self):
        if IS_MAC:
            from . import macui
            macui.copy_text(self.token)
            return
        import win32clipboard
        win32clipboard.OpenClipboard()
        try:
            win32clipboard.EmptyClipboard()
            win32clipboard.SetClipboardText(self.token, 13)   # CF_UNICODETEXT
        finally:
            win32clipboard.CloseClipboard()

    def _quit(self):
        self.on_quit()
        self.icon.stop()

    def run(self):
        self.icon.run()          # メインスレッドで呼ぶ

    def stop(self):
        try:
            self.icon.stop()
        except Exception:
            pass
