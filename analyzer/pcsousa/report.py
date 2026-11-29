"""report.json → 1 ファイルで完結する HTML。"""
from html import escape as h

CSS = """
:root{--bg:#fafaf8;--fg:#1d1d1b;--mut:#6b6b66;--line:#e2e1dc;--card:#fff;--acc:#2f6f5e;--bar:#9cc5b8}
@media (prefers-color-scheme:dark){:root{--bg:#161615;--fg:#ecebe6;--mut:#a3a29c;--line:#33332f;--card:#1f1f1d;--acc:#7cc2ad;--bar:#3e6b5f}}
body{background:var(--bg);color:var(--fg);font:15px/1.6 system-ui,"Noto Sans JP",sans-serif;margin:0;padding:24px 16px}
main{max-width:960px;margin:0 auto}h1{font-size:22px;margin:0 0 4px}h2{font-size:17px;margin:32px 0 8px;border-bottom:1px solid var(--line);padding-bottom:4px}
.mut{color:var(--mut);font-size:13px}.card{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:12px 14px;margin:10px 0}
.card h3{font-size:15px;margin:0 0 4px}.tag{display:inline-block;font-size:12px;border:1px solid var(--line);border-radius:4px;padding:0 6px;margin-right:4px;color:var(--mut)}
ol,ul{margin:4px 0;padding-left:22px}table{border-collapse:collapse;width:100%;font-size:13px}td,th{border-bottom:1px solid var(--line);padding:4px 6px;text-align:left;vertical-align:top}
.bar{background:var(--bar);height:10px;border-radius:2px}.err{color:#b4442c}details{margin:8px 0}code{font-size:12px}
.wrap{overflow-x:auto}
"""


def _list(items):
    return "<ol>" + "".join(f"<li>{h(str(x))}</li>" for x in items or []) + "</ol>" if items else ""


def _min(sec):
    return f"{sec / 60:.0f}分" if sec < 3600 else f"{sec / 3600:.1f}時間"


def render(r):
    p = [f"<!doctype html><html lang='ja'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'>"
         f"<title>PC操作 週次レポート {h(r['week'])}</title><style>{CSS}</style></head><body><main>"]
    p.append(f"<h1>PC操作 週次レポート {h(r['week'])}</h1>")
    p.append(f"<div class='mut'>{h(r['start'])}〜{h(r['end'])} ／ データのある日 {len(r['days_with_data'])} 日 ／ "
             f"ステップ {r['total_steps']:,} ／ 作成 {h(r['generated'])} ／ 所要 {r.get('elapsed_sec', 0) // 60} 分</div>")
    final = r.get("final") or {}
    if not r["llm"]["used"] or not final:
        p.append("<p class='err'>LLM による分析結果はありません（ルールベースの集計のみ）。</p>")
    if final.get("summary"):
        p.append(f"<h2>今週の傾向</h2><p>{h(str(final['summary']))}</p>")

    if final.get("top_tasks"):
        p.append("<h2>繰り返し作業トップ（自動化候補）</h2>")
        for t in final["top_tasks"]:
            a = t.get("automation") or {}
            p.append("<div class='card'>"
                     f"<h3>{h(str(t.get('rank', '')))}. {h(str(t.get('name', '')))}</h3>"
                     f"<div>{''.join(f'<span class=tag>{h(str(x))}</span>' for x in t.get('apps') or [])}"
                     f"<span class='mut'>{h(str(t.get('frequency', '')))} ／ 週 約{h(str(t.get('est_minutes_per_week', '?')))}分</span></div>"
                     f"<p>{h(str(t.get('description', '')))}</p>{_list(t.get('steps'))}"
                     f"<p><b>自動化</b> <span class='tag'>{h(str(a.get('method', '')))}</span>"
                     f"<span class='tag'>難易度 {h(str(a.get('difficulty', '?')))}</span> {h(str(a.get('idea', '')))}</p></div>")
    if final.get("improvements"):
        p.append("<h2>改善提案</h2>")
        for i in final["improvements"]:
            p.append(f"<div class='card'><h3>{h(str(i.get('title', '')))}</h3><p>{h(str(i.get('detail', '')))}</p>"
                     f"<div class='mut'>{h(str(i.get('expected_benefit', '')))}</div></div>")

    p.append("<h2>ルールベースで見つけた繰り返し操作列</h2><div class='wrap'><table><tr><th>回数</th><th>合計</th><th>日数</th><th>手順（初回の例）</th></tr>")
    for x in r.get("rule_repeats", []):
        steps = "<br>".join(h(f"[{s.get('app') or ''}] {s['kind']} {s.get('target') or ''}") for s in x["example"])
        p.append(f"<tr><td>{x['count']}</td><td>{_min(x['total_sec'])}</td><td>{len(x['days'])}</td><td>{steps}</td></tr>")
    p.append("</table></div>")

    usage = r.get("app_usage") or []
    if usage:
        top = max(u["sec"] for u in usage) or 1
        p.append("<h2>アプリ別の操作時間</h2><table>")
        for u in usage:
            p.append(f"<tr><td style='width:35%'>{h(u['app'])}</td><td style='width:15%'>{_min(u['sec'])}</td>"
                     f"<td><div class='bar' style='width:{100 * u['sec'] / top:.0f}%'></div></td></tr>")
        p.append("</table>")

    if r.get("vision"):
        p.append(f"<details><summary>スクリーンショットの説明（{len(r['vision'])} 枚）</summary><table>")
        for v in r["vision"]:
            p.append(f"<tr><td>{h(v['when'])}</td><td>{h(v['app'])}</td><td>{h(str(v['screen']))}<br>"
                     f"<span class='mut'>{h(str(v['task']))}</span></td></tr>")
        p.append("</table></details>")
    if r["llm"].get("errors"):
        p.append("<details><summary>エラー</summary><ul>" + "".join(f"<li><code>{h(e)}</code></li>" for e in r["llm"]["errors"][:50]) + "</ul></details>")
    p.append("</main></body></html>")
    return "".join(p)
