"""macOS の小さな画面操作（osascript / open / pbcopy）。

Tk はメインスレッドでしか窓を出せず、メインスレッドはメニューバーのアイコン（pystray）が使うため、
ダイアログは osascript で別プロセスとして出す。利用者の文字列はスクリプトに埋め込まず、引数で渡す。
"""
from __future__ import annotations

import logging
import subprocess

log = logging.getLogger(__name__)

_DIALOG = '''on run argv
  set r to display dialog (item 1 of argv) default answer "" with title (item 2 of argv) buttons {"キャンセル", "OK"} default button "OK"
  return text returned of r
end run'''

_FOLDER = '''on run argv
  return POSIX path of (choose folder with prompt (item 1 of argv))
end run'''

_NOTIFY = '''on run argv
  display notification (item 2 of argv) with title (item 1 of argv)
end run'''


def _osascript(script: str, *args: str, timeout: float = 600) -> str | None:
    try:
        r = subprocess.run(["osascript", "-e", script, *args], capture_output=True, text=True,
                           timeout=timeout)
    except Exception:
        log.debug("osascript に失敗", exc_info=True)
        return None
    if r.returncode != 0:          # キャンセルもここに来る
        return None
    return r.stdout.rstrip("\n")


def ask_text(prompt: str, title: str = "pcsousa") -> str | None:
    return _osascript(_DIALOG, prompt, title)


def choose_folder(prompt: str) -> str | None:
    return _osascript(_FOLDER, prompt)


def notify(title: str, text: str) -> None:
    _osascript(_NOTIFY, title, text or " ", timeout=10)


def open_path(path: str) -> None:
    subprocess.Popen(["open", path])


def copy_text(text: str) -> None:
    subprocess.run(["pbcopy"], input=text, text=True, timeout=10, check=True)
