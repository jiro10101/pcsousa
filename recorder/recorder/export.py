"""暗号化された記録を平文で書き出す（解析側へ渡す・中身を確認する用）。

  python -m recorder.export 2026-10-15 --out D:\\export [--shots]

DPAPIで保護された鍵を使うため、記録したWindowsユーザーで実行すること。
書き出したファイルは平文なので扱いに注意。
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from .config import load_config
from .crypto import Cipher, load_or_create_key
from .storage import iter_events, read_shot


def export(date: str, out: str, shots: bool, config: str | None = None) -> tuple[int, int]:
    cfg = load_config(config)
    cipher = Cipher(load_or_create_key(cfg.data_dir))
    out_dir = Path(out) / date
    out_dir.mkdir(parents=True, exist_ok=True)
    n_ev = n_shot = 0
    with open(out_dir / "events.jsonl", "w", encoding="utf-8") as f:
        for ev in iter_events(cfg.data_dir, cipher, date):
            f.write(json.dumps(ev, ensure_ascii=False) + "\n")
            n_ev += 1
            if shots and ev["type"] == "screenshot":
                dst = out_dir / "shots" / Path(ev["file"]).name.removesuffix(".enc")
                dst.parent.mkdir(exist_ok=True)
                try:
                    dst.write_bytes(read_shot(cfg.data_dir, cipher, ev["file"]))
                    n_shot += 1
                except FileNotFoundError:
                    pass   # 保持期間切れで削除済み
    return n_ev, n_shot


def main(argv=None):
    ap = argparse.ArgumentParser(description="記録を平文で書き出す")
    ap.add_argument("date")
    ap.add_argument("--out", required=True)
    ap.add_argument("--shots", action="store_true", help="スクリーンショットも復号して書き出す")
    ap.add_argument("--config")
    a = ap.parse_args(argv)
    n_ev, n_shot = export(a.date, a.out, a.shots, a.config)
    print(f"イベント {n_ev} 件、スクリーンショット {n_shot} 枚を書き出しました → {Path(a.out) / a.date}")


if __name__ == "__main__":
    main()
