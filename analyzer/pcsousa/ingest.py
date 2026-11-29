"""incoming/*.tar.gz を .sha256 で照合し、raw/YYYY-MM-DD/ に展開する。

- 照合 OK → raw/<日付>/ を丸ごと置き換え（同じ日は全量で上書き送信されるため）→ tar.gz は archive/ へ
- 照合 NG・.sha256 なし・更新直後（送信中かもしれない）→ 何もせず残す
- 展開した日は操作ステップ（db/steps/）も作り直す
"""
import argparse
import datetime as dt
import hashlib
import json
import re
import shutil
import tarfile
import time
from pathlib import Path

from . import steps
from .common import check_disk, ensure_dirs, load_config, log, setup_logging

NAME_RE = re.compile(r"^(?P<host>[A-Za-z0-9._-]+)_(?P<date>\d{4}-\d{2}-\d{2})\.tar\.gz$")


def sha256_of(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def expected_sha(sha_path):
    text = sha_path.read_text().strip()
    m = re.match(r"^([0-9a-fA-F]{64})\b", text)
    return m.group(1).lower() if m else None


def extract_bundle(tar_path, date, raw_dir):
    """一時ディレクトリに展開してから raw/<date> と入れ替える。"""
    tmp = raw_dir / f".tmp-{date}-{int(time.time() * 1000)}"
    tmp.mkdir(mode=0o700)
    try:
        with tarfile.open(tar_path, "r:gz") as tf:
            for m in tf.getmembers():
                top = Path(m.name).parts[0] if m.name else ""
                if top != date:
                    raise ValueError(f"想定外のパス: {m.name}")
            tf.extractall(tmp, filter="data")
        src = tmp / date
        if not (src / "events.jsonl").is_file():
            raise ValueError("events.jsonl がありません")
        dest = raw_dir / date
        old = None
        if dest.exists():
            old = raw_dir / f".old-{date}-{int(time.time() * 1000)}"
            dest.rename(old)
        src.rename(dest)
        if old:
            shutil.rmtree(old)
        return dest
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def prune_archive(archive_dir, keep_days, now=None):
    now = now or time.time()
    for p in archive_dir.iterdir():
        if p.is_file() and now - p.stat().st_mtime > keep_days * 86400:
            p.unlink()


def ingest(cfg, now=None):
    """取り込んだ日付のリストを返す。"""
    now = now or time.time()
    paths = cfg["paths"]
    done = []
    log_path = paths["db"] / "ingest_log.jsonl"
    for tar_path in sorted(paths["incoming"].glob("*.tar.gz")):
        m = NAME_RE.match(tar_path.name)
        if not m:
            log.warning("名前が想定外なのでスキップ: %s", tar_path.name)
            continue
        date = m.group("date")
        sha_path = tar_path.with_name(tar_path.name + ".sha256")
        if not sha_path.exists():
            log.info("%s: .sha256 がまだ無いので待つ", tar_path.name)
            continue
        if now - max(tar_path.stat().st_mtime, sha_path.stat().st_mtime) < cfg["ingest"]["min_age_sec"]:
            log.info("%s: 更新直後なので次回に回す", tar_path.name)
            continue
        want = expected_sha(sha_path)
        got = sha256_of(tar_path)
        if want != got:
            log.warning("%s: SHA256 不一致（壊れ or 送信途中）。残しておく", tar_path.name)
            continue
        try:
            dest = extract_bundle(tar_path, date, paths["raw"])
        except (tarfile.TarError, ValueError, OSError) as e:
            log.error("%s: 展開に失敗: %s。残しておく", tar_path.name, e)
            continue
        n_steps = steps.build_day(cfg, date)
        keep = cfg["ingest"]["archive_keep_days"]
        for p in (tar_path, sha_path):
            if keep > 0:
                p.replace(paths["archive"] / p.name)
            else:
                p.unlink()
        rec = {"at": dt.datetime.now().isoformat(timespec="seconds"), "file": tar_path.name,
               "host": m.group("host"), "date": date, "sha256": got, "steps": n_steps}
        with open(log_path, "a") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        log.info("%s → %s（ステップ %d）", tar_path.name, dest, n_steps)
        done.append(date)
    if cfg["ingest"]["archive_keep_days"] > 0:
        prune_archive(paths["archive"], cfg["ingest"]["archive_keep_days"], now)
    return done


def main(argv=None):
    ap = argparse.ArgumentParser(description="incoming/ の受信データを raw/ に取り込む")
    ap.add_argument("--config")
    ap.add_argument("--rebuild-steps", action="store_true", help="raw/ の全日付のステップを作り直す")
    args = ap.parse_args(argv)
    setup_logging()
    cfg = load_config(args.config)
    ensure_dirs(cfg)
    if ingest(cfg):
        # 操作ヒートマップに新しい日を反映する
        from . import dashboard
        dashboard.build(cfg)
    if args.rebuild_steps:
        for d in sorted(p.name for p in cfg["paths"]["raw"].iterdir() if p.is_dir() and not p.name.startswith(".")):
            log.info("%s: ステップ %d", d, steps.build_day(cfg, d))
    free = check_disk(cfg, dt.date.today().isoformat())
    log.info("空き容量 %.1fGB", free)


if __name__ == "__main__":
    main()
