"""見張りプロセス（F-REC-00 異常終了時の自動再起動）。

Recorder を子プロセスとして起動し、終了コードが 0 以外（クラッシュ）なら待ってから
起動し直す。トレイの「記録を終了」は終了コード 0 なので、その場合は再起動しない。
"""
from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path

from .config import load_config

BACKOFF = [5, 10, 30, 60, 120, 300]


def child_command(argv: list) -> list:
    """Recorder 本体を起動するコマンド。exe（PyInstaller）なら自分自身を --child 付きで起動する。"""
    if getattr(sys, "frozen", False):
        return [sys.executable, "--child", *argv]
    return [sys.executable, "-m", "recorder", *argv]


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    cfg = load_config(argv[argv.index("--config") + 1] if "--config" in argv else None)
    log_path = Path(cfg.data_dir) / "logs" / "supervisor.log"
    log_path.parent.mkdir(parents=True, exist_ok=True)

    def log(msg):
        with open(log_path, "a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + msg + "\n")

    fails = 0
    while True:
        started = time.time()
        log("Recorder を起動します")
        code = subprocess.call(child_command(argv))
        if code == 0:
            log("Recorder が正常終了しました")
            return 0
        if time.time() - started > 600:
            fails = 0          # 10分以上動いていたら連続失敗の数え直し
        wait = BACKOFF[min(fails, len(BACKOFF) - 1)]
        fails += 1
        log(f"Recorder が異常終了しました（code={code}）。{wait}秒後に再起動します")
        time.sleep(wait)


if __name__ == "__main__":
    sys.exit(main())
