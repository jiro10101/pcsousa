"""raw/<日付>/events.jsonl を「操作ステップ」に圧縮して db/steps/<日付>.jsonl に書く（ルールベース）。

ステップ = {ts, end, seg, kind, app, target, value?, n, shots[]}
- 同じ相手への連続クリック・スクロール・キー操作は 1 ステップにまとめて n を数える
- スクショはその時点の直前のステップに紐づける
- 無操作（idle_start）・task_mark・segment_gap_sec 以上の空きでセグメント（作業のまとまり）を区切る
"""
import json
import re

# 記録側の管理用イベント。操作ではないので捨てる
IGNORED = {"stats", "recorder_start", "recorder_stop", "pause", "resume", "idle_end"}
# 連続していれば 1 つにまとめる種類
MERGEABLE = {"click", "scroll", "key", "keys", "copy", "drag", "bclick"}


def _norm(s, limit=60):
    s = re.sub(r"\d+", "#", str(s or "")).strip().lower()
    s = re.sub(r"\s+", " ", s)
    return s[:limit]


def _app(e):
    return str(e.get("app") or e.get("process") or "")


def _el_name(el):
    if isinstance(el, dict):
        name = el.get("name") or el.get("text") or el.get("aid") or el.get("id") or ""
        typ = el.get("type") or el.get("tag") or ""
        return f"{typ}:{name}" if typ and name else str(name or typ)
    return str(el or "")


def _url_target(url):
    """URL はスキーム・クエリを落としてホスト＋パスだけにする。"""
    m = re.match(r"^[a-z]+://([^/?#]+)([^?#]*)", str(url or ""), re.I)
    return (m.group(1) + m.group(2)) if m else str(url or "")


def _value(v, limit):
    if v is None:
        return None
    v = str(v)
    return v if len(v) <= limit else v[:limit] + "…"


def event_to_step(e, max_value_chars):
    """1 イベント → ステップ（操作でなければ None）。"""
    t = e.get("type")
    app = _app(e)
    if t == "window":
        if e.get("excluded"):
            return {"kind": "switch", "app": app, "target": "(除外アプリ)"}
        return {"kind": "switch", "app": e.get("process") or app, "target": str(e.get("title") or "")}
    if t == "click":
        el = e.get("element") or {}
        return {"kind": "click", "app": app, "target": _el_name(el)}
    if t == "text_input":
        el = e.get("element") or {}
        if isinstance(el, dict) and el.get("is_password"):
            return {"kind": "input", "app": app, "target": _el_name(el), "value": "(パスワード)"}
        return {"kind": "input", "app": app, "target": _el_name(el),
                "value": _value(e.get("value", e.get("typed")), max_value_chars)}
    if t == "key_combo":
        return {"kind": "key", "app": app, "target": str(e.get("combo") or "")}
    if t == "key_special":
        return {"kind": "keys", "app": app, "target": str(e.get("key") or "")}
    if t == "scroll":
        return {"kind": "scroll", "app": app, "target": ""}
    if t == "drag":
        return {"kind": "drag", "app": app, "target": ""}
    if t == "clipboard":
        return {"kind": "copy", "app": app, "target": f"{e.get('length', '?')}文字"}
    if t == "browser_nav":
        return {"kind": "nav", "app": app or "browser", "target": _url_target(e.get("url"))}
    if t == "browser_click":
        return {"kind": "bclick", "app": app or "browser", "target": _el_name(e.get("el")),
                "url": _url_target(e.get("url"))}
    if t == "browser_input":
        return {"kind": "binput", "app": app or "browser", "target": _el_name(e.get("el")),
                "value": _value(e.get("value"), max_value_chars), "url": _url_target(e.get("url"))}
    if t == "browser_submit":
        return {"kind": "submit", "app": app or "browser", "target": _url_target(e.get("url"))}
    if t == "task_mark":
        return {"kind": "mark", "app": "", "target": str(e.get("label") or e.get("name") or e.get("mark") or "")}
    if t in IGNORED or t in ("screenshot", "idle_start"):
        return None
    return {"kind": t or "other", "app": app, "target": ""}


def signature(step):
    """繰り返し検出用の正規化キー（数字の違いなどは無視）。"""
    target = step.get("target", "")
    if step["kind"] == "switch":
        # 「文書名 - アプリ名」のような題名は末尾（アプリ側）だけを使う
        target = target.rsplit(" - ", 1)[-1]
    return f"{step['kind']}|{_norm(step.get('app'), 40)}|{_norm(target)}"


ENTER_ECHO_SEC = 1.0


def compress(events, segment_gap_sec=300, max_value_chars=200):
    """イベント列（時刻順）→ ステップ列。"""
    out = []
    seg = 0
    pending_shots = []
    last_end = None
    last_enter = {}   # app -> (Enter の時刻, 直前の入力値)
    for e in events:
        t = e.get("type")
        try:
            ts = float(e.get("ts"))
        except (TypeError, ValueError):
            continue
        if t == "idle_start" or t == "task_mark":
            seg += 1 if out else 0
        if t == "screenshot":
            f = e.get("file")
            if f:
                (out[-1]["shots"] if out else pending_shots).append(str(f))
            continue
        st = event_to_step(e, max_value_chars)
        if st is None:
            continue
        if st["kind"] == "keys" and str(st["target"]).lower() == "enter":
            prev_in = next((x for x in reversed(out[-3:]) if x["kind"] == "input" and x["app"] == st["app"]), None)
            last_enter[st["app"]] = (ts, prev_in.get("value") if prev_in else None)
        elif st["kind"] == "input" and st["app"] in last_enter:
            et, ev_val = last_enter[st["app"]]
            # 送信(Enter)直後 1 秒以内の入力イベントは、入力欄の変化を記録しただけ（再入力ではない）
            if 0 <= ts - et <= ENTER_ECHO_SEC:
                val = st.get("value")
                if not val or val == ev_val:
                    continue
                # 前の入力を含んだまま伸びた = Enter は送信ではなく改行。1 つのメッセージとして結合する
                if (ev_val and val.startswith(ev_val) and len(out) >= 2 and out[-1]["kind"] == "keys"
                        and out[-1]["n"] == 1 and out[-2]["kind"] == "input" and out[-2]["app"] == st["app"]
                        and out[-2]["target"] == st["target"] and out[-2]["seg"] == seg):
                    out.pop()
                    out[-1]["value"] = val
                    out[-1]["end"] = ts
                    last_enter.pop(st["app"], None)
                    continue
        if last_end is not None and ts - last_end > segment_gap_sec and t != "task_mark":
            seg += 1
        last_end = ts
        prev = out[-1] if out else None
        if (prev and prev["seg"] == seg and st["kind"] in MERGEABLE and prev["kind"] == st["kind"]
                and prev["app"] == st["app"] and prev["target"] == st["target"]):
            prev["n"] += 1
            prev["end"] = ts
            continue
        if (prev and prev["seg"] == seg and st["kind"] in ("input", "binput") and prev["kind"] == st["kind"]
                and prev["app"] == st["app"] and prev["target"] == st["target"]):
            prev["value"] = st.get("value")
            prev["end"] = ts
            continue
        st.update(ts=ts, end=ts, seg=seg, n=1, shots=pending_shots)
        pending_shots = []
        out.append(st)
    return out


def read_events(path):
    events = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                events.append(json.loads(line))
            except ValueError:
                continue
    events.sort(key=lambda e: float(e.get("ts") or 0))
    return events


def build_day(cfg, date):
    """raw/<date> から db/steps/<date>.jsonl を作る。ステップ数を返す。"""
    src = cfg["paths"]["raw"] / date / "events.jsonl"
    out_dir = cfg["paths"]["db"] / "steps"
    out_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    st = compress(read_events(src), cfg["steps"]["segment_gap_sec"], cfg["steps"]["max_value_chars"])
    tmp = out_dir / f".{date}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        for s in st:
            f.write(json.dumps(s, ensure_ascii=False) + "\n")
    tmp.replace(out_dir / f"{date}.jsonl")
    return len(st)


def load_day(cfg, date):
    p = cfg["paths"]["db"] / "steps" / f"{date}.jsonl"
    if not p.exists():
        return []
    with open(p, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]
