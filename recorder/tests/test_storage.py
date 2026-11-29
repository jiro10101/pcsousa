import datetime as dt
import time

from recorder.crypto import Cipher, load_or_create_key
from recorder.storage import EventStore, iter_events, list_dates, purge_old, read_shot


def make(tmp_path):
    cipher = Cipher(load_or_create_key(str(tmp_path)))
    return cipher, EventStore(str(tmp_path), cipher)


def test_roundtrip_and_encrypted_on_disk(tmp_path):
    cipher, store = make(tmp_path)
    ts = time.time()
    store.write({"ts": ts, "type": "click", "note": "日本語テキスト"})
    store.write({"ts": ts + 1, "type": "key_combo", "combo": "ctrl+c"})
    store.close()
    date = dt.datetime.fromtimestamp(ts).strftime("%Y-%m-%d")
    files = list((tmp_path / "events" / date).glob("*.enc"))
    assert files
    raw = files[0].read_bytes()
    assert "日本語".encode() not in raw and b"ctrl+c" not in raw
    evs = list(iter_events(str(tmp_path), cipher, date))
    assert [e["type"] for e in evs] == ["click", "key_combo"]
    assert evs[0]["note"] == "日本語テキスト"
    assert list_dates(str(tmp_path)) == [date]


def test_key_reused_across_instances(tmp_path):
    k1 = load_or_create_key(str(tmp_path))
    k2 = load_or_create_key(str(tmp_path))
    assert k1 == k2


def test_corrupt_line_is_skipped(tmp_path):
    cipher, store = make(tmp_path)
    ts = time.time()
    store.write({"ts": ts, "type": "a"})
    store.close()
    date = dt.datetime.fromtimestamp(ts).strftime("%Y-%m-%d")
    f = next((tmp_path / "events" / date).glob("*.enc"))
    with open(f, "ab") as fh:
        fh.write(b"gAAAAAbroken-line\n")   # 書き込み途中で落ちた想定
    _, store2 = make(tmp_path)
    store2.write({"ts": ts + 1, "type": "b"})
    store2.close()
    assert [e["type"] for e in iter_events(str(tmp_path), cipher, date)] == ["a", "b"]


def test_hour_rotation(tmp_path):
    cipher, store = make(tmp_path)
    base = dt.datetime(2026, 10, 15, 9, 59, 59).timestamp()
    store.write({"ts": base, "type": "a"})
    store.write({"ts": base + 2, "type": "b"})
    store.close()
    names = sorted(p.name for p in (tmp_path / "events" / "2026-10-15").iterdir())
    assert names == ["events-09.jsonl.enc", "events-10.jsonl.enc"]


def test_shot_encrypted(tmp_path):
    cipher, store = make(tmp_path)
    rel = store.save_shot(time.time(), b"RIFFxxxxWEBP")
    assert (tmp_path / "shots" / rel).read_bytes() != b"RIFFxxxxWEBP"
    assert read_shot(str(tmp_path), cipher, rel) == b"RIFFxxxxWEBP"


def test_purge_old(tmp_path):
    for d in ("2026-09-01", "2026-10-14"):
        (tmp_path / "events" / d).mkdir(parents=True)
        (tmp_path / "shots" / d).mkdir(parents=True)
    (tmp_path / "events" / "not-a-date").mkdir()
    removed = purge_old(str(tmp_path), 30, today=dt.date(2026, 10, 15))
    assert len(removed) == 2
    assert (tmp_path / "events" / "2026-10-14").exists()
    assert not (tmp_path / "events" / "2026-09-01").exists()
    assert (tmp_path / "events" / "not-a-date").exists()
