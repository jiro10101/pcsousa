"""macOS の権限の確認と要求。

  python -m recorder.macperm            いまの状態を表示する
  python -m recorder.macperm --request  まだ許可されていない権限の確認ダイアログを出す

権限は「実際に動いている Python の実行ファイル」に付く。launchd から起動する時と同じ Python
（.venv/bin/python が指す実体）で実行すること。許可した後は Recorder を再起動する。
"""
from __future__ import annotations

import argparse
import ctypes
import ctypes.util
import json
import os
import sys

# IOHIDCheckAccess / IOHIDRequestAccess の種類と戻り値
_LISTEN_EVENT = 1
_GRANTED, _DENIED, _UNKNOWN = 0, 1, 2

SETTINGS_URL = {
    "accessibility": "x-apple.systempreferences:com.apple.preference.security?Privacy_Accessibility",
    "input_monitoring": "x-apple.systempreferences:com.apple.preference.security?Privacy_ListenEvent",
    "screen_recording": "x-apple.systempreferences:com.apple.preference.security?Privacy_ScreenCapture",
}


def _iokit():
    path = ctypes.util.find_library("IOKit") or "/System/Library/Frameworks/IOKit.framework/IOKit"
    lib = ctypes.cdll.LoadLibrary(path)
    lib.IOHIDCheckAccess.restype = ctypes.c_uint32
    lib.IOHIDCheckAccess.argtypes = [ctypes.c_uint32]
    lib.IOHIDRequestAccess.restype = ctypes.c_bool
    lib.IOHIDRequestAccess.argtypes = [ctypes.c_uint32]
    return lib


def status() -> dict:
    import ApplicationServices as AS
    import Quartz
    out = {"python": os.path.realpath(sys.executable)}
    out["accessibility"] = bool(AS.AXIsProcessTrusted())
    try:
        out["screen_recording"] = bool(Quartz.CGPreflightScreenCaptureAccess())
    except Exception:
        out["screen_recording"] = None
    try:
        out["input_monitoring"] = {_GRANTED: True, _DENIED: False}.get(_iokit().IOHIDCheckAccess(_LISTEN_EVENT))
    except Exception:
        out["input_monitoring"] = None
    return out


def request() -> None:
    """未許可のものだけ確認ダイアログを出す（macOS が出すのは各権限につき最初の 1 回だけ）。"""
    import ApplicationServices as AS
    import Quartz
    st = status()
    if not st["accessibility"]:
        AS.AXIsProcessTrustedWithOptions({AS.kAXTrustedCheckOptionPrompt: True})
    if st["input_monitoring"] is not True:
        try:
            _iokit().IOHIDRequestAccess(_LISTEN_EVENT)
        except Exception:
            pass
    if not st["screen_recording"]:
        try:
            Quartz.CGRequestScreenCaptureAccess()
        except Exception:
            pass


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="recorder.macperm")
    ap.add_argument("--request", action="store_true", help="未許可の権限の確認ダイアログを出す")
    ap.add_argument("--open", choices=sorted(SETTINGS_URL), help="システム設定の該当画面を開く")
    a = ap.parse_args(argv)
    if sys.platform != "darwin":
        print("macOS 専用です", file=sys.stderr)
        return 2
    if a.open:
        import subprocess
        subprocess.call(["open", SETTINGS_URL[a.open]])
        return 0
    if a.request:
        request()
    st = status()
    print(json.dumps(st, ensure_ascii=False, indent=1))
    ok = st["accessibility"] and st["screen_recording"] and st["input_monitoring"] is not False
    if not ok:
        print("\n未許可の権限があります。システム設定 → プライバシーとセキュリティ で、上の python を許可してください。",
              file=sys.stderr)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
