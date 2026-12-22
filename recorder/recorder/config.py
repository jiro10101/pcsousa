"""設定（config.yaml）の読み込み。未指定の項目は既定値を使う。"""
from __future__ import annotations

import os
import sys
from dataclasses import dataclass, field, fields, is_dataclass
from pathlib import Path

import yaml


def default_data_dir() -> str:
    if sys.platform == "darwin":
        return str(Path.home() / "Library" / "Application Support" / "PCRecorder")
    base = os.environ.get("LOCALAPPDATA") or str(Path.home() / ".local" / "share")
    return str(Path(base) / "PCRecorder")


# アプリ名は Windows ではプロセス名（chrome.exe）、macOS ではアプリ名（Google Chrome）で記録される。
# 既定の一覧には両方の名前を入れておく
BROWSERS = ["chrome.exe", "msedge.exe", "Google Chrome", "Microsoft Edge"]


@dataclass
class StorageConfig:
    data_dir: str = ""                 # 空なら %LOCALAPPDATA%\PCRecorder（macOS は ~/Library/Application Support/PCRecorder）
    retention_days: int = 30           # F-STO-03 生データの保持日数


@dataclass
class KeyboardConfig:
    # 入力文字列（キー入力・ブラウザのフォーム値）を保存するか。False ならキー数だけ残す。
    # 第三者配布版では既定でオフ（利用者が設定で明示的にオンにする）
    record_text: bool = False
    flush_idle_sec: float = 3.0        # この秒数入力がなければ1フィールド分の入力として確定
    max_text_len: int = 2000
    # ブラウザでは入力値を拡張機能（パスワード欄を判定できる）から取る。
    # キーフック側では打鍵数だけ数え、文字は残さない。
    browser_text_from_extension: bool = True
    # UI Automation で入力欄の種類（パスワード欄か）が分からない時に文字を残すか
    record_text_when_unknown: bool = False


@dataclass
class MouseConfig:
    record_scroll: bool = True
    drag_min_px: int = 10


@dataclass
class ScreenshotConfig:
    enabled: bool = True
    periodic_sec: float = 30.0         # F-REC-05 定期取得
    after_event_delay_sec: float = 0.5 # クリック・画面遷移の何秒後に撮るか（描画待ち）
    min_interval_sec: float = 2.0      # 連続クリック時の撮りすぎ防止
    max_width: int = 1600
    webp_quality: int = 60
    diff_threshold: float = 1.5        # 縮小グレー画像の平均差分(0-255)。これ未満は「変化なし」で保存しない


@dataclass
class ClipboardConfig:
    enabled: bool = True
    store_content: bool = False        # F-REC-06 内容の保存はオプション
    max_len: int = 500
    poll_sec: float = 0.5


@dataclass
class UIAConfig:
    enabled: bool = True
    timeout_sec: float = 1.0
    path_depth: int = 5
    # Chrome/Edge に UI Automation で問い合わせると、ブラウザ側がアクセシビリティを有効化して
    # CPU・メモリが増えることがある。ブラウザの要素情報は拡張機能から取るので既定でスキップ。
    skip_processes: list = field(default_factory=lambda: list(BROWSERS))


@dataclass
class ExclusionConfig:
    # S-01 / F-REC-09: 記録しないアプリ・画面
    processes: list = field(default_factory=lambda: [
        "KeePass.exe", "KeePassXC.exe", "1Password.exe", "Bitwarden.exe",
        "CredentialUIBroker.exe", "LogonUI.exe", "consent.exe", "LockApp.exe",
        # macOS
        "1Password", "1Password 7", "Bitwarden", "KeePassXC", "Keychain Access", "キーチェーンアクセス",
        "Passwords", "パスワード", "SecurityAgent", "loginwindow", "ScreenSaverEngine",
        "coreautha", "universalAccessAuthWarn",
    ])
    window_title_patterns: list = field(default_factory=lambda: [
        r"(?i)keepass", r"(?i)bitwarden", r"(?i)1password",
        r"ネットバンキング", r"インターネットバンキング", r"(?i)online banking",
    ])
    url_patterns: list = field(default_factory=lambda: [
        r"(?i)^https?://accounts\.google\.com/",
        r"(?i)^https?://login\.",
        r"(?i)/(login|signin|sign_in|sign-in|auth|oauth2?)(/|\?|$)",
        r"(?i)^https?://[^/]*bank[^/]*/",
    ])
    browser_processes: list = field(default_factory=lambda: list(BROWSERS))


@dataclass
class HotkeyConfig:
    # pynput の書式（macOS では <alt> が Option キー。⌘ は <cmd>）
    pause_toggle: str = "<ctrl>+<alt>+<shift>+p"   # F-REC-07
    task_toggle: str = "<ctrl>+<alt>+<shift>+t"    # F-REC-08


@dataclass
class BridgeConfig:
    enabled: bool = True
    port: int = 47811
    token: str = ""                    # 空なら初回起動時に生成して data_dir/bridge_token.txt に保存


@dataclass
class ExportConfig:
    # 解析に渡す日ごとの tar.gz（<host>_<日付>.tar.gz と .sha256）を書き出す先。
    # Google ドライブ パソコン版の同期フォルダ（例: G:\\マイドライブ\\pcsousa\\incoming）を指定すると、
    # Colab のノートブックからそのまま読める。空なら書き出さない。
    out_dir: str = ""
    host: str = "pc"                   # ファイル名に付ける名前（PC 名を出したくなければ既定のまま）
    shots: bool = True                 # スクリーンショットも含めるか
    interval_min: int = 60             # 記録中に自動で書き出す間隔（分）。0 なら自動では書き出さない


@dataclass
class IdleConfig:
    threshold_sec: float = 300.0


@dataclass
class Config:
    storage: StorageConfig = field(default_factory=StorageConfig)
    keyboard: KeyboardConfig = field(default_factory=KeyboardConfig)
    mouse: MouseConfig = field(default_factory=MouseConfig)
    screenshot: ScreenshotConfig = field(default_factory=ScreenshotConfig)
    clipboard: ClipboardConfig = field(default_factory=ClipboardConfig)
    uia: UIAConfig = field(default_factory=UIAConfig)
    exclusions: ExclusionConfig = field(default_factory=ExclusionConfig)
    hotkeys: HotkeyConfig = field(default_factory=HotkeyConfig)
    bridge: BridgeConfig = field(default_factory=BridgeConfig)
    idle: IdleConfig = field(default_factory=IdleConfig)
    export: ExportConfig = field(default_factory=ExportConfig)

    @property
    def data_dir(self) -> str:
        return self.storage.data_dir or default_data_dir()


def _merge(obj, data: dict, path: str = "") -> None:
    known = {f.name: f for f in fields(obj)}
    for key, value in (data or {}).items():
        if key not in known:
            raise ValueError(f"設定に不明な項目があります: {path}{key}")
        current = getattr(obj, key)
        if is_dataclass(current):
            if not isinstance(value, dict):
                raise ValueError(f"{path}{key} はセクションです")
            _merge(current, value, f"{path}{key}.")
        else:
            setattr(obj, key, value)


def load_config(path: str | None = None) -> Config:
    cfg = Config()
    candidates = [path] if path else [
        os.path.join(default_data_dir(), "config.yaml"),
        os.path.join(os.getcwd(), "config.yaml"),
    ]
    for p in candidates:
        if p and os.path.isfile(p):
            with open(p, encoding="utf-8") as f:
                _merge(cfg, yaml.safe_load(f) or {})
            break
    else:
        if path:
            raise FileNotFoundError(path)
    return cfg
