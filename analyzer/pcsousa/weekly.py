"""週次解析: 1 週間分のステップから「繰り返し作業トップN」と「改善提案」を作り、reports/YYYY-Www/ に保存する。

流れ: ルールベース集計（繰り返し列・アプリ時間）→ ステップ文を 65536 トークン以内に分割して LLM に要約
→ 要所のスクショだけ VLM で説明（週 1,000 枚まで）→ 全部をまとめて最終結果を LLM で作る → HTML + JSON
LLM に繋がらないときはルールベースの結果だけでレポートを作る。
"""
import argparse
import datetime as dt
import json
import time

from . import patterns, report, steps
from .common import check_disk, ensure_dirs, load_config, log, notify, setup_logging
from .llm import Client, LLMError, image_content

SYSTEM = ("あなたは個人の PC 操作ログを分析し、繰り返し作業の自動化と業務改善を提案するアシスタントです。"
          "出力は必ず指示された形式の JSON だけにしてください。日本語で書いてください。")

CHUNK_PROMPT = """以下は {label} の PC 操作ステップです（1 行 1 ステップ: 時刻 [アプリ] 種類 対象 = 入力値 (×回数)）。
「--- セグメント」は作業のまとまりの区切りです。

注意（日本語入力）: Enter は送信ではなく、日本語入力（IME）の変換確定のことが多いです。
「入力 → Enter → 入力」が続き、入力の文面が前より長くなっている/少し直されているだけなら、
1 通のメッセージを打ち直しながら書いているだけです。「文字を分割して入力・送信している」とは解釈しないでください。

この中から、繰り返し行われている作業（同じ手順を何度もしている、毎日している等）と、効率の悪い操作を見つけてください。
次の JSON だけを出力してください:
{{"tasks": [{{"name": "作業名", "description": "何をしている作業か", "apps": ["アプリ"],
  "occurrences": 回数, "evidence": ["YYYY-MM-DD HH:MM", ...],
  "steps": ["手順1", "手順2", ...],
  "automation": {{"method": "script|computer_use|manual", "idea": "自動化の方法"}}}}],
 "improvements": [{{"title": "改善案", "detail": "具体的な内容", "evidence": "根拠となる操作"}}]}}

操作ステップ:
{body}"""

VISION_PROMPT = """これは PC 画面のスクリーンショットです（{when}、アプリ: {app}）。
画面に何が表示されていて、利用者がどんな作業をしていそうかを短く答えてください。
個人情報（氏名・メールアドレス・パスワード等）は書き写さないでください。
次の JSON だけを出力: {{"screen": "画面の説明（1〜2文）", "task": "推定される作業"}}"""

MERGE_PROMPT = """1 週間（{start}〜{end}）の PC 操作の分析材料です。これを統合して最終結果を作ってください。

注意（日本語入力）: Enter は送信ではなく、日本語入力（IME）の変換確定のことが多いです。
「入力 → Enter → 入力」が続き、入力の文面が前より長くなっている/少し直されているだけなら、
1 通のメッセージを打ち直しながら書いているだけです。「文字を分割して入力・送信している」とは解釈しないでください。

[1] ルールベースで検出した繰り返し操作列（count=回数, total_sec=合計所要秒）:
{repeats}

[2] アプリ別の操作時間（秒）:
{usage}

[3] 操作ログを分割して分析した結果:
{chunks}

[4] 要所のスクリーンショットの説明:
{vision}

まとめ方の注意:
- 1 つの作業の途中の手順（例:「コピー」「画面を開く」「貼り付け」）を、別の作業として数えないでください。
  同じ流れの一部なら 1 つの作業にまとめ、手順は steps に書きます。該当する作業が少なければ、{top_n} 件に満たなくてかまいません。
- 頻度と時間は、記録のある {n_days} 日（{days}）だけを根拠にしてください。記録のない日を含めて週 7 日に換算しないでください。
- スクリーンショットの説明は補足です。操作ログに裏付けのない作業を、画像の説明だけから作らないでください。
- improvements は top_tasks の言い換えにしないでください。手順の見直し、入力ミスの防止、ツールの使い方など、
  作業のやり方そのものを変える提案を 3〜5 件出してください。

自動化の効果が大きい順に、繰り返し作業トップ{top_n}（以内）と改善提案を出してください。次の JSON だけを出力:
{{"summary": "今週の作業の傾向（3〜5文）",
 "top_tasks": [{{"rank": 1, "name": "作業名", "description": "内容", "apps": ["アプリ"],
   "frequency": "頻度（例: 毎日2回）", "est_minutes_per_week": 分,
   "steps": ["手順1", ...],
   "automation": {{"method": "script|computer_use|manual", "idea": "方法", "difficulty": "低|中|高"}}}}],
 "improvements": [{{"title": "改善案", "detail": "内容", "expected_benefit": "効果"}}]}}"""


def week_range(end_date, days=7):
    """end_date を最終日とする days 日間。週ラベルは最終日の ISO 週。"""
    start = end_date - dt.timedelta(days=days - 1)
    y, w, _ = end_date.isocalendar()
    return start, end_date, f"{y}-W{w:02d}"


def step_line(s):
    t = dt.datetime.fromtimestamp(s["ts"]).strftime("%H:%M:%S")
    line = f"{t} [{s.get('app', '')}] {s['kind']} {s.get('target', '')}".rstrip()
    if s.get("url"):
        line += f" @{s['url']}"
    if s.get("value"):
        line += f" = {s['value']}"
    if s.get("n", 1) > 1:
        line += f" (×{s['n']})"
    return line


def render_chunks(days, budget_chars):
    """日・セグメント単位で区切りながら、budget_chars 以内のテキスト塊に分ける。"""
    chunks, cur, cur_len, labels = [], [], 0, set()

    def flush():
        nonlocal cur, cur_len, labels
        if cur:
            chunks.append((" / ".join(sorted(labels)), "\n".join(cur)))
        cur, cur_len, labels = [], 0, set()

    for date in sorted(days):
        seg = None
        for s in days[date]:
            if s["kind"] in ("scroll", "drag"):
                continue
            lines = []
            if s["seg"] != seg:
                seg = s["seg"]
                lines.append(f"--- セグメント {date} #{seg}")
            lines.append(step_line(s))
            add = sum(len(x) + 1 for x in lines)
            if cur_len + add > budget_chars:
                flush()
                if not lines[0].startswith("---"):
                    lines.insert(0, f"--- セグメント {date} #{seg}（続き）")
            cur += lines
            cur_len += sum(len(x) + 1 for x in lines)
            labels.add(date)
    flush()
    return chunks


def select_shots(days, repeats, limit):
    """要所のスクショを選ぶ: 繰り返し作業の出現時 → アプリ切り替え時（日ごとに均等）の順。"""
    picked, seen = [], set()

    def add(date, f):
        k = (date, f)
        if k not in seen and len(picked) < limit:
            seen.add(k)
            picked.append(k)

    for r in repeats:
        for date, f in r["shots"][:5]:
            add(date, f)
    switch = [(d, s["shots"][0]) for d in sorted(days) for s in days[d] if s["kind"] == "switch" and s.get("shots")]
    rest = max(0, limit - len(picked))
    if switch and rest:
        step = max(1, len(switch) // rest)
        for d, f in switch[::step]:
            add(d, f)
    return picked


def shot_path(cfg, date, name):
    base = name.rsplit("/", 1)[-1]
    if base.endswith(".enc"):
        base = base[:-4]
    return cfg["paths"]["raw"] / date / "shots" / base


def shot_info(days, date, name):
    for s in days.get(date, []):
        if name in s.get("shots", []):
            return dt.datetime.fromtimestamp(s["ts"]).strftime("%m-%d %H:%M"), s.get("app", "")
    return date, ""


def run(cfg, end_date, days_n=7, use_llm=True, max_images=None):
    t0 = time.time()
    start, end, label = week_range(end_date, days_n)
    dates = [(start + dt.timedelta(days=i)).isoformat() for i in range(days_n)]
    days = {d: steps.load_day(cfg, d) for d in dates}
    days = {d: s for d, s in days.items() if s}
    out_dir = cfg["paths"]["reports"] / label
    out_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    top_n = cfg["report"]["top_n"]
    result = {
        "week": label, "start": start.isoformat(), "end": end.isoformat(),
        "generated": dt.datetime.now().isoformat(timespec="seconds"),
        "days_with_data": sorted(days), "total_steps": sum(len(s) for s in days.values()),
        "llm": {"used": False, "errors": []},
    }
    repeats = patterns.find_repeats(days, top_n=top_n * 2)
    usage = patterns.app_usage(days)
    result["rule_repeats"] = repeats
    result["app_usage"] = usage
    result["typing"] = patterns.typing_stats(days)

    run_cfg = cfg.get("run", {})
    cache_dir = cfg["paths"]["db"] / "llm_cache" / label if run_cfg.get("resume", True) else None
    client = Client(cfg, cache_dir=cache_dir)
    if use_llm and days and client.available():
        result["llm"]["used"] = True
        c = cfg["llm"]
        budget = int((c["ctx_tokens"] - c["max_output_tokens"] - 3000) * c["chars_per_token"])
        budget -= len(CHUNK_PROMPT)
        chunk_results = []
        chunks = render_chunks(days, budget)
        work_deadline = t0 + (run_cfg.get("time_limit_min", 450) - run_cfg.get("merge_reserve_min", 20)) * 60
        for i, (lab, body) in enumerate(chunks, 1):
            if time.time() > work_deadline:
                log.warning("時間上限のため分割分析を %d/%d で打ち切り", i - 1, len(chunks))
                result["llm"]["errors"].append(f"時間上限のため分割 {i}〜{len(chunks)} は未分析")
                break
            log.info("LLM 分析 %d/%d（%s, %d 文字）", i, len(chunks), lab, len(body))
            try:
                chunk_results.append(client.chat_json(SYSTEM, CHUNK_PROMPT.format(label=lab, body=body)))
            except LLMError as e:
                log.warning("分割 %d の分析に失敗: %s", i, e)
                result["llm"]["errors"].append(f"chunk {i}: {e}")
        result["llm"]["chunks"] = len(chunks)

        vision = []
        vcfg = cfg["vision"]
        if vcfg["enabled"]:
            limit = vcfg["max_images_per_week"] if max_images is None else max_images
            deadline = min(time.time() + vcfg["time_budget_min"] * 60, work_deadline)
            for date, name in select_shots(days, repeats, limit):
                if time.time() > deadline:
                    log.info("画像解析の時間上限に達したので打ち切り（%d 枚）", len(vision))
                    break
                p = shot_path(cfg, date, name)
                if not p.exists():
                    continue
                when, app = shot_info(days, date, name)
                try:
                    content = [{"type": "text", "text": VISION_PROMPT.format(when=when, app=app)},
                               image_content(p, vcfg["max_side"])]
                    v = client.chat_json(SYSTEM, content, max_tokens=400)
                    vision.append({"date": date, "file": p.name, "when": when, "app": app,
                                   "screen": v.get("screen", ""), "task": v.get("task", "")})
                except (LLMError, OSError) as e:
                    result["llm"]["errors"].append(f"vision {p.name}: {e}")
        result["vision"] = vision

        def compact(obj, limit):
            s = json.dumps(obj, ensure_ascii=False)
            return s if len(s) <= limit else s[:limit] + "…(省略)"

        rep_brief = [{k: r[k] for k in ("count", "total_sec", "days", "example")} for r in repeats]
        vis_brief = [f"{v['when']} [{v['app']}] {v['screen']} / {v['task']}" for v in vision]
        share = budget // 4
        prompt = MERGE_PROMPT.format(
            start=start, end=end, top_n=top_n, n_days=len(days), days="、".join(sorted(days)),
            repeats=compact(rep_brief, share), usage=compact(usage, 2000),
            chunks=compact(chunk_results, share * 2), vision=compact(vis_brief, share))
        try:
            result["final"] = client.chat_json(SYSTEM, prompt)
        except LLMError as e:
            log.warning("最終まとめに失敗: %s", e)
            result["llm"]["errors"].append(f"merge: {e}")
            result["chunk_results"] = chunk_results
    elif use_llm:
        result["llm"]["errors"].append("LLM に接続できなかったためルールベースの結果のみ")

    if client.cache_hits:
        result["llm"]["cache_hits"] = client.cache_hits
        log.info("前回の途中結果を %d 件再利用しました", client.cache_hits)
    result["elapsed_sec"] = round(time.time() - t0)
    (out_dir / "report.json").write_text(json.dumps(result, ensure_ascii=False, indent=1))
    (out_dir / "report.html").write_text(report.render(result))
    log.info("レポート: %s", out_dir)
    return result, out_dir


def main(argv=None):
    ap = argparse.ArgumentParser(description="週次解析")
    ap.add_argument("--config")
    ap.add_argument("--end-date", help="最終日 YYYY-MM-DD（既定: 昨日）")
    ap.add_argument("--days", type=int, default=7)
    ap.add_argument("--no-llm", action="store_true", help="ルールベースだけで作る")
    ap.add_argument("--max-images", type=int, help="画像解析の枚数上限（試験用）")
    args = ap.parse_args(argv)
    setup_logging()
    cfg = load_config(args.config)
    ensure_dirs(cfg)
    end = dt.date.fromisoformat(args.end_date) if args.end_date else dt.date.today() - dt.timedelta(days=1)
    try:
        result, out_dir = run(cfg, end, args.days, not args.no_llm, args.max_images)
    except Exception as e:
        notify(cfg, f"[pcsousa] 週次解析が失敗しました: {e}")
        raise
    n_tasks = len((result.get("final") or {}).get("top_tasks", [])) or len(result["rule_repeats"])
    status = "LLM あり" if result["llm"]["used"] and "final" in result else "ルールベースのみ"
    notify(cfg, f"[pcsousa] 週次解析 {result['week']} 完了（{status}、候補 {n_tasks} 件、"
                f"{result['elapsed_sec'] // 60} 分）: {out_dir}/report.html")
    check_disk(cfg, dt.date.today().isoformat())


if __name__ == "__main__":
    main()
