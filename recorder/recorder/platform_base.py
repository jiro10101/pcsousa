"""OS依存部分のインターフェース（非機能「移植性」）。

Recorder はこのクラス経由でしかOSに触れない。Windows 実装は platform_win.py、
テストでは偽物（tests/fakes.py）を使う。将来 Ubuntu デスクトップ版を作るときも
ここを実装すればよい。
"""
from __future__ import annotations

from PIL import Image


class Platform:
    # --- ウィンドウ
    def foreground(self) -> dict | None:
        """{"hwnd", "pid", "process", "title"} もしくは None"""
        raise NotImplementedError

    def window_rect(self, hwnd: int) -> tuple[int, int, int, int] | None:
        return None

    # --- UI要素（UI Automation）
    def element_at(self, x: int, y: int) -> dict | None:
        return None

    def begin_text_session(self) -> dict | None:
        """入力開始時のフォーカス要素を覚えて情報を返す（is_password を含む）"""
        return None

    def read_text_session_value(self, max_len: int) -> str | None:
        """begin_text_session で覚えた要素の現在値"""
        return None

    # --- クリップボード
    def clipboard_seq(self) -> int:
        return 0

    def clipboard_read(self, max_len: int) -> dict:
        """{"formats": [...], "text": str|None, "files": [...]|None, "excluded": bool}"""
        return {"formats": []}

    # --- その他
    def idle_seconds(self) -> float:
        return 0.0

    def screenshot(self, rect: tuple[int, int, int, int] | None) -> Image.Image | None:
        return None

    def stats(self) -> dict:
        return {}

    def close(self) -> None:
        pass
