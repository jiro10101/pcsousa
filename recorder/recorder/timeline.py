"""タイムライン表示（Phase 1 の完了条件「保存・タイムライン表示まで」、F-UI-01 の簡易版）。

  python -m recorder.timeline              今日
  python -m recorder.timeline 2026-10-15   指定日
  python -m recorder.timeline --show-text  入力文字・クリップボード内容も表示

出力したHTMLは平文なので、既定では入力文字を載せない。
"""
from __future__ import annotations

import argparse
import datetime as dt
import html
import os
import sys
import webbrowser
from collections import Counter, defaultdict
from pathlib import Path

from .config import load_config
from .crypto import Cipher, load_or_create_key
from .storage import iter_events

GAP_CAP_SEC = 300  # 次のイベントまでの間隔がこれ以上なら作業時間に数えない


def app_durations(events: list[dict]) -> dict[str, float]:
    """window/idle/pause イベントからアプリごとの使用時間（秒）を出す（UC-4 の簡易版）。"""
    dur: dict[str, float] = defaultdict(float)
    cur_app, since = None, None
    for ev in events:
        t, typ = ev["ts"], ev["type"]
        if typ in ("window", "idle_start", "pause", "recorder_stop", "recorder_start", "idle_end", "resume"):
            if cur_app and since is not None:
                dur[cur_app] += max(0.0, t - since)
            if typ == "window":
                cur_app, since = ev.get("process") or "(なし)", t
            elif typ in ("idle_end", "resume"):
                since = t if cur_app else None
            else:
                since = None
                if typ in ("recorder_start", "recorder_stop"):
                    cur_app = None
    return dict(sorted(dur.items(), key=lambda kv: -kv[1]))


def _detail(ev: dict, show_text: bool) -> str:
    typ = ev["type"]
    e = ev.get("element") or {}
    if typ == "window":
        if ev.get("excluded"):
            return f"{ev.get('process')}（除外アプリ）"
        return f"{ev.get('title', '')}"
    if typ == "click":
        label = " / ".join(x for x in (e.get("type"), e.get("name")) if x)
        return f"{ev.get('button')} ({ev.get('x')},{ev.get('y')}) {label}"
    if typ == "text_input":
        head = f"{e.get('type', '')} {e.get('name', '')}".strip()
        if ev.get("no_text"):
            body = f"[文字は記録していません: {ev['no_text']}]"
        elif show_text:
            body = repr(ev.get("value") if ev.get("value") is not None else ev.get("typed", ""))
        else:
            n = len(ev.get("value") or ev.get("typed") or "")
            body = f"{n}文字"
        return f"{head} {body}（{ev.get('keys')}打鍵）"
    if typ in ("key_combo",):
        return ev.get("combo", "")
    if typ == "key_special":
        return ev.get("key", "")
    if typ == "clipboard":
        if ev.get("excluded"):
            return "（記録対象外の内容）"
        s = ",".join(ev.get("formats", [])[:4])
        if show_text and ev.get("text"):
            s += " " + repr(ev["text"][:120])
        return s
    if typ.startswith("browser_"):
        el = ev.get("el") or {}
        s = ev.get("url", "") if typ in ("browser_nav", "browser_tab_activated") else \
            f"{el.get('tag', '')} {el.get('text') or el.get('ariaLabel') or el.get('selector', '')}"
        if typ == "browser_input":
            s += " [伏字]" if ev.get("redacted") else (f" = {ev.get('value')!r}" if show_text else "")
        return s
    if typ == "screenshot":
        return f"{ev.get('trigger')} {ev.get('w')}x{ev.get('h')} {ev.get('bytes', 0) // 1024}KB 差分{ev.get('diff')}"
    if typ == "task_mark":
        return f"{ev.get('action')}: {ev.get('name')}"
    if typ == "stats":
        return f"CPU {ev.get('cpu_pct')}% / メモリ {ev.get('rss_mb')}MB / 保存 {ev.get('bytes', 0) // 2**20}MB"
    if typ == "scroll":
        return f"dy={ev.get('dy')} ×{ev.get('n')}"
    if typ == "drag":
        return f"({ev.get('x0')},{ev.get('y0')})→({ev.get('x')},{ev.get('y')})"
    return ""


def render(date: str, events: list[dict], show_text: bool) -> str:
    counts = Counter(e["type"] for e in events)
    durs = app_durations(events)
    total = sum(durs.values()) or 1
    stats = [e for e in events if e["type"] == "stats"]
    cpu = [e.get("cpu_pct", 0) for e in stats]
    rows = []
    for ev in events:
        typ = ev["type"]
        cls = "task" if typ == "task_mark" else ("sys" if typ in ("stats", "recorder_start", "recorder_stop", "purge") else "")
        if typ == "stats":
            continue
        rows.append(
            f"<tr class='{cls} t-{html.escape(typ)}'><td>{ev['t'][11:23]}</td><td>{html.escape(typ)}</td>"
            f"<td>{html.escape(str(ev.get('app') or ev.get('process') or ''))}</td>"
            f"<td>{html.escape(_detail(ev, show_text))}</td><td>{html.escape(ev.get('task', ''))}</td></tr>")
    bars = "".join(
        f"<div class='bar'><span>{html.escape(a)}</span><i style='width:{v / total * 100:.1f}%'></i>"
        f"<b>{int(v // 3600)}:{int(v % 3600 // 60):02d}</b></div>" for a, v in list(durs.items())[:15])
    summary = " ・ ".join(f"{k} {v}" for k, v in counts.most_common())
    cpu_s = f"平均 {sum(cpu) / len(cpu):.2f}% / 最大 {max(cpu):.2f}%" if cpu else "—"
    last_stats = stats[-1] if stats else {}
    return f"""<!doctype html><html lang="ja"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>操作タイムライン {date}</title>
<style>
:root{{--bg:#fafaf8;--fg:#1d1d1b;--mut:#6b6b66;--line:#e4e3de;--acc:#c0392b;--task:#fff3e0}}
@media (prefers-color-scheme:dark){{:root{{--bg:#1b1b1a;--fg:#ecebe6;--mut:#9a9993;--line:#33332f;--task:#3a2d16}}}}
body{{background:var(--bg);color:var(--fg);font:14px/1.5 "Yu Gothic UI","Meiryo",sans-serif;margin:0;padding:16px}}
h1{{font-size:20px;margin:0 0 4px}} .mut{{color:var(--mut)}}
.bar{{display:grid;grid-template-columns:160px 1fr 60px;gap:8px;align-items:center;margin:2px 0}}
.bar span{{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}} .bar i{{display:block;height:10px;background:var(--acc);border-radius:2px}}
.bar b{{font-weight:500;text-align:right;font-variant-numeric:tabular-nums}}
table{{border-collapse:collapse;width:100%;margin-top:12px}} td{{border-bottom:1px solid var(--line);padding:3px 6px;vertical-align:top}}
td:first-child{{font-variant-numeric:tabular-nums;white-space:nowrap;color:var(--mut)}} td:nth-child(4){{word-break:break-all}}
tr.task{{background:var(--task);font-weight:600}} tr.sys{{color:var(--mut)}}
input{{padding:4px 8px;width:260px;margin-top:12px}}
</style></head><body>
<h1>操作タイムライン {date}</h1>
<div class="mut">{len(events)} イベント ／ 記録の負荷 CPU {cpu_s} ／ 保存量 {last_stats.get('bytes', 0) / 2**20:.1f}MB（その日の起動以降）</div>
<h2 style="font-size:16px">アプリ別の使用時間</h2>{bars or '<div class=mut>データなし</div>'}
<div class="mut" style="margin-top:8px">{html.escape(summary)}</div>
<input id="q" placeholder="絞り込み（例: click, note, chrome）" oninput="f()">
<table><tbody id="tb">{''.join(rows)}</tbody></table>
<script>function f(){{const q=document.getElementById('q').value.toLowerCase();
for(const r of document.getElementById('tb').rows)r.style.display=r.textContent.toLowerCase().includes(q)?'':'none'}}</script>
</body></html>"""


def build(date: str | None = None, show_text: bool = False, config: str | None = None) -> Path:
    cfg = load_config(config)
    date = date or dt.date.today().isoformat()
    cipher = Cipher(load_or_create_key(cfg.data_dir))
    events = list(iter_events(cfg.data_dir, cipher, date))
    out = Path(cfg.data_dir) / "reports" / f"timeline-{date}.html"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(render(date, events, show_text), encoding="utf-8")
    return out


def open_today(config: str | None = None) -> None:
    path = build(config=config)
    if sys.platform == "win32":
        os.startfile(path)
    else:
        webbrowser.open(path.as_uri())


def main(argv=None):
    ap = argparse.ArgumentParser(description="記録のタイムラインをHTMLで出力")
    ap.add_argument("date", nargs="?", help="YYYY-MM-DD（省略時は今日）")
    ap.add_argument("--show-text", action="store_true", help="入力文字・クリップボード内容も載せる（平文で保存されます）")
    ap.add_argument("--config")
    ap.add_argument("--no-open", action="store_true")
    a = ap.parse_args(argv)
    path = build(a.date, a.show_text, a.config)
    print(path)
    if not a.no_open:
        webbrowser.open(path.as_uri())


if __name__ == "__main__":
    main()
