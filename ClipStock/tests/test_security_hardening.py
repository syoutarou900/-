# -*- coding: utf-8 -*-
"""Security hardening / adversarial tests for ClipStock.

Added by the 2026-12-01 security audit follow-up (Group A).  Covers the
audit fix (history items are validated on load, so a corrupted or
hand-edited history.json can no longer crash add()/expire()/
items_in_set() with KeyError) plus hostile store inputs.
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from store import DEFAULT_GAP_SECONDS, Store

T0 = 1_700_000_000.0


def _valid_item(**over):
    item = {"id": "abc123", "text": "hello", "kind": "other",
            "reason": "other", "ts": T0, "pinned": False, "set_id": "s1"}
    item.update(over)
    return item


def _data(items, sets=None):
    return {"items": items,
            "sets": sets if sets is not None else
                    [{"id": "s1", "name": "set", "created": T0}],
            "current_set_id": "s1", "last_ts": T0}


def test_item_missing_keys_is_dropped_not_crashing():
    bad = _valid_item()
    del bad["pinned"]
    st = Store.from_dict(_data([bad, _valid_item(id="ok1")]))
    assert [i["id"] for i in st.items] == ["ok1"]
    # The operations that used to raise KeyError now work.
    st.add("next", "other", "other", ts=T0 + 1)
    assert st.expire(60, now=T0 + 3600) >= 0
    assert isinstance(st.items_in_set("s1"), list)


def test_item_missing_text_or_id_dropped():
    no_text = _valid_item(id="x1")
    del no_text["text"]
    no_id = _valid_item()
    del no_id["id"]
    st = Store.from_dict(_data([no_text, no_id, _valid_item(id="ok")]))
    assert [i["id"] for i in st.items] == ["ok"]


def test_item_with_wrong_types_dropped():
    st = Store.from_dict(_data([
        _valid_item(id="a", ts="not-a-number"),
        _valid_item(id="b", pinned="yes"),
        _valid_item(id="c", text=123),
        _valid_item(id="d", set_id=None),
        _valid_item(id="ok"),
    ]))
    assert [i["id"] for i in st.items] == ["ok"]


def test_kind_and_reason_defaulted_when_missing():
    item = _valid_item(id="k1")
    del item["kind"]
    del item["reason"]
    st = Store.from_dict(_data([item]))
    assert len(st.items) == 1
    assert st.items[0]["kind"] == "other"
    assert st.items[0]["reason"] == ""


def test_sets_without_id_or_name_dropped():
    st = Store.from_dict(_data(
        [_valid_item()],
        sets=[{"id": "s1", "name": "set", "created": T0},
              {"name": "no id"},
              {"id": "s2"},
              "not-a-dict"]))
    assert [s["id"] for s in st.sets] == ["s1"]


def test_gap_seconds_invalid_falls_back():
    for bad in ("abc", None, 0, -30, float("nan")):
        st = Store.from_dict(_data([]), gap_seconds=bad)
        assert st.gap_seconds == DEFAULT_GAP_SECONDS, bad
    st = Store.from_dict(_data([]), gap_seconds=600)
    assert st.gap_seconds == 600


def test_non_dict_and_garbage_top_level():
    for bad in (None, [], "text", 42, {"items": "nope", "sets": 7}):
        st = Store.from_dict(bad)
        assert st.items == [] and st.sets == []


def test_load_zero_byte_and_truncated_files(tmp_path):
    p = tmp_path / "history.json"
    p.write_bytes(b"")
    assert Store.load(str(p)).items == []
    p.write_text('{"items": [{"id": "x", "tex', encoding="utf-8")
    assert Store.load(str(p)).items == []
    p.write_text('[1, 2, 3]', encoding="utf-8")
    assert Store.load(str(p)).items == []


def test_load_damaged_history_then_add_and_expire(tmp_path):
    p = tmp_path / "history.json"
    damaged = {"items": [{"id": "broken"},  # missing almost everything
                         _valid_item(id="good", pinned=True)],
               "sets": [{"id": "s1", "name": "set", "created": T0}],
               "current_set_id": "s1", "last_ts": T0}
    p.write_text(json.dumps(damaged), encoding="utf-8")
    st = Store.load(str(p))
    assert [i["id"] for i in st.items] == ["good"]
    st.add("fresh", "other", "other", ts=T0 + 10)
    removed = st.expire(60, now=T0 + 7200)
    assert removed == 1  # only the fresh unpinned item; pinned survives
    assert [i["id"] for i in st.items] == ["good"]


def test_huge_and_emoji_text_items():
    st = Store()
    big = st.add("あ" * 200_000, "other", "other", ts=T0)
    assert big is not None
    emo = st.add("📄✨🎉", "other", "other", ts=T0 + 1)
    assert emo is not None
    # Round trip through save/load keeps them usable.
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "h.json")
        st.save(path)
        st2 = Store.load(path)
        assert len(st2.items) == 2
