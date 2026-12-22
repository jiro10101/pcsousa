"""キー入力を「1つの入力欄への入力」単位にまとめる（F-REC-01 備考）。

OSやUIに依存しない純粋なロジック。呼び出し側（app.py）が、セッション開始時に
入力欄の情報を付け、確定時に入力欄の値（UI Automation）で補う。

- 修飾キー（Ctrl/Alt/Win、macOS では Control/Option/⌘）を伴う打鍵は key_combo として個別に記録
- Enter/Tab/Esc は入力の区切り（確定）として key_special を記録
- それ以外は text_input セッションに溜め、区切り・クリック・窓切替・無操作で確定
"""
from __future__ import annotations

from .macutil import IS_MAC, mac_combo_char

FLUSH_KEYS = {"enter", "tab", "esc"}


def norm_modifier(name: str, mac: bool = IS_MAC) -> str | None:
    if name.startswith("ctrl"):
        return "ctrl"
    if name.startswith("alt"):
        return "alt"
    if name.startswith("cmd"):
        return "cmd" if mac else "win"     # macOS では ⌘ を cmd として残す
    if name.startswith("shift"):
        return "shift"
    return None


def combo_label(name: str, char: str | None, vk: int | None, mac: bool = IS_MAC) -> str:
    if mac:
        # macOS のキーコードは Windows の仮想キーと値が違う。Option を押すと文字も変わる（⌥P → π）ので
        # キーコードから元のキーを引く
        c = mac_combo_char(vk)
        if c:
            return c
    elif vk is not None and (0x41 <= vk <= 0x5A or 0x30 <= vk <= 0x39):
        return chr(vk).lower()
    if char:
        if len(char) == 1 and ord(char) < 32:          # Ctrl+C が '\x03' で来る場合
            return chr(ord(char) + 96)
        return char.lower()
    return name


class KeyAggregator:
    def __init__(self, idle_sec: float = 3.0, max_len: int = 2000, mac: bool = IS_MAC):
        self.mac = mac
        self.idle_sec = idle_sec
        self.max_len = max_len
        self.mods: set[str] = set()
        self.session: dict | None = None
        self._last_key_ts = 0.0

    # --- 呼び出し側から
    def mark_no_text(self, reason: str) -> None:
        """現在のセッションの文字を捨て、以後も溜めない（パスワード欄など）。"""
        if self.session is not None:
            self.session["chars"].clear()
            self.session["no_text"] = reason

    def on_press(self, name: str, char: str | None, vk: int | None, ts: float) -> list[dict]:
        self._last_key_ts = ts
        mod = norm_modifier(name, self.mac)
        if mod:
            self.mods.add(mod)
            return []

        out: list[dict] = []
        held = self.mods - {"shift"}
        if held:
            keys = sorted(held) + (["shift"] if "shift" in self.mods else [])
            out.append({"type": "key_combo", "ts": ts,
                        "combo": "+".join(keys + [combo_label(name, char, vk, self.mac)])})
            return out

        if name in FLUSH_KEYS:
            out += self.flush(ts, reason=name)
            out.append({"type": "key_special", "ts": ts, "key": name})
            return out

        s = self._ensure_session(ts)
        s["last"] = ts
        s["keys"] += 1
        if name == "backspace":
            s["backspaces"] += 1
            if s["chars"]:
                s["chars"].pop()
        elif name == "space":
            self._append(s, " ")
        elif char and len(char) == 1 and char.isprintable():
            self._append(s, char)
        else:
            s["other_keys"] += 1
        return out

    def on_release(self, name: str) -> None:
        mod = norm_modifier(name, self.mac)
        if mod:
            self.mods.discard(mod)

    def tick(self, ts: float) -> list[dict]:
        out = []
        if self.session and ts - self.session["last"] >= self.idle_sec:
            out = self.flush(ts, reason="idle")
        # 離した通知を取りこぼすと修飾キーが押しっぱなし扱いになるため、無操作で解除
        if self.mods and ts - self._last_key_ts > 5.0:
            self.mods.clear()
        return out

    def flush(self, ts: float, reason: str) -> list[dict]:
        s = self.session
        if s is None:
            return []
        self.session = None
        ev = {"type": "text_input", "ts": s["start"], "end": s["last"], "reason": reason,
              "keys": s["keys"], "backspaces": s["backspaces"], "other_keys": s["other_keys"],
              "ctx": s.get("ctx")}
        if s.get("no_text"):
            ev["no_text"] = s["no_text"]
        else:
            ev["typed"] = "".join(s["chars"])[: self.max_len]
        return [ev]

    # --- 内部
    def _ensure_session(self, ts: float) -> dict:
        if self.session is None:
            self.session = {"start": ts, "last": ts, "chars": [], "keys": 0,
                            "backspaces": 0, "other_keys": 0, "new": True}
        return self.session

    def _append(self, s: dict, ch: str) -> None:
        if s.get("no_text"):
            return
        if len(s["chars"]) < self.max_len:
            s["chars"].append(ch)

    def take_new_session(self) -> dict | None:
        """直前の on_press で新しいセッションが始まっていればそれを返す（1回だけ）。"""
        s = self.session
        if s is not None and s.pop("new", False):
            return s
        return None
