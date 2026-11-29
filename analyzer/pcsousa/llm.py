"""OpenAI 互換サーバー（/v1/chat/completions。llama-server など）の呼び出し。"""
import base64
import io
import json
import re
import urllib.error
import urllib.request

from .common import log


class LLMError(RuntimeError):
    pass


class Client:
    def __init__(self, cfg):
        c = cfg["llm"]
        self.base = c["base_url"].rstrip("/")
        self.model = c["model"]
        self.timeout = c["timeout_sec"]
        self.max_output = c["max_output_tokens"]

    def _post(self, path, body):
        req = urllib.request.Request(self.base + path, data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                return json.load(r)
        except (urllib.error.URLError, TimeoutError, ValueError) as e:
            raise LLMError(f"{path}: {e}") from e

    def available(self):
        try:
            with urllib.request.urlopen(self.base + "/models", timeout=10) as r:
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

    def chat_json(self, system, user_content, max_tokens=None):
        text = self.chat(system, user_content, max_tokens)
        return parse_json(text)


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
