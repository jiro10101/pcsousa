"""除外判定（S-01 / F-REC-09）。"""
from __future__ import annotations

import re

from .config import ExclusionConfig


class Exclusions:
    def __init__(self, cfg: ExclusionConfig):
        self.processes = {p.lower() for p in cfg.processes}
        self.title_res = [re.compile(p) for p in cfg.window_title_patterns]
        self.url_res = [re.compile(p) for p in cfg.url_patterns]
        self.browsers = {p.lower() for p in cfg.browser_processes}

    def is_browser(self, process: str | None) -> bool:
        return bool(process) and process.lower() in self.browsers

    def url_excluded(self, url: str | None) -> bool:
        return bool(url) and any(r.search(url) for r in self.url_res)

    def window_excluded(self, process: str | None, title: str | None) -> bool:
        if process and process.lower() in self.processes:
            return True
        return bool(title) and any(r.search(title) for r in self.title_res)
