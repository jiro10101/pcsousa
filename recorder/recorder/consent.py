"""初回起動時の同意画面。

何を記録し、何を記録しないかを説明して、同意を得てから記録を始める。
同時に、解析に渡す束の書き出し先（Google ドライブの同期フォルダなど）を選べるようにする。
同意の記録は data_dir/consent.json、書き出し先は data_dir/config.yaml の export.out_dir に保存する。
"""
from __future__ import annotations

import datetime as dt
import json
import os
import sys
from pathlib import Path

import yaml

CONSENT_VERSION = 1   # 説明の内容を大きく変えたら上げる（もう一度同意を取り直す）
CONSENT_FILE = "consent.json"

SUMMARY = """この PC の操作を記録し、繰り返している作業を見つけるためのアプリです。

記録するもの
・使っているアプリとウィンドウのタイトル
・クリックしたボタンなどの名前
・キー入力の回数とショートカット（打った文字は記録しません）
・画面のスクリーンショット（変化があった時と 30 秒ごと）
・ブラウザで開いたページとクリックした場所（Chrome 拡張を入れた場合）

記録しないもの
・打った文字、フォームに入力した値（設定で変えない限り）
・パスワード欄、パスワードマネージャ、ログイン画面、銀行のサイト
・一時停止中（Ctrl+Alt+Shift+P）の操作

記録はこの PC に暗号化して保存し、30 日で自動的に消えます。
下で書き出し先を選んだ場合だけ、1 時間ごとにそのフォルダへ解析用のファイルを書き出します
（メールアドレスや電話番号らしき文字列は伏せ字にします）。外部のサーバーには送りません。
記録中はタスクトレイに赤い丸が表示されます。"""

if sys.platform == "darwin":
    SUMMARY = (SUMMARY.replace("Ctrl+Alt+Shift+P", "control+option+shift+P")
               .replace("タスクトレイ", "メニューバー")
               .replace("この PC", "この Mac"))


def has_consent(data_dir: str) -> bool:
    try:
        data = json.loads((Path(data_dir) / CONSENT_FILE).read_text(encoding="utf-8"))
        return int(data.get("version", 0)) >= CONSENT_VERSION
    except (FileNotFoundError, ValueError, TypeError):
        return False


def save_consent(data_dir: str, export_dir: str = "", now: dt.datetime | None = None) -> None:
    root = Path(data_dir)
    root.mkdir(parents=True, exist_ok=True)
    record = {"version": CONSENT_VERSION, "agreed_at": (now or dt.datetime.now()).isoformat(timespec="seconds")}
    (root / CONSENT_FILE).write_text(json.dumps(record, ensure_ascii=False), encoding="utf-8")
    if export_dir:
        set_export_dir(data_dir, export_dir)


def set_export_dir(data_dir: str, export_dir: str) -> Path:
    """data_dir/config.yaml の export.out_dir を書き換える（ほかの設定は残す）。"""
    path = Path(data_dir) / "config.yaml"
    data = {}
    if path.exists():
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    data.setdefault("export", {})["out_dir"] = export_dir
    tmp = path.with_suffix(".tmp")
    tmp.write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False), encoding="utf-8")
    os.replace(tmp, path)
    return path


def mac_local_incoming() -> str:
    """macOS で 1 台完結にする時の書き出し先（解析側の incoming/）。"""
    return str(Path.home() / "pcsousa" / "data" / "incoming")


def guess_drive_folder() -> str:
    """Google ドライブ パソコン版の「マイドライブ」がありそうな場所を探す（見つからなければ空）。

    macOS では、同じ Mac の解析側（~/pcsousa/data/incoming）を既定にする。
    """
    if sys.platform == "darwin":
        return mac_local_incoming()
    candidates = []
    for letter in "GHIJKLMNOPQRSTUVWXYZ":
        candidates += [f"{letter}:\\マイドライブ", f"{letter}:\\My Drive"]
    home = Path.home()
    candidates += [str(home / "Google Drive" / "マイドライブ"), str(home / "Google Drive" / "My Drive"),
                   str(home / "Google Drive")]
    for c in candidates:
        if os.path.isdir(c):
            return os.path.join(c, "pcsousa", "incoming")
    return ""


def ask(data_dir: str, current_export: str = "") -> bool:  # pragma: no cover - 画面は Windows で目視確認
    """同意画面を出す。同意したら True（記録を始める）、やめたら False。"""
    import tkinter as tk
    from tkinter import filedialog, ttk

    result = {"ok": False}
    root = tk.Tk()
    root.title("pcsousa — 記録を始める前に")
    root.attributes("-topmost", True)
    root.resizable(False, False)
    frm = ttk.Frame(root, padding=16)
    frm.grid()
    ttk.Label(frm, text=SUMMARY, justify="left", wraplength=560).grid(column=0, row=0, columnspan=3, sticky="w")

    use_export = tk.BooleanVar(value=True)
    folder = tk.StringVar(value=current_export or guess_drive_folder())
    ttk.Separator(frm).grid(column=0, row=1, columnspan=3, sticky="ew", pady=10)
    ttk.Checkbutton(frm, text="解析用のファイルを次のフォルダに書き出す（Google ドライブの同期フォルダなど）",
                    variable=use_export).grid(column=0, row=2, columnspan=3, sticky="w")
    ttk.Entry(frm, textvariable=folder, width=64).grid(column=0, row=3, columnspan=2, sticky="ew", pady=4)

    def browse():
        d = filedialog.askdirectory(parent=root, title="書き出し先のフォルダ")
        if d:
            folder.set(os.path.normpath(d))
    ttk.Button(frm, text="参照…", command=browse).grid(column=2, row=3, padx=4)

    def agree():
        from tkinter import messagebox
        out = folder.get().strip() if use_export.get() else ""
        if use_export.get() and not out:
            messagebox.showwarning("書き出し先", "書き出し先のフォルダを選んでください（書き出さない場合はチェックを外してください）",
                                   parent=root)
            return
        if out:
            try:
                Path(out).mkdir(parents=True, exist_ok=True)
            except OSError as ex:
                messagebox.showerror("書き出し先", f"フォルダを作れませんでした:\n{out}\n{ex}", parent=root)
                return
        save_consent(data_dir, out)
        result["ok"] = True
        root.destroy()

    btns = ttk.Frame(frm)
    btns.grid(column=0, row=4, columnspan=3, sticky="e", pady=(12, 0))
    ttk.Button(btns, text="記録しないで終了", command=root.destroy).grid(column=0, row=0, padx=4)
    ttk.Button(btns, text="同意して記録を始める", command=agree).grid(column=1, row=0)
    root.protocol("WM_DELETE_WINDOW", root.destroy)
    root.mainloop()
    return result["ok"]


def ask_terminal(data_dir: str, export_dir: str = "", inp=input, out=print) -> bool:
    """ターミナルで同意を取る（macOS の初回セットアップ用。launchd から起動すると画面を出しにくいため）。"""
    out(SUMMARY)
    out("")
    out(f"解析用ファイルの書き出し先: {export_dir or '(書き出さない)'}")
    ans = inp("同意して記録を始めますか？ [y/N]: ").strip().lower()
    if ans not in ("y", "yes", "はい"):
        out("同意しなかったため、記録は始めません。")
        return False
    if export_dir:
        Path(export_dir).mkdir(parents=True, exist_ok=True)
    save_consent(data_dir, export_dir)
    out("同意を保存しました。")
    return True


def main(argv=None) -> int:
    import argparse
    from .config import load_config
    ap = argparse.ArgumentParser(prog="recorder.consent", description="記録の同意をターミナルで取る")
    ap.add_argument("--config")
    ap.add_argument("--export", default=None, help="解析用ファイルの書き出し先（既定: 同じ Mac の incoming）")
    a = ap.parse_args(argv)
    cfg = load_config(a.config)
    if has_consent(cfg.data_dir):
        print("すでに同意済みです:", Path(cfg.data_dir) / CONSENT_FILE)
        return 0
    export = a.export if a.export is not None else (cfg.export.out_dir or guess_drive_folder())
    return 0 if ask_terminal(cfg.data_dir, export) else 1


if __name__ == "__main__":
    raise SystemExit(main())
