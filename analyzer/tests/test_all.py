import hashlib
import io
import json
import os
import tarfile
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from pcsousa import ingest, patterns, steps, weekly
from pcsousa.common import ensure_dirs, load_config
from pcsousa.llm import parse_json

DATE = "2026-10-16"
BASE_TS = 1792105200.0  # 2026-10-16 09:00 JST 付近


def ev(i, type_, **kw):
    return {"type": type_, "ts": BASE_TS + i, "t": "x", **kw}


def sample_events():
    out = [ev(0, "recorder_start")]
    i = 1
    # 同じ手順を 4 回繰り返す（Excel を開く → 保存ボタン → 名前入力 → Enter）
    for rep in range(4):
        out += [ev(i, "window", process="EXCEL.EXE", title=f"売上{rep}.xlsx - Excel", change="focus"),
                ev(i + 1, "click", app="EXCEL.EXE", element={"name": "保存", "type": "Button"}),
                ev(i + 2, "screenshot", file=f"{DATE}/0900{rep:02d}_000.webp.enc", trigger="click"),
                ev(i + 3, "text_input", app="EXCEL.EXE", element={"name": "ファイル名", "type": "Edit"}, value=f"report{rep}"),
                ev(i + 4, "key_special", app="EXCEL.EXE", key="Enter")]
        i += 5
        out.append(ev(i, "idle_start", idle_sec=300))
        i += 400
        out.append(ev(i, "idle_end"))
    out += [ev(i + 1, "click", app="chrome.exe", element={"name": "x"}),
            ev(i + 2, "click", app="chrome.exe", element={"name": "x"}),
            ev(i + 3, "text_input", app="chrome.exe", element={"name": "pw", "is_password": True}, value="secret"),
            ev(i + 4, "stats", events=1)]
    return out


def make_bundle(dirpath, host="DESKTOP-TEST", date=DATE, events=None, top=None, bad_sha=False):
    events = sample_events() if events is None else events
    tar_path = Path(dirpath) / f"{host}_{date}.tar.gz"
    top = top or date
    with tarfile.open(tar_path, "w:gz") as tf:
        data = "\n".join(json.dumps(e, ensure_ascii=False) for e in events).encode()
        for name, payload in ((f"{top}/events.jsonl", data), (f"{top}/manifest.json", b"{}")):
            ti = tarfile.TarInfo(name)
            ti.size = len(payload)
            tf.addfile(ti, io.BytesIO(payload))
    digest = hashlib.sha256(tar_path.read_bytes()).hexdigest()
    if bad_sha:
        digest = "0" * 64
    Path(str(tar_path) + ".sha256").write_text(f"{digest}  {tar_path.name}\n")
    old = time.time() - 3600
    for p in (tar_path, Path(str(tar_path) + ".sha256")):
        os.utime(p, (old, old))
    return tar_path


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        os.environ["PCSOUSA_ROOT"] = self.tmp.name
        self.cfg = load_config()
        self.cfg["paths"]["incoming"].mkdir()
        ensure_dirs(self.cfg)

    def tearDown(self):
        os.environ.pop("PCSOUSA_ROOT", None)
        self.tmp.cleanup()


class TestIngest(Base):
    def test_ok_extracts_and_archives(self):
        make_bundle(self.cfg["paths"]["incoming"])
        self.assertEqual(ingest.ingest(self.cfg), [DATE])
        self.assertTrue((self.cfg["paths"]["raw"] / DATE / "events.jsonl").exists())
        self.assertEqual(list(self.cfg["paths"]["incoming"].iterdir()), [])
        self.assertEqual(len(list(self.cfg["paths"]["archive"].iterdir())), 2)
        self.assertTrue((self.cfg["paths"]["db"] / "steps" / f"{DATE}.jsonl").exists())

    def test_same_day_overwrites(self):
        make_bundle(self.cfg["paths"]["incoming"])
        ingest.ingest(self.cfg)
        (self.cfg["paths"]["raw"] / DATE / "stale.txt").write_text("x")
        make_bundle(self.cfg["paths"]["incoming"], events=[ev(1, "click", app="a")])
        ingest.ingest(self.cfg)
        self.assertFalse((self.cfg["paths"]["raw"] / DATE / "stale.txt").exists())
        self.assertEqual(len(steps.load_day(self.cfg, DATE)), 1)

    def test_bad_sha_is_kept(self):
        make_bundle(self.cfg["paths"]["incoming"], bad_sha=True)
        self.assertEqual(ingest.ingest(self.cfg), [])
        self.assertEqual(len(list(self.cfg["paths"]["incoming"].iterdir())), 2)

    def test_recent_file_waits(self):
        p = make_bundle(self.cfg["paths"]["incoming"])
        os.utime(p, None)
        self.assertEqual(ingest.ingest(self.cfg), [])

    def test_missing_sha_waits(self):
        p = make_bundle(self.cfg["paths"]["incoming"])
        Path(str(p) + ".sha256").unlink()
        self.assertEqual(ingest.ingest(self.cfg), [])
        self.assertTrue(p.exists())

    def test_unexpected_top_dir_rejected(self):
        make_bundle(self.cfg["paths"]["incoming"], top="2026-01-01")
        self.assertEqual(ingest.ingest(self.cfg), [])
        self.assertFalse((self.cfg["paths"]["raw"] / "2026-01-01").exists())
        self.assertEqual(len(list(self.cfg["paths"]["incoming"].iterdir())), 2)

    def test_prune_archive(self):
        old = self.cfg["paths"]["archive"] / "old.tar.gz"
        old.write_text("x")
        os.utime(old, (0, 0))
        ingest.prune_archive(self.cfg["paths"]["archive"], 30)
        self.assertFalse(old.exists())


class TestSteps(unittest.TestCase):
    def test_compress(self):
        st = steps.compress(sample_events())
        kinds = [s["kind"] for s in st]
        self.assertEqual(kinds[:4], ["switch", "click", "input", "keys"])
        self.assertEqual(st[1]["shots"], [f"{DATE}/090000_000.webp.enc"])
        # idle で区切られて 4 回分 + 最後の chrome がそれぞれ別セグメント
        self.assertEqual(len({s["seg"] for s in st}), 5)
        chrome = [s for s in st if s["app"] == "chrome.exe"]
        self.assertEqual(chrome[0]["n"], 2)
        self.assertEqual(chrome[1]["value"], "(パスワード)")
        self.assertNotIn("stats", kinds)

    def test_enter_echo_input_dropped(self):
        ev_in = lambda ts, v: ev(ts, "text_input", app="a", element={"name": "p"}, value=v)
        st = steps.compress([ev_in(0, "hello"), ev(1, "key_special", app="a", key="enter"),
                             ev_in(1.2, ""), ev_in(1.4, "hello"), ev_in(30, "next")])
        self.assertEqual([x["kind"] for x in st], ["input", "keys", "input"])
        self.assertEqual(st[2]["value"], "next")

    def test_enter_newline_merged(self):
        ev_in = lambda ts, v: ev(ts, "text_input", app="a", element={"name": "p"}, value=v)
        st = steps.compress([ev_in(0, "ab"), ev(1, "key_special", app="a", key="enter"),
                             ev_in(1.2, "ab\ncd"), ev(5, "key_special", app="a", key="enter")])
        self.assertEqual([x["kind"] for x in st], ["input", "keys"])
        self.assertEqual(st[0]["value"], "ab\ncd")

    def test_typing_stats_and_repeat_filter(self):
        ev_in = lambda ts, v: ev(ts, "text_input", app="a", element={"name": "p"}, value=v)
        evs = [ev_in(0, "ab"), ev(2, "key_special", app="a", key="enter"), ev_in(5, "xyz"),
               ev(8, "key_special", app="a", key="enter"), ev(100, "click", app="a")]
        st = steps.compress(evs)
        ty = patterns.typing_stats({DATE: st})
        self.assertEqual((ty["messages"], ty["rewrites"]), (1, 1))
        rep = patterns.find_repeats({DATE: st * 6, "2026-01-02": st * 6}, min_n=3)
        self.assertTrue(all(any(k.split("|")[0] not in ("input", "keys") for k in c["key"]) for c in rep))

    def test_gap_splits_segment(self):
        st = steps.compress([ev(0, "click", app="a"), ev(1000, "click", app="b")], segment_gap_sec=300)
        self.assertNotEqual(st[0]["seg"], st[1]["seg"])

    def test_value_truncated(self):
        st = steps.compress([ev(0, "text_input", app="a", element={}, value="あ" * 300)], max_value_chars=10)
        self.assertEqual(len(st[0]["value"]), 11)

    def test_signature_ignores_digits_and_doc(self):
        a = {"kind": "switch", "app": "EXCEL.EXE", "target": "売上1.xlsx - Excel"}
        b = {"kind": "switch", "app": "EXCEL.EXE", "target": "請求22.xlsx - Excel"}
        self.assertEqual(steps.signature(a), steps.signature(b))


class TestPatterns(unittest.TestCase):
    def test_find_repeats(self):
        days = {DATE: steps.compress(sample_events())}
        reps = patterns.find_repeats(days, top_n=5)
        self.assertTrue(reps)
        self.assertEqual(reps[0]["count"], 4)
        self.assertEqual(reps[0]["length"], 4)
        self.assertEqual(reps[0]["example"][1]["target"], "Button:保存")
        self.assertTrue(reps[0]["shots"])

    def test_app_usage(self):
        days = {DATE: steps.compress(sample_events())}
        usage = patterns.app_usage(days)
        self.assertEqual(usage[0]["app"], "EXCEL.EXE")


class TestWeekly(Base):
    def test_chunks_respect_budget(self):
        days = {DATE: steps.compress(sample_events() * 50)}
        chunks = weekly.render_chunks(days, 800)
        self.assertGreater(len(chunks), 1)
        self.assertTrue(all(len(b) <= 900 for _, b in chunks))

    def test_week_range(self):
        import datetime as dt
        s, e, label = weekly.week_range(dt.date(2026, 10, 23))
        self.assertEqual((s.isoformat(), label), ("2026-10-17", "2026-W43"))

    def test_rule_only_report(self):
        import datetime as dt
        make_bundle(self.cfg["paths"]["incoming"])
        ingest.ingest(self.cfg)
        self.cfg["llm"]["base_url"] = "http://127.0.0.1:9/v1"
        result, out = weekly.run(self.cfg, dt.date(2026, 10, 17))
        self.assertFalse(result["llm"]["used"])
        self.assertTrue((out / "report.html").exists())
        self.assertIn("Button:保存", (out / "report.html").read_text())

    def test_with_fake_llm(self):
        import datetime as dt
        calls = []

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                self._send({"data": [{"id": "m"}]})

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                calls.append(body)
                c = body["messages"][1]["content"]
                text = c if isinstance(c, str) else c[0]["text"]
                if "最終結果" in text:
                    ans = {"summary": "s", "top_tasks": [{"rank": 1, "name": "Excel保存", "steps": ["a"]}], "improvements": []}
                elif "スクリーンショット" in text:
                    ans = {"screen": "Excel画面", "task": "保存"}
                else:
                    ans = {"tasks": [{"name": "Excel保存"}], "improvements": []}
                self._send({"choices": [{"message": {"content": "```json\n" + json.dumps(ans, ensure_ascii=False) + "\n```"}}]})

            def _send(self, obj):
                b = json.dumps(obj).encode()
                self.send_response(200)
                self.send_header("Content-Length", str(len(b)))
                self.end_headers()
                self.wfile.write(b)

        srv = HTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            make_bundle(self.cfg["paths"]["incoming"])
            ingest.ingest(self.cfg)
            shots = self.cfg["paths"]["raw"] / DATE / "shots"
            shots.mkdir()
            from PIL import Image
            Image.new("RGB", (64, 48), "white").save(shots / "090000_000.webp", "WEBP")
            self.cfg["llm"]["base_url"] = f"http://127.0.0.1:{srv.server_port}/v1"
            result, out = weekly.run(self.cfg, dt.date(2026, 10, 17))
        finally:
            srv.shutdown()
        self.assertTrue(result["llm"]["used"])
        self.assertEqual(result["final"]["top_tasks"][0]["name"], "Excel保存")
        self.assertEqual(len(result["vision"]), 1)
        img_calls = [c for c in calls if not isinstance(c["messages"][1]["content"], str)]
        self.assertTrue(img_calls[0]["messages"][1]["content"][1]["image_url"]["url"].startswith("data:image/jpeg"))
        self.assertIn("Excel保存", (out / "report.html").read_text())

        # 2 回目は保存済みの応答を使い、LLM には問い合わせない（Colab が切れた後の再開）
        n = len(calls)
        self.cfg["llm"]["base_url"] = "http://127.0.0.1:9/v1"
        from unittest import mock
        with mock.patch.object(weekly.Client, "available", return_value=True):
            result2, _ = weekly.run(self.cfg, dt.date(2026, 10, 17))
        self.assertEqual(len(calls), n)
        self.assertEqual(result2["llm"]["cache_hits"], n)
        self.assertEqual(result2["final"]["top_tasks"][0]["name"], "Excel保存")


class TestSample(Base):
    def test_sample_week_finds_expense_routine(self):
        import datetime as dt
        from pcsousa import sample
        paths = sample.generate(self.cfg["paths"]["incoming"], dt.date(2026, 11, 22), days=7)
        self.assertEqual(len(paths), 5)   # 土日は記録なし
        self.assertEqual(len(ingest.ingest(self.cfg)), 5)
        self.cfg["llm"]["base_url"] = "http://127.0.0.1:9/v1"
        result, out = weekly.run(self.cfg, dt.date(2026, 11, 22))
        top = result["rule_repeats"][0]
        self.assertEqual(len(top["days"]), 5)
        self.assertIn("expense.example.com", json.dumps(top["example"], ensure_ascii=False))
        self.assertTrue(any((self.cfg["paths"]["raw"] / "2026-11-16" / "shots").iterdir()))


class TestTimeLimit(Base):
    def test_over_limit_still_writes_report(self):
        import datetime as dt
        from unittest import mock
        make_bundle(self.cfg["paths"]["incoming"])
        ingest.ingest(self.cfg)
        self.cfg["run"] = {"time_limit_min": 0, "merge_reserve_min": 0}
        with mock.patch.object(weekly.Client, "available", return_value=True), \
                mock.patch.object(weekly.Client, "chat_json", return_value={"summary": "s", "top_tasks": []}) as cj:
            result, out = weekly.run(self.cfg, dt.date(2026, 10, 17))
        # 分割分析と画像解析は飛ばし、最終まとめだけ行う
        self.assertEqual(cj.call_count, 1)
        self.assertTrue(any("時間上限" in e for e in result["llm"]["errors"]))
        self.assertTrue((out / "report.html").exists())


class TestDashboard(Base):
    def test_build_escapes_and_links_weeks(self):
        import datetime as dt
        from pcsousa import dashboard
        make_bundle(self.cfg["paths"]["incoming"])
        ingest.ingest(self.cfg)
        self.cfg["llm"]["base_url"] = "http://127.0.0.1:9/v1"
        result, out = weekly.run(self.cfg, dt.date(2026, 10, 17))
        result["final"] = {"summary": "<script>x</script>", "top_tasks": [
            {"rank": 1, "name": "Excel保存", "est_minutes_per_week": "約30分", "automation": {"method": "Script"}}]}
        (out / "report.json").write_text(json.dumps(result, ensure_ascii=False))
        web = dashboard.build(self.cfg)
        html = (web / "index.html").read_text()
        self.assertNotIn("<script>x</script>", html)
        self.assertIn("Excel保存", html)
        self.assertIn("30分", html)
        self.assertIn("2026-W42.html", html)
        self.assertIn("10/16", html)  # ヒートマップに記録日が出る


class TestParseJson(unittest.TestCase):
    def test_variants(self):
        self.assertEqual(parse_json('前置き {"a": 1} 後書き'), {"a": 1})
        self.assertEqual(parse_json('<think>x</think>```json\n{"a": 2}\n```'), {"a": 2})


if __name__ == "__main__":
    unittest.main()


class TestApiKey(unittest.TestCase):
    """Strata のようにキーが要るサーバーへ Authorization を付けて送る。"""

    def test_key_header_and_sources(self):
        from pcsousa.llm import Client, load_api_key
        seen = []

        class H(BaseHTTPRequestHandler):
            def do_GET(self):
                seen.append(self.headers.get("Authorization"))
                body = b'{"data": [{"id": "m"}]}'
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *a):
                pass

        srv = HTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            with tempfile.TemporaryDirectory() as d:
                kf = Path(d) / "key"
                kf.write_text("secret-1\n")
                llm = {"base_url": f"http://127.0.0.1:{srv.server_port}/v1", "model": "m",
                       "timeout_sec": 5, "max_output_tokens": 10, "api_key_file": str(kf)}
                old = os.environ.pop("PCSOUSA_LLM_KEY", None)
                try:
                    self.assertTrue(Client({"llm": llm}).available())
                    os.environ["PCSOUSA_LLM_KEY"] = "secret-2"
                    self.assertEqual(load_api_key(llm), "secret-2")
                    del os.environ["PCSOUSA_LLM_KEY"]
                    self.assertIsNone(load_api_key({}))
                    self.assertTrue(Client({"llm": {**llm, "api_key_file": ""}}).available())
                finally:
                    if old is not None:
                        os.environ["PCSOUSA_LLM_KEY"] = old
        finally:
            srv.shutdown()
        self.assertEqual(seen, ["Bearer secret-1", None])
