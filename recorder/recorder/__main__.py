"""起動: python -m recorder [--config PATH] [--no-tray]

ふだんは見張りプロセス（recorder.supervisor）経由で起動する。配布用 exe では
スタートアップの pcsousa-recorder.exe が見張りプロセスになり、これを --child 付きで起動する。
初回は同意画面（recorder.consent）を出し、同意されなければ記録せずに終了する。
"""
from __future__ import annotations

import argparse
import logging
import logging.handlers
import sys
import threading
from pathlib import Path

from .config import load_config


def setup_logging(data_dir: str, console: bool) -> None:
    log_dir = Path(data_dir) / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    handlers = [logging.handlers.RotatingFileHandler(
        log_dir / "recorder.log", maxBytes=2_000_000, backupCount=3, encoding="utf-8")]
    if console:
        handlers.append(logging.StreamHandler())
    logging.basicConfig(level=logging.INFO, handlers=handlers,
                        format="%(asctime)s %(levelname)s %(threadName)s %(name)s: %(message)s")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="recorder")
    ap.add_argument("--config")
    ap.add_argument("--no-tray", action="store_true", help="トレイを出さずコンソールで動かす（Ctrl+Cで終了）")
    a = ap.parse_args(argv)

    if sys.platform not in ("win32", "darwin"):
        print("このRecorderはWindows・macOS用です（テストは pytest で実行できます）", file=sys.stderr)
        return 2
    is_mac = sys.platform == "darwin"

    cfg = load_config(a.config)
    setup_logging(cfg.data_dir, console=a.no_tray)
    log = logging.getLogger("recorder")

    if is_mac:
        from .platform_mac import MacPlatform as PlatformImpl
        from .platform_mac import acquire_single_instance
        mutex = acquire_single_instance(cfg.data_dir)
    else:
        from .platform_win import WindowsPlatform as PlatformImpl
        from .platform_win import acquire_single_instance
        mutex = acquire_single_instance()
    if mutex is None:
        log.info("すでに起動しています。終了します。")
        return 0

    from . import consent
    if not consent.has_consent(cfg.data_dir):
        if not consent.ask(cfg.data_dir, cfg.export.out_dir):
            log.info("同意されなかったため、記録せずに終了します")
            return 0      # 正常終了なので見張りプロセスも再起動しない
        cfg = load_config(a.config)   # 同意画面で選んだ書き出し先を読み直す

    if is_mac:
        from . import macperm
        try:
            st = macperm.status()
            log.info("macOS の権限: %s", st)
            if not (st["accessibility"] and st["screen_recording"]):
                log.warning("未許可の権限があります（python -m recorder.macperm --request）。"
                            "許可されていない部分は記録されません")
        except Exception:
            log.warning("macOS の権限を確認できませんでした", exc_info=True)
    else:
        # 高DPI環境で座標とスクショの大きさがずれないようにする
        try:
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(2)
        except Exception:
            pass

    from .app import Recorder
    from .bridge import BridgeServer, load_or_create_token
    from .crypto import Cipher, load_or_create_key
    from .inputs import Hotkeys, InputHooks
    from .storage import EventStore
    from .timeline import open_today
    from .tray import ask_task_name

    cipher = Cipher(load_or_create_key(cfg.data_dir))
    store = EventStore(cfg.data_dir, cipher)
    rec = Recorder(cfg, PlatformImpl(cfg.uia), store)

    def task_toggle():
        if rec.task:
            rec.command("task_end")
        else:
            ask_task_name(lambda name: rec.command("task_start", name))

    worker = threading.Thread(target=rec.run, name="recorder", daemon=False)
    hooks = InputHooks(rec)
    hotkeys = Hotkeys(rec, cfg.hotkeys, task_toggle)
    token = load_or_create_token(cfg.data_dir, cfg.bridge.token)
    bridge = None
    if cfg.bridge.enabled:
        try:
            bridge = BridgeServer(rec, cfg.bridge.port, token)
        except OSError:
            log.exception("ブラウザ連携のポート %d を開けません（ブラウザ連携なしで続行）", cfg.bridge.port)

    worker.start()
    hooks.start()
    hotkeys.start()
    if bridge:
        bridge.start()
    log.info("記録を開始しました: %s", cfg.data_dir)

    def shutdown():
        hooks.stop()
        hotkeys.stop()
        if bridge:
            bridge.stop()
        rec.stop()

    try:
        if a.no_tray:
            print("記録中… Ctrl+C で終了")
            while worker.is_alive():
                worker.join(0.5)
        else:
            from .tray import Tray
            tray = Tray(rec, token, on_quit=shutdown, open_timeline=lambda: open_today(a.config))
            tray.run()       # 「記録を終了」で戻る
    except KeyboardInterrupt:
        pass
    finally:
        shutdown()
        worker.join(10)
    log.info("記録を終了しました")
    return 0


if __name__ == "__main__":
    sys.exit(main())
