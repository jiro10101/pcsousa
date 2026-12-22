"""OpenAI 互換サーバー（/v1/chat/completions。llama-server など）の呼び出し。"""
import base64
import hashlib
import io
import json
import os
import re
import urllib.error
import urllib.request
from pathlib import Path

from .common import log


class LLMError(RuntimeError):
    pass


class Client:
    def __init__(self, cfg, cache_dir=None):
        c = cfg["llm"]
        self.base = c["base_url"].rstrip("/")
        self.model = c["model"]
        self.timeout = c["timeout_sec"]
        self.max_output = c["max_output_tokens"]
        # 応答のキャッシュ（途中で止まった解析を、同じ問い合わせをやり直さずに再開するため）
        self.cache_dir = Path(cache_dir) if cache_dir else None
        self.cache_hits = 0
        self.api_key = load_api_key(c)

    def _headers(self, extra=None):
        h = dict(extra or {})
        if self.api_key:
            h["Authorization"] = "Bearer " + self.api_key
        return h

    def _post(self, path, body):
        req = urllib.request.Request(self.base + path, data=json.dumps(body).encode(),
                                     headers=self._headers({"Content-Type": "application/json"}))
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                return json.load(r)
        except (urllib.error.URLError, TimeoutError, ValueError) as e:
            raise LLMError(f"{path}: {e}") from e

    def available(self):
        try:
            req = urllib.request.Request(self.base + "/models", headers=self._headers())
            with urllib.request.urlopen(req, timeout=10) as r:
                json.load(r)
            return True
        except (urllib.error.URLError, TimeoutError, ValueError, OSError) as e:
            log.warning("LLM に接続できません（%s）: %s", self.base, e)
            return False

    def chat(self, system, user_content, max_tokens=None):
        body = {
            "model": self.model,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user_content}],
            "max_tokens": max_tokens or self.max_output,
            "temperature": 0.2,
        }
        res = self._post("/chat/completions", body)
        try:
            return res["choices"][0]["message"]["content"] or ""
        except (KeyError, IndexError, TypeError) as e:
            raise LLMError(f"応答の形式が想定外: {str(res)[:200]}") from e

    def _cache_path(self, system, user_content, max_tokens):
        key = json.dumps([self.model, system, user_content, max_tokens or self.max_output],
                         ensure_ascii=False, sort_keys=True)
        return self.cache_dir / (hashlib.sha256(key.encode()).hexdigest() + ".json")

    def chat_json(self, system, user_content, max_tokens=None):
        path = self._cache_path(system, user_content, max_tokens) if self.cache_dir else None
        if path and path.exists():
            try:
                obj = json.loads(path.read_text(encoding="utf-8"))
                self.cache_hits += 1
                return obj
            except ValueError:
                pass   # 書きかけ等で壊れていれば問い合わせ直す
        obj = parse_json(self.chat(system, user_content, max_tokens))
        if path:
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(".tmp")
            tmp.write_text(json.dumps(obj, ensure_ascii=False), encoding="utf-8")
            tmp.replace(path)
        return obj


def load_api_key(llm_cfg):
    """API キー（Strata など、キーが要るサーバー用）。

    環境変数 PCSOUSA_LLM_KEY か、llm.api_key_file に書いたファイル（1 行目）から読む。
    キーそのものは設定ファイルに書かない。無ければキーなしで呼ぶ。
    """
    key = os.environ.get("PCSOUSA_LLM_KEY", "").strip()
    if key:
        return key
    path = (llm_cfg.get("api_key_file") or "").strip()
    if path:
        p = Path(path).expanduser()
        try:
            return p.read_text(encoding="utf-8").splitlines()[0].strip() or None
        except (FileNotFoundError, IndexError):
            log.warning("API キーのファイルが見つからないか空です: %s", p)
    return None


def parse_json(text):
    """応答から最初の JSON オブジェクトを取り出す（```json 囲みや前置きがあっても拾う）。"""
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.S)
    m = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.S)
    cands = [m.group(1)] if m else []
    start = text.find("{")
    if start >= 0:
        cands.append(text[start:text.rfind("}") + 1])
    for c in cands:
        try:
            return json.loads(c)
        except ValueError:
            continue
    raise LLMError(f"JSON を読み取れません: {text[:200]}")


def image_content(path, max_side):
    """webp を縮小して JPEG の data URL にする（サーバ側が webp 非対応でも通るように）。"""
    from PIL import Image

    with Image.open(path) as im:
        im = im.convert("RGB")
        im.thumbnail((max_side, max_side))
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=80)
    return {"type": "image_url",
            "image_url": {"url": "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()}}
