"""配布用 exe（pcsousa-recorder.exe）の入口。

  pcsousa-recorder.exe                見張りプロセスとして起動（通常。スタートアップから呼ばれる）
  pcsousa-recorder.exe --child        Recorder 本体（見張りプロセスが起動する）
  pcsousa-recorder.exe bundle [...]   解析に渡す束を書き出す（recorder.bundle と同じ引数）
  pcsousa-recorder.exe timeline [...] 今日のタイムラインを開く（recorder.timeline と同じ引数）
  pcsousa-recorder.exe --selftest OUT 部品が動くかを確かめて結果を OUT（JSON）に書く（CI 用）
"""
from __future__ import annotations

import json
import sys
import tempfile
import traceback


def selftest(out_path: str | None) -> int:
    """exe に必要な部品が入っているかを確かめる。必須の項目が失敗したら 1 を返す。"""
    results = {}

    def check(name, fn, required=True):
        try:
            detail = fn()
            results[name] = {"ok": True, "required": required, "detail": detail}
        except Exception as e:  # noqa: BLE001 - 失敗の内容をそのまま記録する
            results[name] = {"ok": False, "required": required, "error": f"{type(e).__name__}: {e}",
                             "trace": traceback.format_exc(limit=3)}

    def imports():
        import mss  # noqa: F401
        import pynput.keyboard  # noqa: F401
        import pynput.mouse  # noqa: F401
        import pystray  # noqa: F401
        import win32clipboard  # noqa: F401
        import win32crypt  # noqa: F401
        from . import app, bridge, bundle, consent, inputs, platform_win, tray  # noqa: F401
        return "ok"

    def crypto():
        from .crypto import Cipher, load_or_create_key
        with tempfile.TemporaryDirectory() as d:
            c = Cipher(load_or_create_key(d))
            c2 = Cipher(load_or_create_key(d))      # DPAPI で保護した鍵を読み直せるか
            assert c2.decrypt(c.encrypt(b"selftest")) == b"selftest"
        return "dpapi roundtrip ok"

    def webp():
        from PIL import Image
        from .screenshot import encode_webp
        data, _size = encode_webp(Image.new("RGB", (32, 32), "white"), 1600, 60)
        assert data[:4] == b"RIFF"
        return f"{len(data)} bytes"

    def screen():
        import mss
        with mss.mss() as s:
            shot = s.grab(s.monitors[1])
        return f"{shot.width}x{shot.height}"

    def uia():
        import uiautomation as auto
        return str(auto.GetRootControl().Name)

    def tk():
        import tkinter
        return tkinter.TkVersion

    check("imports", imports)
    check("crypto", crypto)
    check("webp", webp)
    check("tkinter", tk)
    check("screen", screen, required=False)   # CI の仮想環境では画面が無いことがある
    check("uia", uia, required=False)
    ok = all(r["ok"] for r in results.values() if r["required"])
    report = {"ok": ok, "frozen": bool(getattr(sys, "frozen", False)), "results": results}
    text = json.dumps(report, ensure_ascii=False, indent=1)
    if out_path:
        with open(out_path, "w", encoding="utf-8") as f:
            f.write(text)
    else:
        print(text)
    return 0 if ok else 1


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--selftest" in argv:
        i = argv.index("--selftest")
        return selftest(argv[i + 1] if i + 1 < len(argv) else None)
    if "--child" in argv:
        argv.remove("--child")
        from .__main__ import main as recorder_main
        return recorder_main(argv)
    if argv[:1] == ["bundle"]:
        from .bundle import main as bundle_main
        bundle_main(argv[1:])
        return 0
    if argv[:1] == ["timeline"]:
        from .timeline import main as timeline_main
        timeline_main(argv[1:])
        return 0
    from .supervisor import main as supervisor_main
    return supervisor_main(argv)


if __name__ == "__main__":
    sys.exit(main())
