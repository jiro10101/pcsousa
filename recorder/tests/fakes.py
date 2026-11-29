from PIL import Image

from recorder.platform_base import Platform


class FakePlatform(Platform):
    def __init__(self):
        self.fg = {"hwnd": 1, "pid": 10, "process": "notepad.exe", "title": "メモ帳"}
        self.focused = {"name": "テキスト エディター", "type": "EditControl", "is_password": False}
        self.value = "こんにちは"
        self.clip_seq = 1
        self.clip = {"formats": ["unicode"], "length": 5, "text": "hello"}
        self.idle = 0.0
        self.color = (255, 255, 255)
        self.shots = 0

    def foreground(self):
        return dict(self.fg) if self.fg else None

    def window_rect(self, hwnd):
        return (0, 0, 800, 600)

    def element_at(self, x, y):
        return {"name": "保存", "type": "ButtonControl", "is_password": False}

    def begin_text_session(self):
        return dict(self.focused) if self.focused else None

    def read_text_session_value(self, max_len):
        return self.value

    def clipboard_seq(self):
        return self.clip_seq

    def clipboard_read(self, max_len):
        return dict(self.clip)

    def idle_seconds(self):
        return self.idle

    def screenshot(self, rect):
        self.shots += 1
        return Image.new("RGB", (320, 180), self.color)
