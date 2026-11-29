import json
import threading
import urllib.request

import pytest
from PIL import Image

from recorder.bridge import BridgeServer, load_or_create_token
from recorder.config import ExclusionConfig, load_config
from recorder.exclusions import Exclusions
from recorder.screenshot import ShotDiff, encode_webp


def test_exclusions_defaults():
    ex = Exclusions(ExclusionConfig())
    assert ex.window_excluded("KeePassXC.exe", "x")
    assert ex.window_excluded("chrome.exe", "ログイン - ○○ネットバンキング")
    assert not ex.window_excluded("notepad.exe", "メモ帳")
    assert ex.url_excluded("https://accounts.google.com/v3/signin")
    assert ex.url_excluded("https://note.com/login?redirect=x")
    assert not ex.url_excluded("https://note.com/notes/new")
    assert ex.is_browser("Chrome.exe")


def test_shot_diff():
    d = ShotDiff(1.5)
    white = Image.new("RGB", (800, 450), "white")
    assert d.check(white) == (True, 255.0)
    assert d.check(white.copy())[0] is False
    changed = white.copy()
    changed.paste((0, 0, 0), (0, 0, 400, 450))
    assert d.check(changed)[0] is True
    assert d.check(changed, force=False)[0] is False
    assert d.check(changed, force=True)[0] is True


def test_encode_webp_downscales():
    data, size = encode_webp(Image.new("RGB", (3200, 1800), "blue"), 1600, 60)
    assert size == (1600, 900)
    assert data[:4] == b"RIFF" and data[8:12] == b"WEBP"


def test_config_merge(tmp_path):
    p = tmp_path / "c.yaml"
    p.write_text("screenshot:\n  periodic_sec: 10\nstorage:\n  data_dir: X\n", encoding="utf-8")
    cfg = load_config(str(p))
    assert cfg.screenshot.periodic_sec == 10 and cfg.screenshot.max_width == 1600
    assert cfg.data_dir == "X"
    p.write_text("screenshot:\n  nope: 1\n", encoding="utf-8")
    with pytest.raises(ValueError):
        load_config(str(p))


def test_example_config_loads():
    cfg = load_config("config.example.yaml")
    Exclusions(cfg.exclusions)   # 正規表現がすべてコンパイルできること


class _Rec:
    paused = False

    def __init__(self):
        self.items = []

    def put(self, item):
        self.items.append(item)


def test_bridge_token_auth(tmp_path):
    token = load_or_create_token(str(tmp_path))
    assert token == load_or_create_token(str(tmp_path))
    rec = _Rec()
    srv = BridgeServer(rec, 0, token)
    port = srv.httpd.server_address[1]
    srv.start()
    try:
        def post(tok, body):
            req = urllib.request.Request(f"http://127.0.0.1:{port}/event", data=json.dumps(body).encode(),
                                         headers={"X-Recorder-Token": tok, "Content-Type": "application/json"})
            try:
                return urllib.request.urlopen(req, timeout=3).status
            except urllib.error.HTTPError as e:
                return e.code
        assert post("wrong", {"kind": "nav"}) == 403
        assert post(token, {"kind": "nav", "url": "https://note.com/", "ts": 123.0}) == 200
        assert rec.items == [("browser", {"kind": "nav", "url": "https://note.com/", "ts": 123.0}, 123.0)]
    finally:
        srv.stop()
