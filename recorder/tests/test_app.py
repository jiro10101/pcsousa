from pathlib import Path
"""Recorder 全体の流れを、偽の Windows 層（FakePlatform）で確かめる。"""
import datetime as dt

import pytest

from recorder.app import Recorder
from recorder.config import Config
from recorder.crypto import Cipher, load_or_create_key
from recorder.storage import EventStore, iter_events
from recorder.timeline import app_durations, render

from fakes import FakePlatform

T0 = dt.datetime(2026, 10, 15, 10, 0, 0).timestamp()


class Clock:
    def __init__(self):
        self.t = T0

    def __call__(self):
        return self.t


@pytest.fixture
def env(tmp_path):
    cfg = Config()
    cfg.storage.data_dir = str(tmp_path)
    cfg.keyboard.record_text = True   # 既定はオフ。ここでは文字を残す場合の流れを確かめる
    cipher = Cipher(load_or_create_key(str(tmp_path)))
    store = EventStore(str(tmp_path), cipher)
    pf = FakePlatform()
    clock = Clock()
    rec = Recorder(cfg, pf, store, clock=clock)
    rec._clip_seq = pf.clipboard_seq()
    rec._emit("recorder_start")

    def advance(sec, n=1):
        for _ in range(n):
            clock.t += sec / n
            rec.step(clock.t)

    def events():
        store.close()
        return list(iter_events(str(tmp_path), cipher, "2026-10-15"))

    return rec, pf, clock, advance, events


def keys(rec, clock, text):
    for ch in text:
        clock.t += 0.1
        rec.put(("key", "char", ch, None, clock.t))
    rec.step(clock.t)


def test_typing_records_uia_value_and_window(env):
    rec, pf, clock, advance, events = env
    advance(0.5)
    keys(rec, clock, "konnnitiha")             # IMEのローマ字打鍵
    rec.put(("key", "enter", None, None, clock.t))
    advance(0.1)
    evs = events()
    win = [e for e in evs if e["type"] == "window"]
    assert win and win[0]["title"] == "メモ帳"
    ti = [e for e in evs if e["type"] == "text_input"][0]
    assert ti["typed"] == "konnnitiha"
    assert ti["value"] == "こんにちは"          # 確定後の日本語は UI Automation から
    assert ti["element"]["type"] == "EditControl"
    assert ti["app"] == "notepad.exe"


def test_password_field_keeps_no_characters(env):
    rec, pf, clock, advance, events = env
    pf.focused = {"name": "パスワード", "type": "EditControl", "is_password": True}
    pf.value = "should-not-be-read"
    keys(rec, clock, "hunter2")
    advance(4, 4)                               # 無操作で確定
    evs = events()
    ti = [e for e in evs if e["type"] == "text_input"][0]
    assert ti["no_text"] == "password"
    assert "typed" not in ti and "value" not in ti
    assert "hunter2" not in str(evs)


def test_unknown_field_keeps_no_characters_by_default(env):
    rec, pf, clock, advance, events = env
    pf.focused = None                           # UIA がタイムアウトした等
    keys(rec, clock, "secret")
    advance(4, 4)
    ti = [e for e in events() if e["type"] == "text_input"][0]
    assert ti["no_text"] == "unknown_field"


def test_browser_typing_counts_only_and_extension_values(env):
    rec, pf, clock, advance, events = env
    pf.fg = {"hwnd": 2, "pid": 20, "process": "chrome.exe", "title": "note"}
    advance(0.5)
    rec.put(("browser", {"kind": "nav", "url": "https://note.com/notes/new", "title": "note"}, clock.t))
    keys(rec, clock, "title")
    rec.put(("browser", {"kind": "input", "url": "https://note.com/notes/new",
                         "el": {"tag": "textarea", "selector": "#title"}, "value": "記事タイトル"}, clock.t))
    rec.put(("browser", {"kind": "input", "url": "https://note.com/notes/new",
                         "el": {"tag": "input", "inputType": "password"}, "value": "pw", "redacted": True}, clock.t))
    advance(4, 4)
    evs = events()
    ti = [e for e in evs if e["type"] == "text_input"][0]
    assert ti["no_text"] == "browser" and ti["keys"] == 5
    inputs = [e for e in evs if e["type"] == "browser_input"]
    assert inputs[0]["value"] == "記事タイトル"
    assert inputs[1]["redacted"] is True and "value" not in inputs[1]


def test_excluded_url_suppresses_everything(env):
    rec, pf, clock, advance, events = env
    pf.fg = {"hwnd": 2, "pid": 20, "process": "chrome.exe", "title": "ログイン"}
    rec.put(("browser", {"kind": "tab_activated", "url": "https://accounts.google.com/signin"}, clock.t))
    advance(0.5)
    keys(rec, clock, "mypassword")
    rec.put(("click", 10, 10, "left", clock.t))
    rec.put(("browser", {"kind": "click", "url": "https://accounts.google.com/signin", "el": {}}, clock.t))
    pf.clip_seq += 1
    advance(40, 40)
    types = {e["type"] for e in events()}
    assert not types & {"text_input", "click", "browser_click", "clipboard", "screenshot"}


def test_excluded_app_records_only_process(env):
    rec, pf, clock, advance, events = env
    pf.fg = {"hwnd": 3, "pid": 30, "process": "KeePassXC.exe", "title": "Passwords.kdbx"}
    advance(0.5)
    keys(rec, clock, "master")
    advance(40, 40)
    evs = events()
    win = [e for e in evs if e["type"] == "window"][-1]
    assert win == {**win, "process": "KeePassXC.exe", "excluded": True}
    assert "title" not in win
    assert "Passwords.kdbx" not in str(evs)
    assert not [e for e in evs if e["type"] in ("text_input", "screenshot")]


def test_pause_resume(env):
    rec, pf, clock, advance, events = env
    rec.command("pause_toggle")
    advance(0.1)
    keys(rec, clock, "private")
    rec.put(("click", 1, 1, "left", clock.t))
    advance(4, 4)
    rec.command("pause_toggle")
    advance(0.1)
    evs = events()
    types = [e["type"] for e in evs]
    assert "pause" in types and "resume" in types
    assert "text_input" not in types and "click" not in types


def test_click_element_and_screenshot_dedup(env):
    rec, pf, clock, advance, events = env
    advance(1, 2)
    rec.put(("click", 100, 200, "left", clock.t))
    advance(1, 10)
    rec.put(("click", 100, 200, "left", clock.t))   # 画面が変わらないクリック
    advance(3, 30)
    pf.color = (0, 0, 0)
    rec.put(("click", 100, 200, "left", clock.t))
    advance(3, 30)
    evs = events()
    clicks = [e for e in evs if e["type"] == "click"]
    assert len(clicks) == 3 and clicks[0]["element"]["name"] == "保存"
    shots = [e for e in evs if e["type"] == "screenshot"]
    assert len(shots) == 2                       # 変化のない2回目は保存しない
    assert rec.shots_skipped_nochange >= 1


def test_periodic_screenshot(env):
    rec, pf, clock, advance, events = env
    advance(1, 2)
    for i in range(3):
        pf.color = (i * 80, 0, 0)
        advance(31, 31)
    shots = [e for e in events() if e["type"] == "screenshot"]
    assert [s["trigger"] for s in shots].count("periodic") >= 2


def test_task_marks_attach_task_id(env):
    rec, pf, clock, advance, events = env
    rec.command("task_start", "note記事を投稿")
    advance(0.1)
    rec.put(("click", 5, 5, "left", clock.t))
    advance(1, 2)
    rec.command("task_end")
    advance(0.1)
    rec.put(("click", 6, 6, "left", clock.t))
    advance(0.1)
    evs = events()
    marks = [e for e in evs if e["type"] == "task_mark"]
    assert [m["action"] for m in marks] == ["start", "end"]
    tid = marks[0]["task"]
    clicks = [e for e in evs if e["type"] == "click"]
    assert clicks[0].get("task") == tid and "task" not in clicks[1]
    assert any(e["type"] == "screenshot" and e["trigger"] == "task_start" for e in evs)


def test_clipboard_content_not_stored_by_default(env):
    rec, pf, clock, advance, events = env
    advance(1, 2)
    pf.clip_seq += 1
    advance(1, 2)
    pf.clip_seq += 1
    pf.clip = {"formats": [], "excluded": True}
    advance(1, 2)
    clips = [e for e in events() if e["type"] == "clipboard"]
    assert clips[0]["length"] == 5 and "text" not in clips[0]
    assert clips[1]["excluded"] is True


def test_idle_and_title_debounce(env):
    rec, pf, clock, advance, events = env
    advance(1, 4)
    for i in range(5):                          # 0.1秒ごとにタイトルが変わる
        pf.fg["title"] = f"コピー中 {i * 20}%"
        advance(0.31)
    advance(2, 8)
    pf.idle = 400
    advance(6, 2)
    pf.idle = 0
    advance(6, 2)
    evs = events()
    titles = [e for e in evs if e["type"] == "window" and e["change"] == "title"]
    assert 1 <= len(titles) <= 3 and titles[-1]["title"] == "コピー中 80%"
    types = [e["type"] for e in evs]
    assert "idle_start" in types and "idle_end" in types


def test_shutdown_flushes(env):
    rec, pf, clock, advance, events = env
    keys(rec, clock, "abc")
    rec.command("task_start", "x")
    rec.step(clock.t)
    rec._shutdown()
    evs = events()
    assert [e["type"] for e in evs][-1] == "recorder_stop"
    assert any(e["type"] == "task_mark" and e["action"] == "end" for e in evs)


def test_timeline_render(env):
    rec, pf, clock, advance, events = env
    advance(1, 2)
    keys(rec, clock, "abc")
    pf.fg = {"hwnd": 2, "pid": 20, "process": "chrome.exe", "title": "note"}
    advance(60, 10)
    rec._shutdown()
    evs = events()
    durs = app_durations(evs)
    assert set(durs) == {"notepad.exe", "chrome.exe"}
    html_hidden = render("2026-10-15", evs, show_text=False)
    assert "こんにちは" not in html_hidden and "5文字" in html_hidden
    assert "こんにちは" in render("2026-10-15", evs, show_text=True)


def test_text_not_recorded_by_default(env):
    """配布版の既定（record_text: false）では、キー入力もフォーム値も文字を残さない。"""
    rec, pf, clock, advance, events = env
    rec.cfg.keyboard.record_text = Config().keyboard.record_text
    assert rec.cfg.keyboard.record_text is False
    keys(rec, clock, "konnnitiha")
    rec.put(("key", "enter", None, None, clock.t))
    advance(0.1)
    rec.put(("browser", {"kind": "input", "url": "https://example.com/post",
                         "el": {"tag": "div", "selector": "#editor", "text": "本文の下書き"},
                         "value": "本文の下書き", "redacted": False}, clock.t))
    advance(0.1)
    evs = events()
    ti = [e for e in evs if e["type"] == "text_input"][0]
    assert "value" not in ti and "typed" not in ti and ti["keys"] == 10
    bi = [e for e in evs if e["type"] == "browser_input"][0]
    assert "value" not in bi and "text" not in bi["el"] and bi["no_text"] == "disabled"


def test_auto_export_writes_bundle(env, tmp_path):
    rec, pf, clock, advance, events = env
    out = tmp_path / "drive" / "incoming"
    rec.cfg.export.out_dir = str(out)
    rec.cfg.export.interval_min = 60
    advance(1)
    rec._export_thread.join(10)
    assert (out / "pc_2026-10-15.tar.gz").exists() and (out / "pc_2026-10-15.tar.gz.sha256").exists()
    first = rec._export_thread
    advance(60)                       # 間隔（60 分）が過ぎるまでは書き出さない
    assert rec._export_thread is first
    rec.command("export_now")         # トレイの「今すぐ書き出す」
    advance(0.1)
    assert rec._export_thread is not first
    rec._export_thread.join(10)


def test_no_export_without_out_dir(env):
    rec, pf, clock, advance, events = env
    advance(1)
    assert rec._export_thread is None


def test_export_now_reports_result(env, tmp_path):
    rec, pf, clock, advance, events = env
    msgs = []
    rec.on_message = lambda title, text: msgs.append(title)
    rec.command("export_now")                       # 書き出し先が無い
    advance(0.1)
    assert msgs[-1] == "書き出し先がありません"
    rec.cfg.export.out_dir = str(tmp_path / "out")
    rec.cfg.export.interval_min = 0                 # 自動書き出しは止めて、手動だけ確かめる
    rec.command("export_now")
    advance(0.1)
    rec._export_thread.join(10)
    assert msgs[-2:] == ["書き出しを始めました", "書き出しました"]


def test_set_export_dir_from_tray(env, tmp_path):
    rec, pf, clock, advance, events = env
    msgs = []
    rec.on_message = lambda title, text: msgs.append(title)
    out = tmp_path / "chosen" / "incoming"
    rec.command("set_export_dir", str(out))
    advance(0.1)
    assert msgs[-1] == "書き出し先を設定しました" and out.is_dir()
    assert rec.cfg.export.out_dir == str(out)
    from recorder.config import load_config
    assert load_config(str(Path(rec.cfg.data_dir) / "config.yaml")).export.out_dir == str(out)   # 再起動後も残る
