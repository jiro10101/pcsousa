"""保存データの暗号化（S-02）。

鍵は Fernet（AES-128-CBC + HMAC）。鍵ファイルは Windows では DPAPI で保護し、
記録したユーザー本人のWindowsアカウントでしか復号できないようにする。
"""
from __future__ import annotations

import logging
import os
import sys
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken

log = logging.getLogger(__name__)
KEY_FILE = "key.bin"


def _protect(data: bytes) -> bytes:
    if sys.platform == "win32":
        import win32crypt
        return win32crypt.CryptProtectData(data, "PCRecorder", None, None, None, 0)
    return data


def _unprotect(blob: bytes) -> bytes:
    if sys.platform == "win32":
        import win32crypt
        return win32crypt.CryptUnprotectData(blob, None, None, None, 0)[1]
    return blob


def load_or_create_key(data_dir: str) -> bytes:
    path = Path(data_dir) / KEY_FILE
    if path.exists():
        return _unprotect(path.read_bytes())
    if sys.platform != "win32":
        log.warning("Windows以外のため鍵はDPAPIで保護されません（テスト用）")
    path.parent.mkdir(parents=True, exist_ok=True)
    key = Fernet.generate_key()
    tmp = path.with_suffix(".tmp")
    tmp.write_bytes(_protect(key))
    os.replace(tmp, path)
    return key


class Cipher:
    def __init__(self, key: bytes):
        self._f = Fernet(key)

    def encrypt(self, data: bytes) -> bytes:
        return self._f.encrypt(data)

    def decrypt(self, token: bytes) -> bytes:
        return self._f.decrypt(token)


__all__ = ["Cipher", "InvalidToken", "load_or_create_key"]
