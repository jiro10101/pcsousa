"""お試し用の合成データ（架空の 1 週間分の PC 操作）を作り、incoming/ に束として置く。

  python -m pcsousa.sample                       # 昨日までの 7 日分
  python -m pcsousa.sample --end-date 2026-10-18 --days 5

記録アプリを入れる前に、Colab のノートブックや解析の流れを試すためのもの。
平日は「Excel の経費一覧から経費精算システムへ転記する」作業を 1 日 3 回繰り返す、という筋書き。
人名・メールアドレス・URL はすべて架空（example.com）。
"""
import argparse
import datetime as dt
import hashlib
import io
import json
import os
import random
import tarfile
import time
from pathlib import Path

from .common import ensure_dirs, load_config, log, setup_logging

HOST = "sample"
SCHEMA = "pcrecorder/plaintext-1"


class Day:
    def __init__(self, date, rng):
        self.date = date
        self.rng = rng
        self.events = []
        self.shots = {}   # ファイル名 -> 画像 bytes
        self.t = None

    def at(self, hh, mm):
        self.t = dt.datetime.combine(self.date, dt.time(hh, mm)).timestamp() + self.rng.uniform(0, 90)

    def ev(self, type_, gap=(1.0, 4.0), **fields):
        self.t += self.rng.uniform(*gap)
        e = {"ts": round(self.t, 3), "t": dt.datetime.fromtimestamp(self.t).isoformat(timespec="milliseconds"),
             "type": type_}
        e.update(fields)
        self.events.append(e)
        return e

    def window(self, process, title):
        self.ev("window", change="focus", process=process, title=title, hwnd=1, pid=100)
        self.shot(process, title)

    def shot(self, app, title):
        name = dt.datetime.fromtimestamp(self.t).strftime("%H%M%S") + f"_{len(self.shots):03d}.webp"
        self.shots[name] = _screen(title, self.rng)
        self.ev("screenshot", gap=(0.4, 0.8), file=name, app=app, trigger="window", w=640, h=400)

    def typing(self, app, name, n_keys):
        self.ev("text_input", gap=(3, 12), app=app, element={"name": name, "type": "EditControl", "is_password": False},
                keys=n_keys, backspaces=self.rng.randint(0, 3), reason="enter", no_text="disabled")


# 架空の画面の中身（日本語フォントが無い環境でも描けるよう英数字だけで書く）
SCREENS = {
    "経費一覧.xlsx - Excel": ("Expenses.xlsx - Excel", ["Date", "Item", "Amount", "Status"],
                           lambda r: [f"12/{r.randint(1, 28):02d}", r.choice(["Taxi", "Train", "Lunch", "Books"]),
                                      f"{r.randint(5, 300) * 10:,}", r.choice(["todo", "done"])]),
    "経費精算システム - Google Chrome": ("expense.example.com/claims/new - Expense claim form", ["Field", "Value"],
                                   lambda r: [r.choice(["Amount", "Category", "Date", "Memo"]), "[ input box ]"]),
    "受信トレイ - Outlook": ("Inbox - Outlook", ["From", "Subject"],
                         lambda r: [r.choice(["sales", "hr", "boss"]) + "@example.com", r.choice(["Weekly report", "Meeting", "Invoice"])]),
    "チャット | Microsoft Teams": ("Chat | Microsoft Teams", ["Who", "Message"],
                              lambda r: [r.choice(["A", "B", "C"]), r.choice(["ok", "thanks", "see you at 3pm"])]),
    "日報.docx - Word": ("DailyReport.docx - Word", ["Daily report"], lambda r: ["Today I processed expense claims."]),
    "Expense claim submitted": ("expense.example.com - Claim submitted", ["Result"], lambda r: ["Your claim has been submitted."]),
}


def _screen(title, rng):
    """架空の画面（題名・表の見出し・数行のデータ）を webp で作る。"""
    from PIL import Image, ImageDraw

    caption, header, row = SCREENS.get(title, (title.encode("ascii", "replace").decode(), ["-"], lambda r: ["-"]))
    im = Image.new("RGB", (640, 400), (243, 244, 246))
    d = ImageDraw.Draw(im)
    d.rectangle((0, 0, 640, 28), fill=(31, 111, 139))
    d.text((10, 8), caption, fill="white")
    col = 600 // len(header)
    for i, h in enumerate(header):
        d.text((24 + i * col, 44), h, fill=(20, 20, 20))
    for n, y in enumerate(range(68, 360, 26)):
        d.rectangle((20, y, 620, y + 20), outline=(200, 204, 212))
        if n < 8:
            for i, v in enumerate(row(rng)):
                d.text((24 + i * col, y + 5), str(v), fill=(60, 60, 60))
    buf = io.BytesIO()
    im.save(buf, "WEBP", quality=60)
    return buf.getvalue()


def _expense(d, n_rows):
    d.window("EXCEL.EXE", "経費一覧.xlsx - Excel")
    for _ in range(n_rows):
        d.ev("click", app="EXCEL.EXE", element={"name": f"B{d.rng.randint(2, 40)}", "type": "DataItemControl"})
        d.ev("key_combo", gap=(0.5, 1.5), app="EXCEL.EXE", combo="ctrl+c")
        d.ev("clipboard", gap=(0.1, 0.3), app="EXCEL.EXE", formats=["unicode"], length=d.rng.randint(3, 8))
        d.window("chrome.exe", "経費精算システム - Google Chrome")
        d.ev("browser_nav", app="chrome.exe", url="https://expense.example.com/claims/new", title="新規申請")
        d.ev("browser_click", app="chrome.exe", url="https://expense.example.com/claims/new",
             el={"tag": "input", "name": "amount", "selector": "input[name=\"amount\"]"})
        d.ev("key_combo", gap=(0.5, 1.0), app="chrome.exe", combo="ctrl+v")
        d.ev("browser_input", app="chrome.exe", url="https://expense.example.com/claims/new",
             el={"tag": "input", "name": "amount"}, no_text="disabled")
        d.ev("browser_click", app="chrome.exe", url="https://expense.example.com/claims/new",
             el={"tag": "select", "name": "category"})
        d.ev("browser_click", app="chrome.exe", url="https://expense.example.com/claims/new",
             el={"tag": "button", "text": "申請する"})
        d.ev("browser_submit", app="chrome.exe", url="https://expense.example.com/claims/new")
        d.shot("chrome.exe", "Expense claim submitted")
        d.window("EXCEL.EXE", "経費一覧.xlsx - Excel")


def make_day(date, rng):
    d = Day(date, rng)
    if date.weekday() >= 5:
        return d   # 土日は記録なし
    d.at(9, 0)
    d.ev("recorder_start", version="0.1.0", pid=100)
    d.window("OUTLOOK.EXE", "受信トレイ - Outlook")
    for _ in range(rng.randint(5, 12)):
        d.ev("click", gap=(5, 40), app="OUTLOOK.EXE", element={"name": "メッセージ", "type": "ListItemControl"})
        d.ev("scroll", app="OUTLOOK.EXE")
    d.ev("key_combo", app="OUTLOOK.EXE", combo="ctrl+r")
    d.typing("OUTLOOK.EXE", "メッセージ本文", rng.randint(80, 300))
    d.ev("click", app="OUTLOOK.EXE", element={"name": "送信", "type": "ButtonControl"})
    d.ev("idle_start", gap=(30, 120))

    for hh, mm in ((10, 0), (13, 30), (16, 0)):
        d.at(hh, mm)
        _expense(d, rng.randint(3, 6))
        d.ev("idle_start", gap=(20, 60))

    d.at(11, 15)
    d.window("Teams.exe", "チャット | Microsoft Teams")
    for _ in range(rng.randint(2, 5)):
        d.typing("Teams.exe", "メッセージを入力", rng.randint(20, 80))
    d.ev("idle_start", gap=(20, 60))

    d.at(17, 30)
    d.window("WINWORD.EXE", "日報.docx - Word")
    d.typing("WINWORD.EXE", "本文", rng.randint(200, 500))
    d.ev("key_combo", app="WINWORD.EXE", combo="ctrl+s")
    d.ev("recorder_stop", gap=(60, 120))
    d.events.sort(key=lambda e: e["ts"])
    return d


def write_bundle(d, incoming):
    date = d.date.isoformat()
    name = f"{HOST}_{date}.tar.gz"
    path = Path(incoming) / name
    manifest = {"schema": SCHEMA, "host": HOST, "date": date, "events": len(d.events),
                "shots": len(d.shots), "created": dt.datetime.now().isoformat(timespec="seconds"), "sample": True}
    files = [(f"{date}/events.jsonl", "\n".join(json.dumps(e, ensure_ascii=False) for e in d.events).encode()),
             (f"{date}/manifest.json", json.dumps(manifest, ensure_ascii=False).encode())]
    files += [(f"{date}/shots/{n}", b) for n, b in d.shots.items()]
    with tarfile.open(path, "w:gz") as tf:
        for arc, payload in files:
            ti = tarfile.TarInfo(arc)
            ti.size = len(payload)
            ti.mtime = int(time.time())
            tf.addfile(ti, io.BytesIO(payload))
    sha = Path(str(path) + ".sha256")
    sha.write_text(f"{hashlib.sha256(path.read_bytes()).hexdigest()}  {name}\n")
    old = time.time() - 3600   # 取り込み側の「送信直後は待つ」に引っかからないよう古くしておく
    for p in (path, sha):
        os.utime(p, (old, old))
    return path


def generate(incoming, end_date, days=7, seed=1):
    rng = random.Random(seed)
    Path(incoming).mkdir(parents=True, exist_ok=True)
    out = []
    for i in range(days - 1, -1, -1):
        d = make_day(end_date - dt.timedelta(days=i), rng)
        if d.events:
            out.append(write_bundle(d, incoming))
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description="お試し用の合成データを incoming/ に作る")
    ap.add_argument("--config")
    ap.add_argument("--end-date", help="最終日 YYYY-MM-DD（既定: 昨日）")
    ap.add_argument("--days", type=int, default=7)
    ap.add_argument("--seed", type=int, default=1)
    a = ap.parse_args(argv)
    setup_logging()
    cfg = load_config(a.config)
    ensure_dirs(cfg)
    end = dt.date.fromisoformat(a.end_date) if a.end_date else dt.date.today() - dt.timedelta(days=1)
    paths = generate(cfg["paths"]["incoming"], end, a.days, a.seed)
    log.info("サンプルを %d 日分作りました → %s", len(paths), cfg["paths"]["incoming"])


if __name__ == "__main__":
    main()
