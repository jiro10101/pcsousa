"""Recorder 本体。

入力フック・ホットキー・ブラウザ拡張・トレイからの通知はすべてキューに入り、
1本のワーカースレッド（run()）が順番に処理して保存する。フック側のコールバックは
キューに積むだけなので、操作の体感遅延は出ない（非機能「性能」）。
"""
from __future__ import annotations

import datetime as dt
import logging
import os
import queue
import threading
from pathlib import Path
import time
import uuid

import psutil

from . import __version__
from .config import Config
from .exclusions import Exclusions
from .keyagg import KeyAggregator
from .platform_base import Platform
from .screenshot import ShotDiff, encode_webp
from .storage import EventStore, purge_old

log = logging.getLogger(__name__)

WINDOW_POLL_SEC = 0.3
TITLE_MIN_INTERVAL_SEC = 1.0
SCROLL_FLUSH_SEC = 1.0
STATS_SEC = 60.0
PURGE_SEC = 6 * 3600.0
IDLE_CHECK_SEC = 5.0


def _iso(ts: float) -> str:
    return dt.datetime.fromtimestamp(ts).isoformat(timespec="milliseconds")


class Recorder:
    def __init__(self, cfg: Config, platform: Platform, store: EventStore, clock=time.time):
        self.cfg = cfg
        self.pf = platform
        self.store = store
        self.clock = clock
        self.excl = Exclusions(cfg.exclusions)
        self.agg = KeyAggregator(cfg.keyboard.flush_idle_sec, cfg.keyboard.max_text_len)
        self.diff = ShotDiff(cfg.screenshot.diff_threshold)
        self.q: queue.Queue = queue.Queue(maxsize=20000)
        self.uia_skip = {p.lower() for p in cfg.uia.skip_processes}

        self.running = False
        self.paused = False
        self.task: dict | None = None
        self.fg: dict | None = None
        self.fg_key = None
        self.fg_excluded = False
        self.browser_url: str | None = None
        self.browser_url_excluded = False
        self.idle = False

        self._last_poll = 0.0
        self._last_title_emit = 0.0
        self._pending_title = False
        self._last_clip_poll = 0.0
        self._clip_seq = None
        self._last_idle_check = 0.0
        self._pending_shot: tuple[float, str] | None = None
        self._next_periodic = 0.0
        self._last_shot = 0.0
        self._scroll = None
        self._press: dict = {}
        self._last_stats = 0.0
        self._last_purge = 0.0
        self._last_export = 0.0
        self._export_thread = None
        self.dropped = 0
        self.shots_skipped_nochange = 0
        self._proc = psutil.Process(os.getpid())
        self._proc.cpu_percent(None)

        self.on_state_change = None   # トレイ表示の更新用 callable(Recorder)
        self.on_message = None        # 利用者へのお知らせ用 callable(title, text)（トレイの通知）

    # ------------------------------------------------------------ 外部スレッドから
    def put(self, item: tuple) -> None:
        try:
            self.q.put_nowait(item)
        except queue.Full:
            self.dropped += 1

    def command(self, name: str, arg=None) -> None:
        self.put(("cmd", name, arg, self.clock()))

    # ------------------------------------------------------------ メインループ
    def run(self) -> None:
        self.running = True
        now = self.clock()
        self._next_periodic = now + self.cfg.screenshot.periodic_sec
        self._clip_seq = self._safe(self.pf.clipboard_seq)
        self._emit("recorder_start", version=__version__, pid=os.getpid(),
                   data_dir=self.cfg.data_dir)
        self._purge(now)
        while self.running:
            try:
                item = self.q.get(timeout=0.1)
            except queue.Empty:
                item = None
            if item is not None:
                try:
                    self._handle(item)
                except Exception:
                    log.exception("イベント処理で例外: %r", item[:1])
            try:
                self._periodic(self.clock())
            except Exception:
                log.exception("定期処理で例外")
        self._shutdown()

    def stop(self) -> None:
        self.command("quit")

    def step(self, now: float | None = None) -> None:
        """テスト用：キューを空にして定期処理を1回まわす。"""
        while True:
            try:
                self._handle(self.q.get_nowait())
            except queue.Empty:
                break
        self._periodic(self.clock() if now is None else now)

    def _shutdown(self) -> None:
        now = self.clock()
        self._flush_text(now, "stop")
        self._flush_scroll(now, force=True)
        if self.task:
            self._task_end(now, reason="stop")
        self._emit("recorder_stop", dropped=self.dropped)
        self.store.close()
        self.pf.close()

    # ------------------------------------------------------------ 状態
    @property
    def suppressed(self) -> bool:
        """記録してはいけない状態か（一時停止・除外アプリ・除外URL）。"""
        if self.paused or self.fg_excluded:
            return True
        return self._fg_is_browser() and self.browser_url_excluded

    def _fg_is_browser(self) -> bool:
        return bool(self.fg) and self.excl.is_browser(self.fg["process"])

    def _app(self) -> str | None:
        return self.fg["process"] if self.fg else None

    def _notify(self) -> None:
        if self.on_state_change:
            try:
                self.on_state_change(self)
            except Exception:
                log.debug("トレイ更新失敗", exc_info=True)

    # ------------------------------------------------------------ 保存
    def _emit(self, etype: str, ts: float | None = None, **fields) -> dict:
        ts = self.clock() if ts is None else ts
        ev = {"ts": round(ts, 3), "t": _iso(ts), "type": etype}
        ev.update({k: v for k, v in fields.items() if v is not None})
        if self.task and "task" not in ev:
            ev["task"] = self.task["id"]
        self.store.write(ev)
        return ev

    # ------------------------------------------------------------ 受信処理
    def _handle(self, item: tuple) -> None:
        kind = item[0]
        if kind == "cmd":
            self._command(item[1], item[2], item[3])
            return
        if kind == "browser":
            self._browser(item[1], item[2])
            return
        # 以下は入力フック由来。直前にフォアグラウンドを確認してから判断する
        ts = item[-1]
        self._poll_window(ts, force=True)
        if kind == "key":
            self._key(*item[1:])
        elif kind == "key_up":
            self.agg.on_release(item[1])
        elif kind == "click":
            self._click(*item[1:])
        elif kind == "mouse_up":
            self._mouse_up(*item[1:])
        elif kind == "scroll":
            self._scroll_in(*item[1:])

    # --- キーボード
    def _key(self, name: str, char: str | None, vk: int | None, ts: float) -> None:
        if self.suppressed:
            # 修飾キーの押下状態だけは追う（再開直後の誤判定を防ぐ）。文字は一切扱わない
            if name.startswith(("ctrl", "alt", "cmd", "shift")):
                self.agg.on_press(name, None, vk, ts)
            return
        for ev in self.agg.on_press(name, char, vk, ts):
            self._emit_key_event(ev)
        s = self.agg.take_new_session()
        if s is not None:
            self._start_text_session(s)

    def _start_text_session(self, s: dict) -> None:
        kb = self.cfg.keyboard
        app = (self._app() or "").lower()
        ctx = None
        if self._fg_is_browser() and kb.browser_text_from_extension:
            self.agg.mark_no_text("browser")
        elif app in self.uia_skip:
            if not kb.record_text_when_unknown:
                self.agg.mark_no_text("unknown_field")
        else:
            ctx = self.pf.begin_text_session()
            if ctx is None and not kb.record_text_when_unknown:
                self.agg.mark_no_text("unknown_field")
            elif ctx and ctx.get("is_password"):
                self.agg.mark_no_text("password")
            elif ctx and ctx.get("is_password") is None and not kb.record_text_when_unknown:
                self.agg.mark_no_text("unknown_field")
        if not kb.record_text:
            self.agg.mark_no_text("disabled")
        s["ctx"] = ctx
        s["app"] = self._app()

    def _emit_key_event(self, ev: dict) -> None:
        etype, ts = ev.pop("type"), ev.pop("ts")
        if etype != "text_input":
            self._emit(etype, ts, app=self._app(), **ev)
            return
        ctx = ev.pop("ctx", None)
        value = None
        if "no_text" not in ev and ctx is not None:
            value = self.pf.read_text_session_value(self.cfg.keyboard.max_text_len)
        self._emit("text_input", ts, app=self._app(), element=ctx, value=value, **ev)

    def _flush_text(self, ts: float, reason: str) -> None:
        for ev in self.agg.flush(ts, reason):
            self._emit_key_event(ev)

    # --- マウス
    def _click(self, x: int, y: int, button: str, ts: float) -> None:
        self._press[button] = (x, y, ts)
        if self.suppressed:
            return
        self._flush_text(ts, "click")
        self._flush_scroll(ts, force=True)
        elem = None
        if (self._app() or "").lower() not in self.uia_skip:
            elem = self.pf.element_at(x, y)
        self._emit("click", ts, app=self._app(), x=x, y=y, button=button, element=elem)
        self._schedule_shot(ts, "click")

    def _mouse_up(self, x: int, y: int, button: str, ts: float) -> None:
        start = self._press.pop(button, None)
        if not start or self.suppressed:
            return
        sx, sy, st = start
        if abs(x - sx) + abs(y - sy) >= self.cfg.mouse.drag_min_px:
            self._emit("drag", ts, app=self._app(), button=button,
                       x0=sx, y0=sy, x=x, y=y, ms=round((ts - st) * 1000))
            self._schedule_shot(ts, "drag")

    def _scroll_in(self, x: int, y: int, dx: int, dy: int, ts: float) -> None:
        if self.suppressed or not self.cfg.mouse.record_scroll:
            return
        if self._scroll is None:
            self._scroll = {"start": ts, "last": ts, "dx": 0, "dy": 0, "n": 0, "x": x, "y": y,
                            "app": self._app()}
        s = self._scroll
        s["dx"] += dx
        s["dy"] += dy
        s["n"] += 1
        s["last"] = ts

    def _flush_scroll(self, now: float, force: bool = False) -> None:
        s = self._scroll
        if s and (force or now - s["last"] >= SCROLL_FLUSH_SEC):
            self._scroll = None
            self._emit("scroll", s["start"], app=s["app"], x=s["x"], y=s["y"],
                       dx=s["dx"], dy=s["dy"], n=s["n"], end=round(s["last"], 3))
            self._schedule_shot(now, "scroll")

    # --- ブラウザ拡張（F-REC-04）
    def _browser(self, p: dict, ts: float) -> None:
        kind = str(p.get("kind", "unknown"))[:32]
        url = p.get("url")
        if kind in ("nav", "tab_activated", "focus"):
            self.browser_url = url
            self.browser_url_excluded = self.excl.url_excluded(url)
        if self.paused:
            return
        if self.excl.url_excluded(url) or self.excl.url_excluded(p.get("frameUrl")):
            return   # 除外URLでの操作は一切残さない
        ev = {k: p.get(k) for k in ("url", "title", "tabId", "el", "href", "x", "y")}
        if kind == "input":
            if p.get("redacted") or (p.get("el") or {}).get("inputType") == "password":
                ev["redacted"] = True
            elif not self.cfg.keyboard.record_text:
                # 入力値を残さない設定：値も、要素に含まれる本文（contenteditable の中身など）も捨てる
                ev["no_text"] = "disabled"
                if isinstance(ev.get("el"), dict):
                    ev["el"] = {k: v for k, v in ev["el"].items() if k != "text"}
            else:
                v = p.get("value")
                ev["value"] = v[: self.cfg.keyboard.max_text_len] if isinstance(v, str) else v
        if kind == "focus":
            return   # URL追跡のためだけの通知
        self._emit("browser_" + kind, ts, **ev)
        if kind in ("nav", "click", "submit"):
            self._schedule_shot(ts, "browser_" + kind)

    # --- コマンド（ホットキー・トレイ）
    def _command(self, name: str, arg, ts: float) -> None:
        if name == "quit":
            self.running = False
        elif name == "pause_toggle":
            self._set_paused(not self.paused, ts)
        elif name == "pause":
            self._set_paused(True, ts)
        elif name == "resume":
            self._set_paused(False, ts)
        elif name == "task_start":
            self._task_start(ts, str(arg or "無題のタスク")[:200])
        elif name == "task_end":
            self._task_end(ts)
        elif name == "export_now":
            if not self.cfg.export.out_dir:
                self._message("書き出し先がありません", "トレイのメニューの「書き出し先を選ぶ…」で決めてください")
            elif self._export_thread and self._export_thread.is_alive():
                self._message("書き出し中です", "少し待ってから、もう一度試してください")
            else:
                self._maybe_export(ts, force=True, manual=True)
        elif name == "set_export_dir":
            from . import consent
            out = str(arg or "").strip()
            try:
                if out:
                    Path(out).mkdir(parents=True, exist_ok=True)
                consent.set_export_dir(self.cfg.data_dir, out)
            except Exception as ex:
                log.exception("書き出し先を保存できませんでした: %s", out)
                self._message("書き出し先を保存できませんでした", f"{type(ex).__name__}: {ex}")
                return
            self.cfg.export.out_dir = out
            self._emit("export_dir_set", ts)
            self._message("書き出し先を設定しました", out or "（書き出さない）")
            self._notify()
        else:
            log.warning("不明なコマンド: %s", name)

    def _set_paused(self, paused: bool, ts: float) -> None:
        if paused == self.paused:
            return
        if paused:
            self._flush_text(ts, "pause")
            self._flush_scroll(ts, force=True)
            self._emit("pause", ts)
            self.paused = True
        else:
            self.paused = False
            self._emit("resume", ts)
            self.diff.reset()
            self._schedule_shot(ts, "resume")
        self._notify()

    def _task_start(self, ts: float, name: str) -> None:
        if self.task:
            self._task_end(ts, reason="next_task")
        self._flush_text(ts, "task")
        self.task = {"id": uuid.uuid4().hex[:12], "name": name, "start": ts}
        self._emit("task_mark", ts, action="start", name=name)
        self._shoot(ts, "task_start", force=True)
        self._notify()

    def _task_end(self, ts: float, reason: str = "user") -> None:
        if not self.task:
            return
        self._flush_text(ts, "task")
        if not self.suppressed:
            self._shoot(ts, "task_end", force=True)
        self._emit("task_mark", ts, action="end", name=self.task["name"],
                   duration_sec=round(ts - self.task["start"], 1), reason=reason)
        self.task = None
        self._notify()

    # ------------------------------------------------------------ 定期処理
    def _periodic(self, now: float) -> None:
        self._poll_window(now)
        for ev in self.agg.tick(now):
            self._emit_key_event(ev)
        self._flush_scroll(now)
        self._poll_clipboard(now)
        self._check_idle(now)
        self._maybe_shoot(now)
        if now - self._last_stats >= STATS_SEC:
            self._stats(now)
        if now - self._last_purge >= PURGE_SEC:
            self._purge(now)
        self._maybe_export(now)

    # --- 解析に渡す束の自動書き出し（export.out_dir を設定した時だけ）
    def _maybe_export(self, now: float, force: bool = False, manual: bool = False) -> None:
        e = self.cfg.export
        if not e.out_dir or (e.interval_min <= 0 and not force):
            return
        if not force and now - self._last_export < e.interval_min * 60:
            return
        if self._export_thread and self._export_thread.is_alive():
            return
        self._last_export = now
        self._export_thread = threading.Thread(target=self._export, args=(now, manual), name="export", daemon=True)
        self._export_thread.start()

    def _export(self, now: float, manual: bool = False) -> None:
        from . import bundle   # 遅延 import（起動を軽くする）
        e = self.cfg.export
        today = dt.datetime.fromtimestamp(now).date()
        if manual:
            self._message("書き出しを始めました", e.out_dir)
        written, errors = [], []
        for d in (today - dt.timedelta(days=1), today):
            try:
                p = bundle.build(self.cfg.data_dir, self.store.cipher, d.isoformat(), e.out_dir, e.host, shots=e.shots)
                if p:
                    log.info("書き出しました: %s", p)
                    written.append(p.name)
            except Exception as ex:
                log.exception("書き出しに失敗しました（%s → %s）", d, e.out_dir)
                errors.append(f"{d}: {type(ex).__name__}: {ex}")
        if errors:
            self._message("書き出しに失敗しました", "\n".join(errors)[:250])
        elif manual:
            if written:
                self._message("書き出しました", "\n".join(written) + "\n→ " + e.out_dir)
            else:
                self._message("書き出す記録がありません", "昨日と今日の記録が見つかりませんでした")

    def _message(self, title: str, text: str) -> None:
        log.info("お知らせ: %s %s", title, text)
        if self.on_message:
            try:
                self.on_message(title, text)
            except Exception:
                log.debug("通知に失敗", exc_info=True)

    def _poll_window(self, now: float, force: bool = False) -> None:
        if not force and now - self._last_poll < WINDOW_POLL_SEC:
            if self._pending_title and now - self._last_title_emit >= TITLE_MIN_INTERVAL_SEC:
                self._emit_window(now, "title")
            return
        self._last_poll = now
        fg = self._safe(self.pf.foreground)
        key = (fg["hwnd"], fg["title"]) if fg else None
        if key == self.fg_key:
            if self._pending_title and now - self._last_title_emit >= TITLE_MIN_INTERVAL_SEC:
                self._emit_window(now, "title")
            return
        hwnd_changed = (fg and fg["hwnd"]) != (self.fg and self.fg["hwnd"])
        if hwnd_changed:
            self._flush_text(now, "window")
            self._flush_scroll(now, force=True)
        self.fg, self.fg_key = fg, key
        self.fg_excluded = bool(fg) and self.excl.window_excluded(fg["process"], fg["title"])
        if hwnd_changed:
            self._emit_window(now, "focus")
        elif now - self._last_title_emit >= TITLE_MIN_INTERVAL_SEC:
            self._emit_window(now, "title")
        else:
            self._pending_title = True   # タイトルが短時間に何度も変わる（進捗表示など）のをまとめる

    def _emit_window(self, now: float, change: str) -> None:
        self._pending_title = False
        self._last_title_emit = now
        if self.paused:
            return
        fg = self.fg
        if not fg:
            self._emit("window", now, change=change, process=None)
            return
        if self.fg_excluded:
            # 除外アプリは「使っていた」ことだけ残す（時間集計用）。タイトルは残さない
            self._emit("window", now, change=change, process=fg["process"], excluded=True)
            return
        self._emit("window", now, change=change, process=fg["process"], title=fg["title"],
                   hwnd=fg["hwnd"], pid=fg["pid"])
        self._schedule_shot(now, "window" if change == "focus" else "title")

    def _poll_clipboard(self, now: float) -> None:
        c = self.cfg.clipboard
        if not c.enabled or now - self._last_clip_poll < c.poll_sec:
            return
        self._last_clip_poll = now
        seq = self._safe(self.pf.clipboard_seq)
        if seq is None or seq == self._clip_seq:
            return
        self._clip_seq = seq
        if self.suppressed:
            return
        data = self._safe(self.pf.clipboard_read, c.max_len) or {}
        if data.get("excluded"):
            self._emit("clipboard", now, app=self._app(), excluded=True)
            return
        if not c.store_content:
            data.pop("text", None)
            if "files" in data:
                data["files"] = len(data["files"])
        self._emit("clipboard", now, app=self._app(), **data)

    def _check_idle(self, now: float) -> None:
        if now - self._last_idle_check < IDLE_CHECK_SEC:
            return
        self._last_idle_check = now
        idle = self._safe(self.pf.idle_seconds) or 0.0
        th = self.cfg.idle.threshold_sec
        if not self.idle and idle >= th:
            self.idle = True
            self._flush_text(now, "idle")
            self._emit("idle_start", now - idle, idle_sec=round(idle))
        elif self.idle and idle < th:
            self.idle = False
            self._emit("idle_end", now)

    # --- スクリーンショット
    def _schedule_shot(self, ts: float, trigger: str) -> None:
        if not self.cfg.screenshot.enabled:
            return
        at = ts + self.cfg.screenshot.after_event_delay_sec
        if self._pending_shot is None or at < self._pending_shot[0]:
            self._pending_shot = (at, trigger)

    def _maybe_shoot(self, now: float) -> None:
        sc = self.cfg.screenshot
        if not sc.enabled:
            return
        trigger = None
        if self._pending_shot and now >= self._pending_shot[0]:
            if now - self._last_shot >= sc.min_interval_sec:
                trigger = self._pending_shot[1]
                self._pending_shot = None
        elif now >= self._next_periodic:
            trigger = "periodic"
        if trigger is None:
            return
        self._next_periodic = now + sc.periodic_sec
        if self.suppressed or self.idle:
            return
        self._shoot(now, trigger)

    def _shoot(self, now: float, trigger: str, force: bool = False) -> None:
        sc = self.cfg.screenshot
        if not sc.enabled or self.suppressed:
            return
        rect = self.pf.window_rect(self.fg["hwnd"]) if self.fg else None
        img = self._safe(self.pf.screenshot, rect)
        if img is None:
            return
        self._last_shot = now
        changed, diff = self.diff.check(img, force=force)
        if not changed:
            self.shots_skipped_nochange += 1
            return
        data, size = encode_webp(img, sc.max_width, sc.webp_quality)
        rel = self.store.save_shot(now, data)
        self._emit("screenshot", now, file=rel, trigger=trigger, app=self._app(),
                   w=size[0], h=size[1], diff=diff, bytes=len(data))

    # --- 自己監視・保守
    def _stats(self, now: float) -> None:
        self._last_stats = now
        cpu = self._proc.cpu_percent(None) / (psutil.cpu_count() or 1)
        self._emit("stats", now, cpu_pct=round(cpu, 2),
                   rss_mb=round(self._proc.memory_info().rss / 2**20, 1),
                   events=self.store.events_written, shots=self.store.shots_written,
                   shots_skipped=self.shots_skipped_nochange, bytes=self.store.bytes_written,
                   queue=self.q.qsize(), dropped=self.dropped, **(self._safe(self.pf.stats) or {}))

    def _purge(self, now: float) -> None:
        self._last_purge = now
        # 「今日」は注入された時計から取る（実時間を使うとテストの固定日付が保持期間切れになる）
        removed = purge_old(self.cfg.data_dir, self.cfg.storage.retention_days,
                            today=dt.datetime.fromtimestamp(now).date())
        if removed:
            self._emit("purge", now, removed=len(removed), retention_days=self.cfg.storage.retention_days)

    @staticmethod
    def _safe(fn, *args):
        try:
            return fn(*args)
        except Exception:
            log.debug("プラットフォーム呼び出し失敗: %s", getattr(fn, "__name__", fn), exc_info=True)
            return None
