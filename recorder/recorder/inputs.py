"""キーボード・マウスのフック（pynput）とホットキー。

コールバックはフックのスレッドで動くため、ここでは最小限の変換をしてキューに積むだけ。
"""
from __future__ import annotations

import logging
import time

from pynput import keyboard, mouse

from .macutil import IS_MAC, HotkeyMatcher

log = logging.getLogger(__name__)


def _key_parts(key) -> tuple[str, str | None, int | None]:
    if isinstance(key, keyboard.Key):
        vk = getattr(key.value, "vk", None)
        return key.name, None, vk
    vk = getattr(key, "vk", None)
    ch = getattr(key, "char", None)
    if ch is not None:
        return "char", ch, vk
    return f"vk{vk}", None, vk


def _btn(button) -> str:
    return getattr(button, "name", str(button))


class InputHooks:
    def __init__(self, recorder):
        self.rec = recorder
        self.kb = keyboard.Listener(on_press=self._on_press, on_release=self._on_release)
        self.ms = mouse.Listener(on_click=self._on_click, on_scroll=self._on_scroll)

    def start(self):
        self.kb.start()
        self.ms.start()

    def stop(self):
        for listener in (self.kb, self.ms):
            try:
                listener.stop()
            except Exception:
                pass

    def _on_press(self, key):
        try:
            name, ch, vk = _key_parts(key)
            self.rec.put(("key", name, ch, vk, time.time()))
        except Exception:
            log.debug("key press", exc_info=True)

    def _on_release(self, key):
        try:
            name, _, _ = _key_parts(key)
            self.rec.put(("key_up", name, time.time()))
        except Exception:
            pass

    def _on_click(self, x, y, button, pressed):
        kind = "click" if pressed else "mouse_up"
        self.rec.put((kind, int(x), int(y), _btn(button), time.time()))

    def _on_scroll(self, x, y, dx, dy):
        self.rec.put(("scroll", int(x), int(y), int(dx), int(dy), time.time()))


class Hotkeys:
    def __init__(self, recorder, cfg, on_task_toggle):
        self.rec = recorder
        mapping = {
            cfg.pause_toggle: lambda: recorder.command("pause_toggle"),
            cfg.task_toggle: on_task_toggle,
        }
        if IS_MAC:
            # macOS の pynput は Option を押すと文字が変わり（⌥P → π）GlobalHotKeys が一致しないため、
            # 修飾キーとキーコードで自前に判定する
            self.matcher = HotkeyMatcher(mapping)
            self.listener = keyboard.Listener(on_press=self._mac_press, on_release=self._mac_release)
        else:
            self.listener = keyboard.GlobalHotKeys(mapping)

    def _mac_press(self, key):
        try:
            name, _, vk = _key_parts(key)
            self.matcher.press(name, vk)
        except Exception:
            log.debug("hotkey", exc_info=True)

    def _mac_release(self, key):
        try:
            self.matcher.release(_key_parts(key)[0])
        except Exception:
            pass

    def start(self):
        self.listener.start()

    def stop(self):
        try:
            self.listener.stop()
        except Exception:
            pass
