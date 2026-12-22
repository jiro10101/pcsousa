"""Mac で pcsousa を常時動かすための launchd エージェントを登録・解除する。

  .venv/bin/python contrib/mac/install_agents.py            登録（記録・取り込み・週次解析）
  .venv/bin/python contrib/mac/install_agents.py --web      見える化ページ（127.0.0.1:8095）も登録
  .venv/bin/python contrib/mac/install_agents.py --dry-run  書き出す plist を表示するだけ
  .venv/bin/python contrib/mac/install_agents.py --uninstall

登録するもの（~/Library/LaunchAgents/）
  jp.nestworks.pcsousa.recorder  ログイン時に記録を開始。異常終了したら launchd が再起動（Windows 版の見張りプロセスの代わり）
  jp.nestworks.pcsousa.ingest    30 分ごとに incoming/ を取り込む
  jp.nestworks.pcsousa.weekly    毎週土曜 13:00 に週次解析（スリープ中だった時は起きた後に実行される）
  jp.nestworks.pcsousa.web       （--web の時）見える化ページをこの Mac の中だけに配信
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "recorder"))
from recorder.macutil import launch_agent_plist  # noqa: E402

PREFIX = "jp.nestworks.pcsousa."
AGENTS_DIR = Path.home() / "Library" / "LaunchAgents"
LOG_DIR = Path.home() / "Library" / "Logs" / "pcsousa"


def build(python: str, data_root: Path, web: bool) -> dict[str, bytes]:
    logs = str(LOG_DIR)
    env = {"PATH": "/usr/bin:/bin:/usr/sbin:/sbin", "LANG": "ja_JP.UTF-8", "PYTHONUNBUFFERED": "1"}
    out = {
        "recorder": launch_agent_plist(
            PREFIX + "recorder", [python, "-m", "recorder"], run_at_load=True,
            keep_alive={"SuccessfulExit": False}, workdir=str(REPO / "recorder"), env=env,
            stdout=f"{logs}/recorder.out.log", stderr=f"{logs}/recorder.err.log"),
        "ingest": launch_agent_plist(
            PREFIX + "ingest", [python, "-m", "pcsousa.ingest"], start_interval=1800,
            workdir=str(REPO / "analyzer"), env=env, nice=10,
            stdout=f"{logs}/ingest.log", stderr=f"{logs}/ingest.log"),
        "weekly": launch_agent_plist(
            PREFIX + "weekly", ["/bin/bash", str(REPO / "contrib" / "mac" / "weekly.sh")],
            calendar={"Weekday": 6, "Hour": 13, "Minute": 0},           # 土曜 13:00（ローカル時刻）
            workdir=str(REPO / "analyzer"),
            env={**env, "PCSOUSA_REPO": str(REPO), "PCSOUSA_PYTHON": python}, nice=5,
            stdout=f"{logs}/weekly.log", stderr=f"{logs}/weekly.log"),
    }
    if web:
        out["web"] = launch_agent_plist(
            PREFIX + "web", [python, "-m", "http.server", "8095", "--bind", "127.0.0.1",
                             "--directory", str(data_root / "web")],
            run_at_load=True, keep_alive=True, env=env,
            stdout=f"{logs}/web.log", stderr=f"{logs}/web.log")
    return out


def launchctl(*args: str) -> int:
    return subprocess.call(["launchctl", *args], stderr=subprocess.DEVNULL)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--python", default=str(REPO / ".venv" / "bin" / "python"),
                    help="使う Python（権限を付ける実行ファイルと同じにする）")
    ap.add_argument("--data", default=str(Path.home() / "pcsousa" / "data"))
    ap.add_argument("--web", action="store_true", help="見える化ページの配信も登録する")
    ap.add_argument("--only", choices=["recorder", "ingest", "weekly", "web"], action="append")
    ap.add_argument("--uninstall", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args(argv)

    uid = os.getuid()
    names = a.only or ["recorder", "ingest", "weekly", "web"]
    if a.uninstall:
        for n in names:
            p = AGENTS_DIR / f"{PREFIX}{n}.plist"
            launchctl("bootout", f"gui/{uid}", str(p))
            if p.exists():
                p.unlink()
                print("解除:", p.name)
        print("記録データ（~/Library/Application Support/PCRecorder）と解析データは残してあります。")
        return 0

    plists = build(a.python, Path(a.data).expanduser(), a.web)
    plists = {k: v for k, v in plists.items() if k in names}
    if a.dry_run:
        for n, data in plists.items():
            print(f"--- {PREFIX}{n}.plist\n{data.decode()}")
        return 0
    if not Path(a.python).exists():
        print("Python が見つかりません:", a.python, "（先に contrib/mac/setup.sh を実行）", file=sys.stderr)
        return 1
    AGENTS_DIR.mkdir(parents=True, exist_ok=True)
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    for n, data in plists.items():
        p = AGENTS_DIR / f"{PREFIX}{n}.plist"
        launchctl("bootout", f"gui/{uid}", str(p))       # 登録済みなら入れ替える
        p.write_bytes(data)
        rc = launchctl("bootstrap", f"gui/{uid}", str(p))
        print(("登録: " if rc == 0 else f"登録に失敗(rc={rc}): ") + p.name)
    print("ログ:", LOG_DIR)
    return 0


if __name__ == "__main__":
    sys.exit(main())
