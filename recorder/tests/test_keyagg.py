from recorder.keyagg import KeyAggregator


def press(agg, s, ts=0.0):
    out = []
    for i, ch in enumerate(s):
        out += agg.on_press("char", ch, None, ts + i * 0.1)
    return out


def test_text_session_and_enter_flush():
    agg = KeyAggregator(idle_sec=3)
    press(agg, "abc")
    agg.on_press("backspace", None, None, 1.0)
    agg.on_press("space", None, None, 1.1)
    out = agg.on_press("enter", None, None, 1.2)
    assert [e["type"] for e in out] == ["text_input", "key_special"]
    assert out[0]["typed"] == "ab "
    assert out[0]["keys"] == 5 and out[0]["backspaces"] == 1
    assert agg.session is None


def test_ctrl_combo_is_separate_and_maps_control_char():
    agg = KeyAggregator()
    agg.on_press("ctrl_l", None, None, 0)
    out = agg.on_press("char", "\x03", 67, 0.1)
    assert out == [{"type": "key_combo", "ts": 0.1, "combo": "ctrl+c"}]
    agg.on_release("ctrl_l")
    press(agg, "x", 0.2)
    assert agg.session["chars"] == ["x"]


def test_shift_only_is_typing_not_combo():
    agg = KeyAggregator()
    agg.on_press("shift", None, None, 0)
    assert agg.on_press("char", "A", 65, 0.1) == []
    assert agg.session["chars"] == ["A"]


def test_ctrl_shift_combo_label():
    agg = KeyAggregator()
    agg.on_press("ctrl_r", None, None, 0)
    agg.on_press("shift_l", None, None, 0)
    out = agg.on_press("char", None, 0x54, 0.1)
    assert out[0]["combo"] == "ctrl+shift+t"


def test_idle_flush_and_stuck_modifier_release():
    agg = KeyAggregator(idle_sec=3)
    agg.on_press("ctrl_l", None, None, 0)       # 離した通知を取りこぼしたと仮定
    agg.mods.discard("ctrl")
    press(agg, "hi", 1)
    assert agg.tick(2.0) == []
    out = agg.tick(5.0)
    assert out[0]["typed"] == "hi" and out[0]["reason"] == "idle"
    agg.on_press("ctrl_l", None, None, 10)
    agg.tick(20)
    assert agg.mods == set()


def test_mark_no_text_discards_and_blocks_chars():
    agg = KeyAggregator()
    press(agg, "sec")
    agg.mark_no_text("password")
    press(agg, "ret", 1)
    out = agg.flush(2, "click")
    assert "typed" not in out[0]
    assert out[0]["no_text"] == "password" and out[0]["keys"] == 6


def test_take_new_session_only_once():
    agg = KeyAggregator()
    press(agg, "a")
    assert agg.take_new_session() is not None
    press(agg, "b", 1)
    assert agg.take_new_session() is None


def test_max_len():
    agg = KeyAggregator(max_len=3)
    press(agg, "abcdef")
    assert agg.flush(1, "x")[0]["typed"] == "abc"
