"""Typed model parsing/round-trip and strict JSON IO tests."""
from __future__ import annotations

import json

import pytest

from core.jsonio import JsonIoError, read_json, write_json, write_text_atomic
from core.models import AiDocument, CompoundPathItem, GroupItem, ImageItem, Issue, PathItem, TextItem, UnsupportedItem


def test_issue_dict():
    i = Issue.from_dict({"code": "X", "message": "m", "itemId": "L0-1"})
    assert (i.code, i.message, i.item_id, i.severity) == ("X", "m", "L0-1", "warning")
    assert i.to_dict() == {"code": "X", "message": "m", "itemId": "L0-1"}


def test_document_roundtrip_and_item_types(make_doc):
    doc = make_doc(
        [
            {
                "index": 0, "name": "Layer 1", "visible": True, "locked": False, "printable": True, "opacity": 100, "blendMode": "NORMAL",
                "items": [
                    {"id": "L0-0", "type": "path", "index": 0, "bounds": [10, -10, 60, -60], "closed": True,
                     "points": [{"anchor": [10, -10], "left": [10, -10], "right": [20, -10], "type": "CORNER"}],
                     "fill": {"type": "cmyk", "values": [0, 0, 0, 100]}, "stroke": {"type": "none"},
                     "strokeWeight": 2, "strokeCap": "ROUNDENDCAP", "strokeJoin": "ROUNDENDJOIN", "miterLimit": 8,
                     "dashes": [3, 2], "evenodd": False, "filled": True, "stroked": False, "opacity": 100, "blendMode": "NORMAL"},
                    {"id": "L0-1", "type": "compoundPath", "index": 1, "bounds": [0, 0, 10, -10],
                     "subPaths": [{"index": 0, "closed": True, "evenodd": False, "points": [{"anchor": [0, 0], "left": [0, 0], "right": [0, 0]}]}],
                     "fill": {"type": "rgb", "values": [1, 2, 3]}, "stroke": {"type": "none"}, "strokeWeight": 0,
                     "filled": True, "stroked": False, "opacity": 100, "blendMode": "NORMAL"},
                    {"id": "L0-2", "type": "group", "index": 2, "bounds": [0, 0, 100, -100], "clipped": True,
                     "children": [{"id": "L0-2-0", "type": "text", "index": 0, "bounds": [0, 0, 100, -30], "contents": "مرحبا",
                                   "textType": "point", "anchor": [100, -20], "paragraphs": [], "runs": []}]},
                    {"id": "L0-3", "type": "raster", "index": 3, "bounds": [0, 0, 50, -50], "embedded": True,
                     "asset": "Assets/a.png", "pixelWidth": 100, "pixelHeight": 100, "opacity": 50, "blendMode": "MULTIPLY"},
                    {"id": "L0-4", "type": "placed", "index": 4, "bounds": [0, 0, 50, -50], "embedded": False,
                     "asset": "Assets/b.pdf", "file": "C:/x/b.pdf", "fileExists": True},
                    {"id": "L0-5", "type": "plugin", "index": 5, "bounds": [0, 0, 1, -1], "illustratorType": "PluginItem"},
                ],
            }
        ]
    )
    assert isinstance(doc.layers[0].items[0], PathItem)
    assert doc.layers[0].items[0].stroke_cap == "ROUNDENDCAP"
    assert doc.layers[0].items[0].dashes == [3.0, 2.0]
    assert isinstance(doc.layers[0].items[1], CompoundPathItem)
    assert doc.layers[0].items[1].fill.type == "rgb"
    group = doc.layers[0].items[2]
    assert isinstance(group, GroupItem) and group.clipped and isinstance(group.children[0], TextItem)
    assert doc.layers[0].items[3].blend_mode == "MULTIPLY"
    assert isinstance(doc.layers[0].items[3], ImageItem) and doc.layers[0].items[3].embedded
    assert doc.layers[0].items[4].source_file == "C:/x/b.pdf" and doc.layers[0].items[4].file_exists
    assert isinstance(doc.layers[0].items[5], UnsupportedItem) and doc.layers[0].items[5].illustrator_type == "PluginItem"
    # round-trip: items keep their exact serialisable shape
    raw = doc.to_dict()
    doc2 = AiDocument.from_dict(raw)
    assert doc2.to_dict() == raw


def test_text_with_diacritics_tatweel_whitespace_survives_roundtrip(make_doc):
    contents = "مُحَمَّد  ـــ  AI2ID\t\nسطر"
    doc = make_doc([{
        "index": 0, "name": "L", "items": [{
            "id": "T", "type": "text", "bounds": [0, 0, 100, -40], "textType": "point", "anchor": [100, -20],
            "contents": contents, "paragraphs": [{"index": 0, "text": contents, "length": len(contents), "attributes": {}}],
            "runs": [{"start": 0, "end": len(contents) - 1, "text": contents, "attributes": {"font": "ArialMT", "size": 14}}],
        }],
    }])
    tf = doc.layers[0].items[0]
    assert isinstance(tf, TextItem)
    assert tf.contents == contents
    assert doc.to_dict()["layers"][0]["items"][0]["contents"] == contents


def test_write_json_is_utf8_roundtrip_and_atomic(tmp_path):
    p = tmp_path / "sub" / "data.json"
    data = {"arabic": "مَرْحَبًا", "emoji": "A→I", "nested": [1, 2, {"k": None}]}
    write_json(p, data)
    raw_bytes = p.read_bytes()
    assert "مَرْحَبًا".encode("utf-8") in raw_bytes  # not escaped ASCII
    assert read_json(p) == data
    assert not list(p.parent.glob("*.tmp"))
    write_json(p, {"second": True})
    assert read_json(p) == {"second": True}


def test_read_json_accepts_bom_and_rejects_bad_input(tmp_path):
    bom = tmp_path / "bom.json"
    bom.write_bytes(b"\xef\xbb\xbf" + json.dumps({"a": 1}).encode("utf-8"))
    assert read_json(bom) == {"a": 1}
    with pytest.raises(JsonIoError):
        read_json(tmp_path / "missing.json")
    bad = tmp_path / "bad.json"
    bad.write_text("{not json", encoding="utf-8")
    with pytest.raises(JsonIoError):
        read_json(bad)
    empty = tmp_path / "empty.json"
    empty.write_text("   ", encoding="utf-8")
    with pytest.raises(JsonIoError):
        read_json(empty)
    invalid_utf8 = tmp_path / "bad_utf8.json"
    invalid_utf8.write_bytes(b"\xff\xfe\x00")
    with pytest.raises(JsonIoError):
        read_json(invalid_utf8)


def test_write_text_atomic(tmp_path):
    p = tmp_path / "report.md"
    write_text_atomic(p, "line1\nمحتوى\n", encoding="utf-8")
    assert p.read_text(encoding="utf-8") == "line1\nمحتوى\n"
    write_text_atomic(p, "second", encoding="utf-8")
    assert p.read_text(encoding="utf-8") == "second"
