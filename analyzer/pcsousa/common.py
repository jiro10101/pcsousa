"""設定読み込み・ログ・通知・状態ファイルなどの共通処理。"""
import json
import logging
import os
import shutil
import subprocess
import tomllib
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG = HERE / "config.toml"
EXAMPLE_CONFIG = HERE / "config.example.toml"

log = logging.getLogger("pcsousa")


def setup_logging():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")


def load_config(path=None):
    """設定を読む。config.toml が無ければ config.example.toml を使う。

    paths.root が相対パスなら設定ファイルのあるフォルダからの相対とみなす。
    環境変数 PCSOUSA_CONFIG / PCSOUSA_ROOT / PCSOUSA_LLM_URL で上書きできる（Colab 用）。
    """
    path = path or os.environ.get("PCSOUSA_CONFIG")
    if not path:
        path = DEFAULT_CONFIG if DEFAULT_CONFIG.exists() else EXAMPLE_CONFIG
    path = Path(path)
    with open(path, "rb") as f:
        cfg = tomllib.load(f)
    root = Path(os.environ.get("PCSOUSA_ROOT") or cfg["paths"]["root"]).expanduser()
    if not root.is_absolute():
        root = (path.parent / root).resolve()
    if os.environ.get("PCSOUSA_LLM_URL"):
        cfg["llm"]["base_url"] = os.environ["PCSOUSA_LLM_URL"]
    if os.environ.get("PCSOUSA_LLM_MODEL"):
        cfg["llm"]["model"] = os.environ["PCSOUSA_LLM_MODEL"]
    cfg["paths"]["root"] = root
    for name in ("incoming", "raw", "db", "reports", "archive", "logs"):
        cfg["paths"][name] = root / name
    return cfg


def ensure_dirs(cfg):
    os.umask(0o077)
    for name in ("raw", "db", "reports", "archive", "logs"):
        cfg["paths"][name].mkdir(mode=0o700, parents=True, exist_ok=True)


def read_state(cfg):
    p = cfg["paths"]["db"] / "state.json"
    try:
        return json.loads(p.read_text())
    except (FileNotFoundError, ValueError):
        return {}


def write_state(cfg, state):
    p = cfg["paths"]["db"] / "state.json"
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, ensure_ascii=False, indent=1))
    tmp.replace(p)


def notify(cfg, message):
    """スマホ等への通知。設定が無ければログに出すだけ。失敗しても処理は止めない。"""
    log.info("通知: %s", message)
    cmd = cfg.get("notify", {}).get("command", "").strip()
    if not cmd:
        return
    try:
        subprocess.run(cmd, shell=True, input=message.encode(), timeout=30, check=True,
                       stdout=subprocess.DEVNULL)
    except Exception as e:  # noqa: BLE001 - 通知失敗で本処理を落とさない
        log.warning("通知に失敗: %s", e)


def check_disk(cfg, today):
    """空き容量が閾値を下回ったら 1 日 1 回通知する。空き GB を返す。"""
    free_gb = shutil.disk_usage(cfg["paths"]["root"]).free / 1024**3
    if free_gb < cfg["disk"]["min_free_gb"]:
        state = read_state(cfg)
        if state.get("disk_warned") != today:
            notify(cfg, f"[pcsousa] データ置き場の空きが {free_gb:.1f}GB です（閾値 {cfg['disk']['min_free_gb']}GB）。"
                        "保持期間の短縮か NVMe への移動を検討してください。")
            state["disk_warned"] = today
            write_state(cfg, state)
    return free_gb
