"""保存データの暗号化（S-02）。

鍵は Fernet（AES-128-CBC + HMAC）。鍵ファイルは Windows では DPAPI で保護し、
記録したユーザー本人のWindowsアカウントでしか復号できないようにする。
macOS では鍵そのものをログインキーチェーンに置き、key.bin には目印だけを書く。
"""
from __future__ import annotations

import logging
import os
import sys
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken

log = logging.getLogger(__name__)
KEY_FILE = "key.bin"
KEYCHAIN_MARK = b"keychain:v1"
KEYCHAIN_SERVICE = "pcsousa-recorder"
KEYCHAIN_ACCOUNT = "fernet-key"


def _keyring():
    import keyring
    return keyring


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


def _write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_bytes(data)
    if sys.platform != "win32":
        os.chmod(tmp, 0o600)
    os.replace(tmp, path)


def _load_mac(path: Path) -> bytes:
    kr = _keyring()
    if path.exists():
        blob = path.read_bytes()
        if blob.strip() != KEYCHAIN_MARK:
            return blob.strip()          # キーチェーンを使えなかった時に作った鍵（0600 のファイル）
        key = kr.get_password(KEYCHAIN_SERVICE, KEYCHAIN_ACCOUNT)
        if not key:
            raise RuntimeError("キーチェーンに暗号鍵が見つかりません（消すと過去の記録は読めません）")
        return key.encode()
    key = Fernet.generate_key()
    try:
        kr.set_password(KEYCHAIN_SERVICE, KEYCHAIN_ACCOUNT, key.decode())
        if kr.get_password(KEYCHAIN_SERVICE, KEYCHAIN_ACCOUNT) != key.decode():
            raise RuntimeError("キーチェーンに書いた鍵を読み戻せません")
        _write(path, KEYCHAIN_MARK)
    except Exception:
        log.warning("キーチェーンに鍵を保存できないため、自分だけが読めるファイル（0600）に保存します", exc_info=True)
        _write(path, key)
    return key


def load_or_create_key(data_dir: str) -> bytes:
    path = Path(data_dir) / KEY_FILE
    if sys.platform == "darwin":
        return _load_mac(path)
    if path.exists():
        return _unprotect(path.read_bytes())
    if sys.platform != "win32":
        log.warning("Windows以外のため鍵はDPAPIで保護されません（テスト用）")
    key = Fernet.generate_key()
    _write(path, _protect(key))
    return key


class Cipher:
    def __init__(self, key: bytes):
        self._f = Fernet(key)

    def encrypt(self, data: bytes) -> bytes:
        return self._f.encrypt(data)

    def decrypt(self, token: bytes) -> bytes:
        return self._f.decrypt(token)


__all__ = ["Cipher", "InvalidToken", "load_or_create_key"]
