"""macOS 版の OS に触れない部分のテスト（Linux の CI でも動く）。"""
import plistlib
import sys
from pathlib import Path

import pytest

from recorder import consent, crypto
from recorder.config import Config
from recorder.exclusions import Exclusions
from recorder.keyagg import KeyAggregator, combo_label
from recorder.macutil import (MAC_KEYCODES, HotkeyMatcher, applescript_string, launch_agent_plist,
                              parse_hotkey)


def test_parse_hotkey():
    assert parse_hotkey("<ctrl>+<alt>+<shift>+p") == (frozenset({"ctrl", "alt", "shift"}), 35)
    assert parse_hotkey("<cmd>+<shift>+t") == (frozenset({"cmd", "shift"}), 17)
    assert parse_hotkey("<ctrl>+<35>") == (frozenset({"ctrl"}), 35)
    with pytest.raises(ValueError):
        parse_hotkey("<hyper>+p")
    with pytest.raises(ValueError):
        parse_hotkey("<ctrl>+f5")


def test_hotkey_matcher_uses_keycode_not_char():
    hits = []
    m = HotkeyMatcher({"<ctrl>+<alt>+<shift>+p": lambda: hits.append("pause"),
                       "<ctrl>+<alt>+<shift>+t": lambda: hits.append("task")})
    for k in ("ctrl", "alt_l", "shift_r"):
        m.press(k, None)
    assert m.press("char", MAC_KEYCODES["p"])      # ⌥ で文字が π になっていてもキーコードで当たる
    m.release("alt_l")
    assert not m.press("char", MAC_KEYCODES["t"])  # 修飾キーが足りない
    m.press("alt", None)
    assert m.press("char", MAC_KEYCODES["t"])
    assert hits == ["pause", "task"]


def test_keyagg_mac_combo():
    agg = KeyAggregator(mac=True)
    agg.on_press("cmd", None, 55, 1.0)
    out = agg.on_press("char", "c", MAC_KEYCODES["c"], 1.1)
    assert out[0]["combo"] == "cmd+c"
    agg.on_release("cmd")
    agg.on_press("ctrl", None, 59, 2.0)
    agg.on_press("alt", None, 58, 2.0)
    out = agg.on_press("char", "π", MAC_KEYCODES["p"], 2.1)   # ⌥P は π で来る
    assert out[0]["combo"] == "alt+ctrl+p"
    # Windows の vk 表を mac のキーコードに当てはめない（mac の 0x41 は数字キーパッドの小数点）
    assert combo_label("char", None, 0x41, mac=True) == "char"


def test_keyagg_windows_unchanged():
    agg = KeyAggregator(mac=False)
    agg.on_press("cmd", None, 0x5B, 1.0)
    assert agg.on_press("char", "e", 0x45, 1.1)[0]["combo"] == "win+e"


def test_default_lists_cover_mac_names():
    cfg = Config()
    ex = Exclusions(cfg.exclusions)
    assert ex.is_browser("Google Chrome")
    assert ex.window_excluded("1Password", "x")
    assert ex.window_excluded("SecurityAgent", "")
    assert not ex.window_excluded("Finder", "書類")
    assert "Google Chrome" in cfg.uia.skip_processes


class FakeKeyring:
    def __init__(self, fail=False):
        self.store, self.fail = {}, fail

    def set_password(self, s, a, v):
        if self.fail:
            raise RuntimeError("no keychain")
        self.store[(s, a)] = v

    def get_password(self, s, a):
        return self.store.get((s, a))


def test_mac_key_in_keychain(tmp_path, monkeypatch):
    kr = FakeKeyring()
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(crypto, "_keyring", lambda: kr)
    k1 = crypto.load_or_create_key(str(tmp_path))
    assert (tmp_path / "key.bin").read_bytes() == crypto.KEYCHAIN_MARK   # ファイルに鍵は無い
    assert crypto.load_or_create_key(str(tmp_path)) == k1
    c = crypto.Cipher(k1)
    assert c.decrypt(c.encrypt(b"x")) == b"x"
    kr.store.clear()
    with pytest.raises(RuntimeError):
        crypto.load_or_create_key(str(tmp_path))


def test_mac_key_fallback_file(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(crypto, "_keyring", lambda: FakeKeyring(fail=True))
    k1 = crypto.load_or_create_key(str(tmp_path))
    p = tmp_path / "key.bin"
    assert p.read_bytes() == k1 and (p.stat().st_mode & 0o777) == 0o600
    assert crypto.load_or_create_key(str(tmp_path)) == k1


def test_consent_terminal(tmp_path):
    lines = []
    exp = tmp_path / "data" / "incoming"
    assert not consent.ask_terminal(str(tmp_path), str(exp), inp=lambda _: "n", out=lines.append)
    assert not consent.has_consent(str(tmp_path))
    assert consent.ask_terminal(str(tmp_path), str(exp), inp=lambda _: "y", out=lines.append)
    assert consent.has_consent(str(tmp_path)) and exp.is_dir()
    assert "incoming" in (tmp_path / "config.yaml").read_text(encoding="utf-8")


def test_applescript_string():
    assert applescript_string('a"b\\c') == '"a\\"b\\\\c"'


def test_launch_agent_plist():
    d = plistlib.loads(launch_agent_plist(
        "jp.x.weekly", ["/bin/bash", "w.sh"], calendar={"Weekday": 6, "Hour": 13, "Minute": 0},
        keep_alive={"SuccessfulExit": False}, env={"A": "1"}))
    assert d["Label"] == "jp.x.weekly" and d["StartCalendarInterval"]["Weekday"] == 6
    assert d["KeepAlive"] == {"SuccessfulExit": False} and d["Umask"] == 0o077


def test_install_agents_dry_run(capsys):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "contrib" / "mac"))
    import install_agents
    plists = install_agents.build("/x/.venv/bin/python", Path("/x/data"), web=True)
    assert set(plists) == {"recorder", "ingest", "weekly", "web"}
    rec = plistlib.loads(plists["recorder"])
    assert rec["ProgramArguments"] == ["/x/.venv/bin/python", "-m", "recorder"] and rec["RunAtLoad"]
    web = plistlib.loads(plists["web"])
    assert "127.0.0.1" in web["ProgramArguments"]       # LAN には出さない
