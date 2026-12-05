"""Chrome 拡張の受け口（127.0.0.1 + トークン）。"""
import json
import urllib.error
import urllib.request

import pytest

from recorder.bridge import BridgeServer
from recorder.config import Config


class Rec:
    def __init__(self):
        self.cfg = Config()
        self.paused = False
        self.items = []

    def put(self, item):
        self.items.append(item)


@pytest.fixture
def server():
    rec = Rec()
    srv = BridgeServer(rec, 0, "tok")
    srv.start()
    yield rec, srv.httpd.server_address[1]
    srv.stop()


def call(port, path, token="tok", body=None):
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", headers={"X-Recorder-Token": token},
                                 data=json.dumps(body).encode() if body is not None else None)
    with urllib.request.urlopen(req, timeout=5) as r:
        return json.load(r)


def test_ping_tells_extension_whether_values_may_be_sent(server):
    rec, port = server
    assert call(port, "/ping")["record_text"] is False      # 既定は送らない
    rec.cfg.keyboard.record_text = True
    assert call(port, "/ping")["record_text"] is True


def test_wrong_token_rejected(server):
    rec, port = server
    with pytest.raises(urllib.error.HTTPError) as e:
        call(port, "/event", token="bad", body={"kind": "click"})
    assert e.value.code == 403 and rec.items == []


def test_event_is_queued(server):
    rec, port = server
    assert call(port, "/event", body={"kind": "nav", "url": "https://example.com", "ts": 1.5})["ok"]
    assert rec.items == [("browser", {"kind": "nav", "url": "https://example.com", "ts": 1.5}, 1.5)]
