"""reports/*/report.json と db/steps から見える化ページ（web/index.html, web/YYYY-Www.html）を作る。

外部ライブラリ・CDN なしの 1 ファイル HTML（グラフはインライン SVG / HTML）。
web/ は自分の PC か、信頼できるネットワーク（自宅 LAN・VPN）の中だけで見ること。
"""
import argparse
import datetime as dt
import json
import re
from html import escape as h

from . import patterns, steps
from .common import ensure_dirs, load_config, log, setup_logging

METHODS = [("script", "スクリプト化"), ("computer_use", "Computer Use"), ("manual", "手作業のまま")]
WEEKDAYS = "月火水木金土日"

CSS = """
.viz-root{color-scheme:light;--page:#f9f9f7;--surface-1:#fcfcfb;--text-primary:#0b0b0b;--text-secondary:#52514e;
--muted:#898781;--grid:#e1e0d9;--axis:#c3c2b7;--border:rgba(11,11,11,.10);
--series-1:#2a78d6;--series-2:#eb6834;--series-3:#1baf7a;
--seq-0:#f0efec;--seq-1:#cde2fb;--seq-2:#9ec5f4;--seq-3:#6da7ec;--seq-4:#3987e5;--seq-5:#256abf;--seq-6:#184f95;--seq-7:#0d366b}
@media (prefers-color-scheme:dark){:root:where(:not([data-theme="light"])) .viz-root{color-scheme:dark;--page:#0d0d0d;--surface-1:#1a1a19;
--text-primary:#f0efec;--text-secondary:#c3c2b7;--grid:#2c2c2a;--axis:#383835;--border:rgba(255,255,255,.10);
--series-1:#3987e5;--series-2:#d95926;--series-3:#199e70;
--seq-0:#262624;--seq-1:#104281;--seq-2:#184f95;--seq-3:#1c5cab;--seq-4:#256abf;--seq-5:#3987e5;--seq-6:#6da7ec;--seq-7:#b7d3f6}}
:root[data-theme="dark"] .viz-root{color-scheme:dark;--page:#0d0d0d;--surface-1:#1a1a19;
--text-primary:#f0efec;--text-secondary:#c3c2b7;--grid:#2c2c2a;--axis:#383835;--border:rgba(255,255,255,.10);
--series-1:#3987e5;--series-2:#d95926;--series-3:#199e70;
--seq-0:#262624;--seq-1:#104281;--seq-2:#184f95;--seq-3:#1c5cab;--seq-4:#256abf;--seq-5:#3987e5;--seq-6:#6da7ec;--seq-7:#b7d3f6}
*{box-sizing:border-box}
html,body{margin:0}
body.viz-root{background:var(--page);color:var(--text-primary);font:15px/1.6 system-ui,-apple-system,"Segoe UI","Noto Sans JP",sans-serif}
main{max-width:1040px;margin:0 auto;padding:20px 16px 48px}
header{display:flex;flex-wrap:wrap;gap:8px 16px;align-items:baseline;justify-content:space-between}
h1{font-size:20px;margin:0}
h2{font-size:16px;margin:0 0 4px}
.sub{color:var(--text-secondary);font-size:13px}
select{font:inherit;padding:4px 8px;border-radius:6px;border:1px solid var(--border);background:var(--surface-1);color:var(--text-primary)}
.panel{background:var(--surface-1);border:1px solid var(--border);border-radius:10px;padding:16px;margin-top:16px}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:12px;margin-top:16px}
.tile{background:var(--surface-1);border:1px solid var(--border);border-radius:10px;padding:12px 14px}
.tile .label{color:var(--text-secondary);font-size:13px}
.tile .value{font-size:26px;font-weight:600}
.tile.hero{grid-column:span 2}.tile.hero .value{font-size:48px;line-height:1.1}
@media (max-width:520px){.tile.hero{grid-column:1/-1}}
.legend{display:flex;flex-wrap:wrap;gap:4px 16px;font-size:13px;color:var(--text-secondary);margin:6px 0 10px}
.sw{display:inline-block;width:10px;height:10px;border-radius:2px;margin-right:6px;vertical-align:middle}
.hbar{display:grid;grid-template-columns:minmax(120px,32%) 1fr;gap:6px 12px;align-items:center}
.hbar .name{font-size:13px;color:var(--text-primary);overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.hbar .track{position:relative;height:20px;display:flex;align-items:center;gap:8px}
.hbar .bar{height:16px;border-radius:0 4px 4px 0;min-width:2px}
.hbar .val{font-size:12px;color:var(--text-secondary);white-space:nowrap;font-variant-numeric:tabular-nums}
.hit{cursor:default}
.heat{display:grid;grid-template-columns:72px repeat(24,minmax(0,1fr));gap:2px;font-size:11px;color:var(--muted)}
.heat .c{aspect-ratio:1/1;border-radius:3px;min-height:10px}
.heat .rl{font-size:12px;color:var(--text-secondary);align-self:center;white-space:nowrap}
.heat .hl{text-align:center}
.scale{display:flex;align-items:center;gap:6px;font-size:12px;color:var(--muted);margin-top:8px}
.scale span.c{width:14px;height:14px;border-radius:3px;display:inline-block}
.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(280px,1fr));gap:12px;margin-top:8px}
.card{border:1px solid var(--border);border-radius:8px;padding:12px}
.card h3{font-size:15px;margin:0 0 4px}
.card p{margin:4px 0;font-size:14px}
.card ol{margin:4px 0;padding-left:20px;font-size:13px;color:var(--text-secondary)}
.tag{display:inline-block;font-size:12px;color:var(--text-secondary);border:1px solid var(--border);border-radius:4px;padding:0 6px;margin:0 4px 2px 0}
details{margin-top:10px}summary{cursor:pointer;color:var(--text-secondary);font-size:13px}
.wrap{overflow-x:auto}
table{border-collapse:collapse;width:100%;font-size:13px}
th,td{text-align:left;padding:4px 8px;border-bottom:1px solid var(--grid);vertical-align:top}
td.n{text-align:right;font-variant-numeric:tabular-nums}
.note{font-size:13px;color:var(--text-secondary)}
#tip{position:fixed;pointer-events:none;background:var(--surface-1);color:var(--text-primary);border:1px solid var(--border);
border-radius:6px;padding:6px 8px;font-size:12px;box-shadow:0 2px 8px rgba(0,0,0,.15);display:none;max-width:280px;z-index:10}
"""

JS = """
const tip=document.getElementById('tip');
function show(e,t){tip.textContent=t;tip.style.display='block';
 const x=Math.min(e.clientX+12,innerWidth-tip.offsetWidth-8),y=Math.min(e.clientY+12,innerHeight-tip.offsetHeight-8);
 tip.style.left=x+'px';tip.style.top=y+'px'}
document.querySelectorAll('[data-tip]').forEach(el=>{
 el.addEventListener('mousemove',e=>show(e,el.dataset.tip));
 el.addEventListener('mouseleave',()=>tip.style.display='none');
 el.addEventListener('focus',()=>{const r=el.getBoundingClientRect();show({clientX:r.right,clientY:r.top},el.dataset.tip)});
 el.addEventListener('blur',()=>tip.style.display='none');});
const sel=document.getElementById('week');if(sel)sel.addEventListener('change',()=>location.href=sel.value);
"""


def _num(v):
    try:
        return float(re.sub(r"[^\d.]", "", str(v)) or 0)
    except ValueError:
        return 0.0


def _method(m):
    m = str(m or "").lower()
    if "computer" in m:
        return "computer_use"
    if "script" in m or "playwright" in m or "スクリプト" in m:
        return "script"
    return "manual"


def _dur(sec):
    sec = float(sec)
    return f"{sec / 60:.0f}分" if sec < 3600 else f"{sec / 3600:.1f}時間"


def _compact(n):
    return f"{n / 1000:.1f}K" if n >= 10000 else f"{n:,.0f}"


def heat_matrix(cfg, start, end):
    """[(date, [24 個の操作ステップ数])]"""
    rows = []
    d = start
    while d <= end:
        counts = [0] * 24
        for s in steps.load_day(cfg, d.isoformat()):
            counts[dt.datetime.fromtimestamp(s["ts"]).hour] += s.get("n", 1)
        rows.append((d, counts))
        d += dt.timedelta(days=1)
    return rows


def coverage_matrix(cfg):
    """raw/*/events.jsonl の時刻だけから、日×時間の「記録のあった分数」を数える（内容は読まない）。
    1 分に 1 件でもイベントがあれば、その分は「取れている」。"""
    raw = cfg["paths"]["raw"]
    days = {}
    for dd in sorted(raw.glob("20??-??-??")):
        minutes = set()
        try:
            with open(dd / "events.jsonl", encoding="utf-8") as f:
                for line in f:
                    try:
                        minutes.add(int(json.loads(line)["ts"] // 60))
                    except (ValueError, KeyError, TypeError):
                        continue
        except OSError:
            pass
        counts = [0] * 24
        for m in minutes:
            t = dt.datetime.fromtimestamp(m * 60)
            if t.date().isoformat() == dd.name:
                counts[t.hour] += 1
        days[dd.name] = counts
    if not days:
        return []
    d, last = dt.date.fromisoformat(min(days)), max(dt.date.fromisoformat(max(days)), dt.date.today())
    rows = []
    while d <= last:
        rows.append((d, days.get(d.isoformat())))
        d += dt.timedelta(days=1)
    return rows


def render_coverage(rows, weeks):
    have = [(d, c) for d, c in rows if c is not None]
    total_min = sum(sum(c) for _, c in have)
    active_h = sum(1 for _, c in have for v in c if v)
    gaps = [d for d, c in rows if c is None or not any(c)]
    p = ["<!doctype html><html lang='ja'><head><meta charset='utf-8'>"
         "<meta name='viewport' content='width=device-width,initial-scale=1'>"
         f"<title>記録カバレッジ</title><style>{CSS}</style></head><body class='viz-root'><main>"
         f"<header><div><h1>記録カバレッジ</h1><div class='sub'>どの日のどの時間に記録が取れているか"
         f"（{rows[0][0]}〜{rows[-1][0]}）</div></div><a class='sub' href='index.html'>← ダッシュボード</a></header>"]
    p.append("<div class='tiles'>"
             f"<div class='tile hero'><div class='label'>記録できた時間（操作のあった分の合計）</div>"
             f"<div class='value'>{total_min // 60}時間{total_min % 60}分</div></div>"
             f"<div class='tile'><div class='label'>記録のある日</div><div class='value'>{len(have)}日</div></div>"
             f"<div class='tile'><div class='label'>記録のない日</div><div class='value'>{len(gaps)}日</div></div>"
             f"<div class='tile'><div class='label'>記録のあった時間帯</div><div class='value'>{active_h}</div></div>"
             "</div>")
    p.append("<section class='panel'><h2>日 × 時間の記録状況</h2>"
             "<div class='sub'>1 マス = 1 時間。色 = その時間のうち操作が記録された分数（最大 60 分）。灰色の行 = 記録なしの日</div>"
             "<div class='wrap'><div class='heat' style='min-width:520px;margin-top:10px'>")
    p.append("<div></div>" + "".join(f"<div class='hl'>{x if x % 3 == 0 else ''}</div>" for x in range(24)))
    for d, c in reversed(rows):
        p.append(f"<div class='rl'>{d.month}/{d.day}（{WEEKDAYS[d.weekday()]}）</div>")
        for hr in range(24):
            v = (c or [0] * 24)[hr]
            lv = 0 if v <= 0 else min(7, 1 + int(7 * v / 61))
            tip = f"{d.month}/{d.day} {hr}時台: {v}分" if c is not None else f"{d.month}/{d.day}: 記録なし"
            p.append(f"<div class='c hit' tabindex='-1' data-tip='{tip}' style='background:var(--seq-{lv})'></div>")
    p.append("</div></div><div class='scale'>0分<span class='c' style='background:var(--seq-0)'></span>"
             + "".join(f"<span class='c' style='background:var(--seq-{i})'></span>" for i in range(1, 8)) + "60分</div>")
    if gaps:
        p.append("<p class='sub'>記録のない日: " + "、".join(f"{d.month}/{d.day}" for d in gaps) + "</p>")
    p.append("<details><summary>表で見る（記録分数）</summary><div class='wrap'><table><tr><th>日付</th>"
             + "".join(f"<th>{x}</th>" for x in range(24)) + "<th>計</th></tr>"
             + "".join(f"<tr><td>{d.isoformat()}</td>" + "".join(f"<td class='n'>{v or ''}</td>" for v in (c or [0] * 24))
                       + f"<td class='n'>{sum(c or [])}</td></tr>" for d, c in reversed(rows))
             + "</table></div></details></section>")
    p.append(f"</main><div id='tip' role='tooltip'></div><script>{JS}</script></body></html>")
    return "".join(p)


def _seq_level(v, vmax):
    if v <= 0:
        return 0
    return min(7, 1 + int(6 * v / vmax)) if vmax else 1


def render(r, heat, weeks, current):
    final = r.get("final") or {}
    tasks = final.get("top_tasks") or []
    saved = sum(_num(t.get("est_minutes_per_week")) for t in tasks)
    p = ["<!doctype html><html lang='ja'><head><meta charset='utf-8'>"
         "<meta name='viewport' content='width=device-width,initial-scale=1'>"
         f"<title>PC操作ダッシュボード</title><style>{CSS}</style></head><body class='viz-root'><main>"]
    opts = "".join(f"<option value='{h(w)}.html'{' selected' if w == current else ''}>{h(w)}</option>"
                   for w in sorted(weeks, reverse=True))
    p.append(f"<header><div><h1>PC操作ダッシュボード</h1><div class='sub'>{h(r['start'])}〜{h(r['end'])} ／ "
             f"作成 {h(r['generated'][:16].replace('T', ' '))}</div></div>"
             f"<a class='sub' href='coverage.html'>記録カバレッジ →</a><label class='sub'>週 <select id='week'>{opts}</select></label></header>")
    if not final:
        p.append("<p class='note'>この週は LLM の分析結果がありません（ルールベースの集計のみ）。</p>")

    p.append("<div class='tiles'>"
             f"<div class='tile hero'><div class='label'>自動化で浮きそうな時間（週あたり・LLM 推定）</div>"
             f"<div class='value'>{_dur(saved * 60) if saved else '—'}</div></div>"
             f"<div class='tile'><div class='label'>自動化候補</div><div class='value'>{len(tasks)}件</div></div>"
             f"<div class='tile'><div class='label'>操作ステップ</div><div class='value'>{_compact(r['total_steps'])}</div></div>"
             f"<div class='tile'><div class='label'>記録のある日</div><div class='value'>{len(r['days_with_data'])}日</div></div>"
             f"<div class='tile'><div class='label'>画像解析</div><div class='value'>{len(r.get('vision') or [])}枚</div></div>"
             "</div>")
    ty = r.get("typing")
    if ty and ty.get("messages"):
        m = ty["messages"]
        p.append("<section class='panel'><h2>文章入力のようす</h2>"
                 "<div class='sub'>入力欄ごとに、30 秒以内に続く入力と Enter を 1 通として数えています（文面は見ていません）。"
                 "打ち直し = 前の内容の続きではなく書き直した回数。</div><div class='tiles'>"
                 f"<div class='tile'><div class='label'>入力した通数</div><div class='value'>{m:,}</div></div>"
                 f"<div class='tile'><div class='label'>打ち直し</div><div class='value'>{ty['rewrites']:,}回</div></div>"
                 f"<div class='tile'><div class='label'>1 通あたりの入力時間</div><div class='value'>{_dur(ty['sec'] / m)}</div></div>"
                 f"<div class='tile'><div class='label'>1 通あたりの文字数</div><div class='value'>{ty['chars'] // m}字</div></div>"
                 "</div></section>")
    if final.get("summary"):
        p.append(f"<section class='panel'><h2>今週の傾向</h2><p>{h(str(final['summary']))}</p></section>")

    if tasks:
        vmax = max(_num(t.get("est_minutes_per_week")) for t in tasks) or 1
        used = {_method((t.get("automation") or {}).get("method")) for t in tasks}
        legend = "".join(f"<span><i class='sw' style='background:var(--series-{i + 1})'></i>{lab}</span>"
                         for i, (k, lab) in enumerate(METHODS) if k in used)
        p.append("<section class='panel'><h2>繰り返し作業トップ（自動化候補）</h2>"
                 "<div class='sub'>バーの長さ = 週あたりの推定所要時間。色 = 自動化の方法</div>"
                 f"<div class='legend'>{legend}</div><div class='hbar'>")
        for t in tasks:
            a = t.get("automation") or {}
            m = _method(a.get("method"))
            slot = [k for k, _ in METHODS].index(m) + 1
            mins = _num(t.get("est_minutes_per_week"))
            name = f"{t.get('rank', '')}. {t.get('name', '')}"
            tipt = f"{name}\n週 約{mins:.0f}分 ／ {t.get('frequency', '')}\n{dict(METHODS)[m]}: {a.get('idea', '')}"
            p.append(f"<div class='name' title='{h(name)}'>{h(name)}</div>"
                     f"<div class='track hit' tabindex='0' data-tip='{h(tipt)}'>"
                     f"<div class='bar' style='width:{max(1, 85 * mins / vmax):.1f}%;background:var(--series-{slot})'></div>"
                     f"<span class='val'>{mins:.0f}分</span></div>")
        p.append("</div><div class='cards'>")
        for t in tasks:
            a = t.get("automation") or {}
            steps_html = "".join(f"<li>{h(str(x))}</li>" for x in (t.get("steps") or [])[:8])
            p.append(f"<div class='card'><h3>{h(str(t.get('rank', '')))}. {h(str(t.get('name', '')))}</h3>"
                     f"<div>{''.join(f'<span class=tag>{h(str(x))}</span>' for x in (t.get('apps') or [])[:4])}"
                     f"<span class='tag'>{h(dict(METHODS)[_method(a.get('method'))])}</span>"
                     f"<span class='tag'>難易度 {h(str(a.get('difficulty', '?')))}</span></div>"
                     f"<p>{h(str(t.get('description', '')))}</p>"
                     f"<p class='note'>{h(str(t.get('frequency', '')))}</p>"
                     f"{'<ol>' + steps_html + '</ol>' if steps_html else ''}"
                     f"<p><b>自動化案</b> {h(str(a.get('idea', '')))}</p></div>")
        p.append("</div></section>")

    if heat:
        vmax = max((max(c) for _, c in heat), default=0)
        p.append("<section class='panel'><h2>いつ操作しているか</h2>"
                 "<div class='sub'>1 マス = 1 時間の操作ステップ数（濃いほど多い）</div><div class='wrap'><div class='heat' style='min-width:520px;margin-top:10px'>")
        p.append("<div></div>" + "".join(f"<div class='hl'>{x if x % 3 == 0 else ''}</div>" for x in range(24)))
        for d, counts in heat:
            p.append(f"<div class='rl'>{d.month}/{d.day}（{WEEKDAYS[d.weekday()]}）</div>")
            for hr, v in enumerate(counts):
                p.append(f"<div class='c hit' tabindex='-1' data-tip='{d.month}/{d.day} {hr}時台: {v}' "
                         f"style='background:var(--seq-{_seq_level(v, vmax)})'></div>")
        p.append("</div></div><div class='scale'>少<span class='c' style='background:var(--seq-0)'></span>"
                 + "".join(f"<span class='c' style='background:var(--seq-{i})'></span>" for i in range(1, 8))
                 + f"多（最大 {vmax}）</div>")
        p.append("<details><summary>表で見る</summary><div class='wrap'><table><tr><th>日付</th>"
                 + "".join(f"<th>{x}</th>" for x in range(24)) + "</tr>"
                 + "".join(f"<tr><td>{d.isoformat()}</td>" + "".join(f"<td class='n'>{v or ''}</td>" for v in c) + "</tr>"
                           for d, c in heat)
                 + "</table></div></details></section>")

    usage = (r.get("app_usage") or [])[:10]
    if usage:
        vmax = max(u["sec"] for u in usage) or 1
        p.append("<section class='panel'><h2>アプリ別の操作時間</h2>"
                 "<div class='sub'>操作の合間（5 分まで）を合計した目安</div><div class='hbar' style='margin-top:10px'>")
        for u in usage:
            p.append(f"<div class='name' title='{h(u['app'])}'>{h(u['app'])}</div>"
                     f"<div class='track hit' tabindex='0' data-tip='{h(u['app'])}: {_dur(u['sec'])}'>"
                     f"<div class='bar' style='width:{max(0.5, 85 * u['sec'] / vmax):.1f}%;background:var(--series-1)'></div>"
                     f"<span class='val'>{_dur(u['sec'])}</span></div>")
        p.append("</div></section>")

    if final.get("improvements"):
        p.append("<section class='panel'><h2>改善提案</h2><div class='cards'>")
        for i in final["improvements"]:
            p.append(f"<div class='card'><h3>{h(str(i.get('title', '')))}</h3><p>{h(str(i.get('detail', '')))}</p>"
                     f"<p class='note'>{h(str(i.get('expected_benefit', '')))}</p></div>")
        p.append("</div></section>")

    reps = r.get("rule_repeats") or []
    if reps:
        p.append("<section class='panel'><h2>ルールで見つけた繰り返し操作列</h2>"
                 "<div class='sub'>同じ手順が何度も出てきたもの（LLM の判断材料）</div>"
                 "<details><summary>一覧を開く</summary><div class='wrap'><table><tr><th>回数</th><th>合計</th><th>日数</th><th>手順（例）</th></tr>")
        for x in reps:
            st = "<br>".join(h(f"[{s.get('app') or ''}] {s['kind']} {s.get('target') or ''}") for s in x["example"])
            p.append(f"<tr><td class='n'>{x['count']}</td><td class='n'>{_dur(x['total_sec'])}</td>"
                     f"<td class='n'>{len(x['days'])}</td><td>{st}</td></tr>")
        p.append("</table></div></details></section>")
    if r["llm"].get("errors"):
        p.append(f"<p class='note'>解析中のエラー {len(r['llm']['errors'])} 件（詳細は report.json）</p>")
    p.append(f"</main><div id='tip' role='tooltip'></div><script>{JS}</script></body></html>")
    return "".join(p)


def build(cfg):
    web = cfg["paths"]["root"] / "web"
    web.mkdir(mode=0o700, exist_ok=True)
    reports = {}
    for p in sorted(cfg["paths"]["reports"].glob("*/report.json")):
        try:
            reports[p.parent.name] = json.loads(p.read_text())
        except ValueError:
            log.warning("読めないレポート: %s", p)
    if not reports:
        (web / "index.html").write_text("<!doctype html><meta charset='utf-8'><p>まだレポートがありません。</p>")
        return web
    for week, r in reports.items():
        start, end = dt.date.fromisoformat(r["start"]), dt.date.fromisoformat(r["end"])
        if "typing" not in r:
            days = {}
            d = start
            while d <= end:
                st = steps.load_day(cfg, d.isoformat())
                if st:
                    days[d.isoformat()] = st
                d += dt.timedelta(days=1)
            r["typing"] = patterns.typing_stats(days)
        html = render(r, heat_matrix(cfg, start, end), list(reports), week)
        (web / f"{week}.html").write_text(html)
    cov = coverage_matrix(cfg)
    if cov:
        (web / "coverage.html").write_text(render_coverage(cov, list(reports)))
    latest = max(reports)
    (web / "index.html").write_text((web / f"{latest}.html").read_text())
    log.info("ダッシュボード: %s（%d 週分）", web, len(reports))
    return web


def main(argv=None):
    ap = argparse.ArgumentParser(description="見える化ページを作る")
    ap.add_argument("--config")
    args = ap.parse_args(argv)
    setup_logging()
    cfg = load_config(args.config)
    ensure_dirs(cfg)
    build(cfg)


if __name__ == "__main__":
    main()
