"""macOS 版で使う、OS に触れない小さな部品（Linux の CI でもテストできるように分けてある）。

- キーコード表（pynput が macOS で返す vk は Windows の仮想キーと値が違う）
- ホットキーの判定（pynput の GlobalHotKeys は Option を押すと文字が変わって一致しないため自前で判定する）
- AppleScript に文字列を安全に渡すための組み立て
- launchd の plist の組み立て
"""
from __future__ import annotations

import plistlib
import sys

IS_MAC = sys.platform == "darwin"

# macOS の仮想キーコード（ANSI 配列。JIS 配列でも英字・数字の位置は同じ）
MAC_KEYCODES = {
    "a": 0, "s": 1, "d": 2, "f": 3, "h": 4, "g": 5, "z": 6, "x": 7, "c": 8, "v": 9,
    "b": 11, "q": 12, "w": 13, "e": 14, "r": 15, "y": 16, "t": 17,
    "1": 18, "2": 19, "3": 20, "4": 21, "6": 22, "5": 23, "9": 25, "7": 26, "8": 28, "0": 29,
    "o": 31, "u": 32, "i": 34, "p": 35, "l": 37, "j": 38, "k": 40, "n": 45, "m": 46,
}
MAC_KEYCODE_TO_CHAR = {v: k for k, v in MAC_KEYCODES.items()}

MODIFIER_NAMES = {"ctrl": "ctrl", "control": "ctrl", "alt": "alt", "option": "alt", "opt": "alt",
                  "shift": "shift", "cmd": "cmd", "command": "cmd", "win": "cmd", "super": "cmd"}


def mac_combo_char(vk: int | None) -> str | None:
    """macOS のキーコードから英数字を返す（修飾キーで文字が変わっても元のキーが分かるように）。"""
    if vk is None:
        return None
    return MAC_KEYCODE_TO_CHAR.get(vk)


def parse_hotkey(spec: str) -> tuple[frozenset, int]:
    """'<ctrl>+<alt>+<shift>+p' を（修飾キーの集合, macOS のキーコード）にする。"""
    parts = [p.strip().lower() for p in spec.split("+") if p.strip()]
    if not parts:
        raise ValueError(f"ホットキーが空です: {spec!r}")
    mods = set()
    for p in parts[:-1]:
        name = p.strip("<>")
        if name not in MODIFIER_NAMES:
            raise ValueError(f"ホットキーの修飾キーが分かりません: {p!r}（{spec!r}）")
        mods.add(MODIFIER_NAMES[name])
    last = parts[-1].strip("<>")
    if last.isdigit() and parts[-1].startswith("<"):
        code = int(last)
    elif last in MAC_KEYCODES:
        code = MAC_KEYCODES[last]
    else:
        raise ValueError(f"ホットキーの最後のキーは英字か数字にしてください: {spec!r}")
    return frozenset(mods), code


def modifier_of(name: str) -> str | None:
    """pynput の Key 名（ctrl_l, alt_r, cmd, shift_r …）を修飾キー名にする。"""
    for prefix in ("ctrl", "alt", "shift", "cmd"):
        if name.startswith(prefix):
            return prefix
    return None


class HotkeyMatcher:
    """押されている修飾キーとキーコードでホットキーを判定する。"""

    def __init__(self, bindings: dict[str, object]):
        self.bindings = [(parse_hotkey(spec), fn) for spec, fn in bindings.items()]
        self.mods: set[str] = set()

    def press(self, name: str, vk: int | None) -> bool:
        mod = modifier_of(name)
        if mod:
            self.mods.add(mod)
            return False
        hit = False
        for (mods, code), fn in self.bindings:
            if vk == code and self.mods == set(mods):
                fn()
                hit = True
        return hit

    def release(self, name: str) -> None:
        mod = modifier_of(name)
        if mod:
            self.mods.discard(mod)

    def reset(self) -> None:
        self.mods.clear()


def applescript_string(text: str) -> str:
    """AppleScript の文字列リテラルにする（" と \\ をエスケープ）。"""
    return '"' + str(text).replace("\\", "\\\\").replace('"', '\\"') + '"'


def launch_agent_plist(label: str, program: list[str], *, run_at_load: bool = False,
                       keep_alive: bool | dict = False, start_interval: int | None = None,
                       calendar: dict | None = None, workdir: str | None = None,
                       env: dict | None = None, stdout: str | None = None,
                       stderr: str | None = None, nice: int | None = None) -> bytes:
    """~/Library/LaunchAgents に置く plist を作る。"""
    d: dict = {"Label": label, "ProgramArguments": list(program), "ProcessType": "Background"}
    if run_at_load:
        d["RunAtLoad"] = True
    if keep_alive:
        d["KeepAlive"] = keep_alive
        d["ThrottleInterval"] = 30
    if start_interval:
        d["StartInterval"] = int(start_interval)
    if calendar:
        d["StartCalendarInterval"] = calendar
    if workdir:
        d["WorkingDirectory"] = workdir
    if env:
        d["EnvironmentVariables"] = dict(env)
    if stdout:
        d["StandardOutPath"] = stdout
    if stderr:
        d["StandardErrorPath"] = stderr
    if nice is not None:
        d["Nice"] = int(nice)
    d["Umask"] = 0o077
    return plistlib.dumps(d)
