"""ルールベースの集計: 繰り返し操作列の検出とアプリ別の使用時間。"""
import collections
import datetime as dt

from .steps import signature

# 繰り返し検出では順序のノイズになるので使わない
NOISE_KINDS = {"scroll", "drag", "mark"}
TYPING_KINDS = {"input", "keys"}


def _segments(days):
    """{date: [step]} → [(date, seg, [step])]"""
    out = []
    for date in sorted(days):
        by_seg = collections.OrderedDict()
        for s in days[date]:
            if s["kind"] in NOISE_KINDS:
                continue
            by_seg.setdefault(s["seg"], []).append(s)
        out += [(date, seg, st) for seg, st in by_seg.items()]
    return out


def find_repeats(days, min_n=3, max_n=8, min_count=3, top_n=10):
    """同じ操作列（正規化済み）が何度も現れるものを、節約できそうなステップ数の多い順に返す。"""
    occ = collections.defaultdict(list)  # sig tuple -> [(date, seg, i)]
    segs = _segments(days)
    for date, seg, st in segs:
        sigs = [signature(s) for s in st]
        for n in range(min_n, max_n + 1):
            last_start = {}
            for i in range(len(sigs) - n + 1):
                key = tuple(sigs[i:i + n])
                if len(set(key)) < 2:
                    continue
                # 入力と Enter だけの列は、日本語入力の確定（IME）や打ち直しを含む 1 通の入力で、繰り返し作業ではない
                if all(k.split("|", 1)[0] in TYPING_KINDS for k in key):
                    continue
                # 同じセグメント内で重なっている出現は数えない
                if key in last_start and i < last_start[key] + n:
                    continue
                last_start[key] = i
                occ[key].append((date, seg, i))
    seg_steps = {(d, g): st for d, g, st in segs}
    cands = []
    for key, where in occ.items():
        if len(where) < min_count or len({(d, g) for d, g, _ in where}) < 2:
            continue
        cands.append((len(where) * len(key), key, where))
    cands.sort(key=lambda c: (-c[0], -len(c[1])))
    chosen = []
    for score, key, where in cands:
        # 選んだものと包含関係にある（部分列 / 上位列）候補は重複なので捨てる
        ks = "\x00" + "\x00".join(key) + "\x00"
        if any(ks in c["_ks"] or c["_ks"] in ks for c in chosen):
            continue
        d0, g0, i0 = where[0]
        example = seg_steps[(d0, g0)][i0:i0 + len(key)]
        durations, shots, samples = [], [], []
        for d, g, i in where:
            st = seg_steps[(d, g)][i:i + len(key)]
            durations.append(max(0.0, st[-1]["end"] - st[0]["ts"]))
            samples.append(f"{d} {dt.datetime.fromtimestamp(st[0]['ts']).strftime('%H:%M')}")
            for s in st:
                shots += [(d, f) for f in s.get("shots", [])][:1]
        chosen.append({
            "_ks": ks,
            "key": list(key),
            "length": len(key),
            "count": len(where),
            "days": sorted({d for d, _, _ in where}),
            "score": score,
            "total_sec": round(sum(durations)),
            "samples": samples[:20],
            "example": [{k: s.get(k) for k in ("kind", "app", "target", "value", "n")} for s in example],
            "shots": shots,
        })
        if len(chosen) >= top_n:
            break
    for c in chosen:
        del c["_ks"]
    return chosen


def app_usage(days, cap_sec=300):
    """アプリ別の操作時間（次のステップまでの間隔を cap_sec で頭打ちにして合計）。"""
    total = collections.Counter()
    for date in days:
        st = days[date]
        for a, b in zip(st, st[1:]):
            if a["seg"] != b["seg"]:
                continue
            total[a["app"] or "(不明)"] += min(cap_sec, max(0.0, b["ts"] - a["ts"]))
    return [{"app": app, "sec": round(sec)} for app, sec in total.most_common(20)]


def typing_stats(days, idle_sec=30):
    """文章入力のようす（文面は見ない）。同じアプリ・入力欄で、idle_sec 以内に続く入力と Enter を 1 通とみなす。
    返り値: {"messages": 通数, "rewrites": 打ち直し回数, "sec": 入力にかけた秒, "chars": 総文字数, "by_day": {日: [通, 打ち直し, 秒]}}"""
    total = {"messages": 0, "rewrites": 0, "sec": 0, "chars": 0}
    by_day = {}
    for date in sorted(days):
        cur = None
        day = [0, 0, 0]

        def close():
            if cur:
                day[0] += 1
                day[1] += cur["rw"]
                day[2] += round(cur["end"] - cur["start"])
                total["chars"] += cur["chars"]

        for s in days[date]:
            if s["kind"] == "input":
                v = s.get("value") or ""
                key = (s.get("app"), s.get("target"))
                if cur and cur["key"] == key and s["ts"] - cur["end"] <= idle_sec:
                    if cur["last"] and not v.startswith(cur["last"]) and v:
                        cur["rw"] += 1  # 前の内容の続きではない = 書き直し
                    cur["end"] = s["end"]
                else:
                    close()
                    cur = {"key": key, "start": s["ts"], "end": s["end"], "last": "", "rw": 0, "chars": 0}
                if v:
                    cur["last"] = v
                    cur["chars"] = len(v)
            elif s["kind"] == "keys" and cur and s.get("target", "").lower() == "enter":
                cur["end"] = max(cur["end"], s["end"])
            elif s["kind"] in ("click", "switch") and cur:
                close()
                cur = None
        close()
        by_day[date] = day
    for d in by_day.values():
        total["messages"] += d[0]
        total["rewrites"] += d[1]
        total["sec"] += d[2]
    total["by_day"] = by_day
    return total
