"""解析に渡す束（tar.gz）の形式と伏せ字処理。"""
import datetime as dt
import hashlib
import json
import tarfile

from recorder.bundle import build, scrub_text
from recorder.crypto import Cipher, load_or_create_key
from recorder.storage import EventStore

T0 = dt.datetime(2026, 10, 15, 10, 0, 0).timestamp()


def test_scrub_text():
    s = scrub_text("連絡先 taro.yamada@example.co.jp / 090-1234-5678 / 4111 1111 1111 1111")
    assert "example" not in s and "5678" not in s and "4111" not in s
    assert s.count("<email>") == 1 and s.count("<tel>") == 1 and s.count("<card>") == 1
    assert scrub_text("2026-10-15 10:00 請求書.xlsx") == "2026-10-15 10:00 請求書.xlsx"


def test_build_bundle(tmp_path):
    data = tmp_path / "data"
    cipher = Cipher(load_or_create_key(str(data)))
    store = EventStore(str(data), cipher)
    rel = store.save_shot(T0, b"RIFFxxxxWEBP")
    store.write({"ts": T0, "t": "2026-10-15T10:00:00", "type": "window", "process": "outlook.exe",
                 "title": "受信トレイ - someone@example.com - Outlook"})
    store.write({"ts": T0 + 1, "t": "2026-10-15T10:00:01", "type": "screenshot", "file": rel})
    store.close()

    out = tmp_path / "out"
    p = build(str(data), cipher, "2026-10-15", str(out), host="pc")
    assert p.name == "pc_2026-10-15.tar.gz"
    sha = (out / "pc_2026-10-15.tar.gz.sha256").read_text().split()
    assert sha[0] == hashlib.sha256(p.read_bytes()).hexdigest() and sha[1] == p.name
    assert not list(out.glob("*.part"))
    with tarfile.open(p) as tf:
        names = set(tf.getnames())
        assert {"2026-10-15/events.jsonl", "2026-10-15/manifest.json"} <= names
        assert "2026-10-15/shots/" + rel.split("/")[-1].removesuffix(".enc") in names
        evs = [json.loads(l) for l in tf.extractfile("2026-10-15/events.jsonl").read().decode().splitlines()]
        man = json.loads(tf.extractfile("2026-10-15/manifest.json").read())
    assert "example.com" not in evs[0]["title"] and "<email>" in evs[0]["title"]
    assert evs[1]["file"].endswith(".webp")
    assert man["schema"] == "pcrecorder/plaintext-1" and man["events"] == 2 and man["shots"] == 1

    assert build(str(data), cipher, "2026-10-16", str(out)) is None
