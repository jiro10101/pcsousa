"""Chrome拡張からイベントを受け取るローカルHTTPサーバ（127.0.0.1 のみ）。

Webページから localhost へリクエストを送られても受け付けないよう、
拡張機能に設定したトークン（X-Recorder-Token）が一致したものだけ受理する。
"""
from __future__ import annotations

import hmac
import json
import logging
import secrets
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

log = logging.getLogger(__name__)
MAX_BODY = 64 * 1024


def load_or_create_token(data_dir: str, configured: str = "") -> str:
    if configured:
        return configured
    path = Path(data_dir) / "bridge_token.txt"
    if path.exists():
        return path.read_text(encoding="utf-8").strip()
    path.parent.mkdir(parents=True, exist_ok=True)
    token = secrets.token_urlsafe(24)
    path.write_text(token, encoding="utf-8")
    return token


class BridgeServer:
    def __init__(self, recorder, port: int, token: str):
        self.rec = recorder
        self.token = token.encode()
        handler = self._make_handler()
        self.httpd = ThreadingHTTPServer(("127.0.0.1", port), handler)
        self.httpd.daemon_threads = True
        self.thread = threading.Thread(target=self.httpd.serve_forever, name="bridge", daemon=True)

    def start(self):
        self.thread.start()

    def stop(self):
        self.httpd.shutdown()
        self.httpd.server_close()

    def _make_handler(self):
        bridge = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def _reply(self, code, body=None):
                data = json.dumps(body or {}).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def _authorized(self) -> bool:
                got = (self.headers.get("X-Recorder-Token") or "").encode()
                return hmac.compare_digest(got, bridge.token)

            def do_GET(self):
                if self.path != "/ping":
                    return self._reply(404)
                if not self._authorized():
                    return self._reply(403)
                # record_text: 拡張機能が入力値を送ってよいか（false なら拡張側で値を捨てる）
                self._reply(200, {"ok": True, "paused": bridge.rec.paused,
                                  "record_text": bool(bridge.rec.cfg.keyboard.record_text)})

            def do_POST(self):
                if self.path != "/event":
                    return self._reply(404)
                if not self._authorized():
                    return self._reply(403)
                try:
                    n = int(self.headers.get("Content-Length") or 0)
                except ValueError:
                    return self._reply(400)
                if n <= 0 or n > MAX_BODY:
                    return self._reply(413)
                try:
                    payload = json.loads(self.rfile.read(n))
                    if not isinstance(payload, dict):
                        raise ValueError
                except ValueError:
                    return self._reply(400)
                ts = payload.get("ts")
                ts = float(ts) if isinstance(ts, (int, float)) else time.time()
                bridge.rec.put(("browser", payload, ts))
                self._reply(200, {"ok": True})

        return Handler
