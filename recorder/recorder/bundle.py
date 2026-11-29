"""解析に渡す日ごとの束（tar.gz + .sha256）を作って、指定フォルダに書き出す。

  python -m recorder.bundle                    # 今日と昨日（設定の export.out_dir へ）
  python -m recorder.bundle 2026-10-15 --out G:\\マイドライブ\\pcsousa\\incoming

書き出し先を Google ドライブ パソコン版の同期フォルダにすると、Colab のノートブックが
そのまま取り込める。形式は解析側（analyzer/pcsousa/ingest.py）が受け取るもの:

  <host>_<日付>.tar.gz         中身は <日付>/events.jsonl, <日付>/shots/*.webp, <日付>/manifest.json
  <host>_<日付>.tar.gz.sha256  "<sha256>  <ファイル名>"

同じ日は全量で作り直して上書きする（解析側も日単位で置き換える）。
書き出す前に、イベントの文字列からメールアドレス・電話番号・カード番号らしきものを伏せ字にする。
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import re
import shutil
import tarfile
import tempfile
from pathlib import Path

from .config import load_config
from .crypto import Cipher, load_or_create_key
from .storage import iter_events, read_shot

SCHEMA = "pcrecorder/plaintext-1"
HOST_RE = re.compile(r"^[A-Za-z0-9._-]+$")

# 伏せ字にするもの（誤検出しても困らない側に倒す）
_PII = [
    (re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"), "<email>"),
    (re.compile(r"\b(?:\d[ -]?){13,16}\b"), "<card>"),
    (re.compile(r"(?<!\d)0\d{1,4}-\d{1,4}-\d{3,4}(?!\d)"), "<tel>"),
    (re.compile(r"(?<!\d)0[789]0\d{8}(?!\d)"), "<tel>"),
]


def scrub_text(s: str) -> str:
    for pat, repl in _PII:
        s = pat.sub(repl, s)
    return s


def scrub(obj):
    """dict / list の中の文字列をすべて伏せ字処理する。"""
    if isinstance(obj, str):
        return scrub_text(obj)
    if isinstance(obj, dict):
        return {k: scrub(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [scrub(v) for v in obj]
    return obj


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def build(data_dir: str, cipher: Cipher, date: str, out_dir: str, host: str = "pc",
          shots: bool = True, now: dt.datetime | None = None) -> Path | None:
    """date の束を out_dir に書き出し、tar.gz のパスを返す。その日の記録が無ければ None。"""
    if not HOST_RE.match(host):
        raise ValueError(f"host に使えない文字があります: {host!r}")
    events = list(iter_events(data_dir, cipher, date))
    if not events:
        return None
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    name = f"{host}_{date}.tar.gz"
    with tempfile.TemporaryDirectory(prefix="pcrec-") as tmp:
        day = Path(tmp) / date
        (day / "shots").mkdir(parents=True)
        n_shots = 0
        with open(day / "events.jsonl", "w", encoding="utf-8") as f:
            for ev in events:
                if ev.get("type") == "screenshot" and "file" in ev:
                    fname = Path(ev["file"]).name.removesuffix(".enc")
                    if shots:
                        try:
                            (day / "shots" / fname).write_bytes(read_shot(data_dir, cipher, ev["file"]))
                            n_shots += 1
                        except FileNotFoundError:
                            pass   # 保持期間切れで削除済み
                    ev = {**ev, "file": fname}
                f.write(json.dumps(scrub(ev), ensure_ascii=False) + "\n")
        manifest = {"schema": SCHEMA, "host": host, "date": date, "events": len(events),
                    "shots": n_shots, "created": (now or dt.datetime.now()).isoformat(timespec="seconds")}
        (day / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")

        tar_tmp = Path(tmp) / name
        with tarfile.open(tar_tmp, "w:gz") as tf:
            tf.add(day, arcname=date)
        digest = _sha256(tar_tmp)
        # 同期ソフトが書きかけを拾わないよう、tar.gz を置いてから .sha256 を置く（解析側は .sha256 を待つ）
        dest = out / name
        part = out / (name + ".part")
        shutil.copyfile(tar_tmp, part)
        os.replace(part, dest)
        sha_part = out / (name + ".sha256.part")
        sha_part.write_text(f"{digest}  {name}\n", encoding="ascii")
        os.replace(sha_part, out / (name + ".sha256"))
    return dest


def main(argv=None):
    ap = argparse.ArgumentParser(description="解析に渡す日ごとの束（tar.gz）を書き出す")
    ap.add_argument("dates", nargs="*", help="YYYY-MM-DD（省略時は今日と昨日）")
    ap.add_argument("--out", help="書き出し先（省略時は設定の export.out_dir）")
    ap.add_argument("--no-shots", action="store_true", help="スクリーンショットを含めない")
    ap.add_argument("--config")
    a = ap.parse_args(argv)
    cfg = load_config(a.config)
    out = a.out or cfg.export.out_dir
    if not out:
        ap.error("書き出し先がありません。--out か config.yaml の export.out_dir を指定してください")
    today = dt.date.today()
    dates = a.dates or [(today - dt.timedelta(days=1)).isoformat(), today.isoformat()]
    cipher = Cipher(load_or_create_key(cfg.data_dir))
    for d in dates:
        dt.date.fromisoformat(d)
        p = build(cfg.data_dir, cipher, d, out, cfg.export.host, shots=cfg.export.shots and not a.no_shots)
        print(f"{d}: {p if p else '記録なし'}")


if __name__ == "__main__":
    main()
