"""イベント・スクリーンショットの保存（F-STO-01, F-STO-03）。

レイアウト（data_dir 配下）:
  events/YYYY-MM-DD/events-HH.jsonl.enc   1行 = 1イベント（JSONをFernetで暗号化した1トークン）
  shots/YYYY-MM-DD/HHMMSS_mmm.webp.enc    スクリーンショット（ファイル単位で暗号化）
行単位で暗号化しているので、異常終了しても書き込み済みの行はそのまま読める。
"""
from __future__ import annotations

import datetime as dt
import json
import logging
import re
import shutil
import threading
from pathlib import Path
from typing import Iterator

from .crypto import Cipher, InvalidToken

log = logging.getLogger(__name__)
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


class EventStore:
    def __init__(self, data_dir: str, cipher: Cipher):
        self.data_dir = Path(data_dir)
        self.events_root = self.data_dir / "events"
        self.shots_root = self.data_dir / "shots"
        self.cipher = cipher
        self._lock = threading.Lock()
        self._fh = None
        self._cur_path: Path | None = None
        self.events_written = 0
        self.shots_written = 0
        self.bytes_written = 0

    def _path_for(self, ts: float) -> Path:
        t = dt.datetime.fromtimestamp(ts)
        return self.events_root / t.strftime("%Y-%m-%d") / f"events-{t:%H}.jsonl.enc"

    def write(self, event: dict) -> None:
        line = json.dumps(event, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        token = self.cipher.encrypt(line) + b"\n"
        with self._lock:
            path = self._path_for(event["ts"])
            if path != self._cur_path:
                if self._fh:
                    self._fh.close()
                path.parent.mkdir(parents=True, exist_ok=True)
                self._fh = open(path, "ab")
                self._cur_path = path
            self._fh.write(token)
            self._fh.flush()
            self.events_written += 1
            self.bytes_written += len(token)

    def save_shot(self, ts: float, data: bytes, ext: str = "webp") -> str:
        t = dt.datetime.fromtimestamp(ts)
        rel = Path(t.strftime("%Y-%m-%d")) / f"{t:%H%M%S}_{t.microsecond // 1000:03d}.{ext}.enc"
        path = self.shots_root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        blob = self.cipher.encrypt(data)
        path.write_bytes(blob)
        self.shots_written += 1
        self.bytes_written += len(blob)
        return rel.as_posix()

    def close(self) -> None:
        with self._lock:
            if self._fh:
                self._fh.close()
                self._fh = None
                self._cur_path = None


def iter_events(data_dir: str, cipher: Cipher, date: str) -> Iterator[dict]:
    """指定日のイベントを時刻順に返す。壊れた行（書き込み途中の終了など）は飛ばす。"""
    day = Path(data_dir) / "events" / date
    if not day.is_dir():
        return
    for path in sorted(day.glob("events-*.jsonl.enc")):
        with open(path, "rb") as f:
            for n, raw in enumerate(f, 1):
                raw = raw.strip()
                if not raw:
                    continue
                try:
                    yield json.loads(cipher.decrypt(raw))
                except (InvalidToken, ValueError):
                    log.warning("読めない行を飛ばしました: %s:%d", path.name, n)


def read_shot(data_dir: str, cipher: Cipher, rel: str) -> bytes:
    return cipher.decrypt((Path(data_dir) / "shots" / rel).read_bytes())


def list_dates(data_dir: str) -> list[str]:
    root = Path(data_dir) / "events"
    if not root.is_dir():
        return []
    return sorted(p.name for p in root.iterdir() if p.is_dir() and DATE_RE.match(p.name))


def purge_old(data_dir: str, retention_days: int, today: dt.date | None = None) -> list[str]:
    """保持期間を過ぎた日付フォルダを削除する。削除したパスを返す。"""
    today = today or dt.date.today()
    cutoff = today - dt.timedelta(days=retention_days)
    removed = []
    for sub in ("events", "shots"):
        root = Path(data_dir) / sub
        if not root.is_dir():
            continue
        for p in root.iterdir():
            if p.is_dir() and DATE_RE.match(p.name):
                if dt.date.fromisoformat(p.name) < cutoff:
                    shutil.rmtree(p, ignore_errors=True)
                    removed.append(str(p))
    return removed
