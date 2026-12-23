"""Pure unit tests for the Illustrator model -> InDesign import plan mapper."""
from __future__ import annotations

import pytest

from conversion.plan import (
    PlanBuilder,
    PLAN_SCHEMA_VERSION,
    WORLD_READY_COMPOSER,
    STANDARD_COMPOSER,
    direction_is_right,
)
from tests.conftest import build_ai_dict, char_attrs, layer, para_attrs, run

from core.models import AiDocument


def _text_item(item_id: str, contents: str, paragraphs: list[dict], runs: list[dict], *, bounds=(100, -120, 500, -200), anchor=(500, -135), text_type="point", **extra) -> dict:
    d = {
        "id": item_id, "type": "text", "index": 0, "name": "", "bounds": list(bounds), "hidden": False, "locked": False,
        "opacity": 100, "blendMode": "NORMAL", "textType": text_type, "contents": contents, "characters": len(contents),
        "anchor": list(anchor) if anchor else None, "paragraphs": paragraphs, "runs": runs, "primaryFont": "ArialMT",
        "size": 12, "paragraphCount": len(paragraphs), "lineCount": 1, "orientation": "HORIZONTAL",
    }
    d.update(extra)
    return d


def _para(text: str, **attrs) -> dict:
    return {"index": 0, "text": text, "length": len(text), "attributes": attrs}


def _path_item(item_id: str, *, bounds=(10, -20, 110, -70), closed=True, points=None, **overrides) -> dict:
    d = {
        "id": item_id, "type": "path", "index": 0, "name": "", "bounds": list(bounds), "hidden": False, "locked": False,
        "opacity": 100, "blendMode": "NORMAL", "closed": closed,
        "points": points or [
            {"anchor": [10, -20], "left": [5, -25], "right": [15, -20], "type": "CORNER"},
            {"anchor": [110, -70], "left": [100, -60], "right": [120, -80], "type": "SMOOTH"},
        ],
        "fill": {"type": "cmyk", "values": [10, 20, 30, 40]}, "stroke": {"type": "none"},
        "strokeWeight": None, "strokeCap": "BUTTENDCAP", "strokeJoin": "MITERENDJOIN", "miterLimit": None,
        "dashes": [], "evenodd": False, "filled": True, "stroked": False,
    }
    d.update(overrides)
    return d


def _image_item(item_id: str, *, bounds=(20, -30, 220, -130), asset="Assets/logo.png", **overrides) -> dict:
    d = {
        "id": item_id, "type": "raster", "index": 0, "name": "", "bounds": list(bounds), "hidden": False, "locked": False,
        "opacity": 100, "blendMode": "NORMAL", "embedded": True, "asset": asset, "assetScale": 200,
        "pixelWidth": 400, "pixelHeight": 200, "imageColorSpace": "RGB", "file": None, "fileExists": False,
    }
    d.update(overrides)
    return d


# ============================================================================
# Text + Arabic RTL
# ============================================================================
def test_rtl_text_preserves_exact_characters_and_applies_numeric_direction(make_doc):
    p0 = "مَرْحَبًا  AI2ID Studio"
    p1 = "تاريخ النشر 03-09-2026"
    contents = p0 + "\r" + p1
    # runs split the date across separately formatted runs, as real Illustrator files do
    r1 = run(0, p0, char_attrs(font="ArialMT", fontFamily="Arial", fontStyle="Regular", size=12, leading=16,
                               fill={"type": "cmyk", "values": [0, 0, 0, 100]}))
    r2 = run(len(r1["text"]), "\r" + "تاريخ النشر ", char_attrs(font="ArialMT", size=12, leading=16))
    start = len(p0) + 1 + len("تاريخ النشر ")
    runs = [r1, r2]
    for txt, bold in (("03", True), ("-", False), ("09", True), ("-", False), ("2026", True)):
        attrs = char_attrs(font="Arial-BoldMT" if bold else "ArialMT", fontFamily="Arial", fontStyle="Bold" if bold else "Regular",
                           size=14 if bold else 12, leading=18, digitSet="ARABIC_DIGITS", fill={"type": "rgb", "values": [222, 51, 101]})
        runs.append(run(start, txt, attrs))
        start += len(txt)
    assert "".join(r["text"] for r in runs) == contents

    doc = make_doc([layer([_text_item(
        "T1", contents,
        [
            _para(p0, justification="RIGHT", paragraphDirection="RIGHT_TO_LEFT_DIRECTION", firstLineIndent=3, spaceAfter=4),
            _para(p1, justification="FULLJUSTIFYLASTLINERIGHT", paragraphDirection="RIGHT_TO_LEFT_DIRECTION", leftIndent=2),
        ],
        runs,
    )])])
    plan = PlanBuilder(doc, image_root="C:/pkg").build()
    node = plan.plan["document"]["layers"][0]["items"][0]
    assert node["kind"] == "text"
    assert node["contents"] == contents  # diacritics, double spaces, CRLF position all untouched
    assert [r["text"] for r in node["runs"]] == [r["text"] for r in runs]
    assert node["storyDirection"] == "RIGHT_TO_LEFT_DIRECTION"
    assert node["composer"] == WORLD_READY_COMPOSER
    assert plan.plan["schemaVersion"] == PLAN_SCHEMA_VERSION
    assert plan.plan["generator"]["application"] == "ai-to-id"

    # paragraphs
    paras = node["paragraphs"]
    assert len(paras) == 2
    assert paras[0]["text"] == p0 and paras[1]["text"] == p1
    assert paras[0]["direction"] == "RIGHT_TO_LEFT_DIRECTION"
    assert paras[0]["justification"] == "RIGHT_ALIGN"
    assert paras[1]["justification"] == "RIGHT_JUSTIFIED"
    assert paras[0]["composer"] == WORLD_READY_COMPOSER
    assert paras[0]["firstLineIndent"] == 3 and paras[0]["spaceAfter"] == 4
    assert paras[1]["leftIndent"] == 2
    assert paras[0].get("numericDirectionOverride") is True
    assert paras[1].get("numericDirectionOverride") is True
    assert paras[0]["directionRaw"] == "RIGHT_TO_LEFT_DIRECTION"

    # numeric runs get characterDirection LTR, non-numeric runs are untouched
    dirs = [r.get("characterDirection") for r in node["runs"]]
    assert dirs == ["DEFAULT_DIRECTION", "DEFAULT_DIRECTION", "LEFT_TO_RIGHT_DIRECTION", "LEFT_TO_RIGHT_DIRECTION",
                    "LEFT_TO_RIGHT_DIRECTION", "LEFT_TO_RIGHT_DIRECTION", "LEFT_TO_RIGHT_DIRECTION"]
    for r in node["runs"][2:]:
        assert r["digitsType"] == "ARABIC_DIGITS"
    # fonts / sizes / colors
    assert node["runs"][2]["font"] == {"postscript": "Arial-BoldMT", "family": "Arial", "style": "Bold"}
    assert node["runs"][2]["size"] == 14.0
    assert node["runs"][2]["fill"]["kind"] == "process" and node["runs"][2]["fill"]["space"] == "RGB"
    assert node["runs"][2]["fill"]["values"] == [222.0, 51.0, 101.0]
    assert node["runs"][0]["fill"]["space"] == "CMYK"
    assert node["runs"][0]["leading"] == 16.0

    # frame: fixed baseline offset from bounds top to anchor baseline
    fb = node["frameBounds"]
    assert fb[0] == pytest.approx(120.0)  # y_top from AI top -120
    assert node["firstBaselineOffset"] == pytest.approx(15.0)  # (-120 - (-135))
    assert fb[3] == pytest.approx(500.0)  # right edge anchor for RTL
    assert fb[1] < fb[3] and fb[2] > fb[0]
    assert node["rotation"] == 0.0
    assert plan.plan["stats"]["textFrames"] == 1
    assert plan.plan["stats"]["characters"] == len(contents)
    assert plan.errors == []


def test_rtl_numeric_override_needs_numbers_and_does_not_touch_ltr_frames(make_doc):
    # RTL frame with only plain words: no override
    p = "مرحبا بالعالم"
    d1 = make_doc([layer([_text_item("T1", p, [_para(p, justification="RIGHT", paragraphDirection="RIGHT_TO_LEFT_DIRECTION")],
                                      [run(0, p)])])])
    n1 = PlanBuilder(d1).build().plan["document"]["layers"][0]["items"][0]
    assert "numericDirectionOverride" not in n1["paragraphs"][0]
    assert n1["runs"][0]["characterDirection"] == "DEFAULT_DIRECTION"

    # LTR frame containing a date: numeric override is not applied
    q = "Date 03-09-2026"
    runs = [run(0, "Date ", char_attrs()), run(5, "03", char_attrs(font="Arial-BoldMT")), run(7, "-", char_attrs()),
            run(8, "09", char_attrs(font="Arial-BoldMT")), run(10, "-", char_attrs()), run(11, "2026", char_attrs(font="Arial-BoldMT"))]
    d2 = make_doc([layer([_text_item("T2", q, [_para(q, justification="LEFT", paragraphDirection="LEFT_TO_RIGHT_DIRECTION")], runs)])])
    n2 = PlanBuilder(d2).build().plan["document"]["layers"][0]["items"][0]
    assert n2["storyDirection"] == "LEFT_TO_RIGHT_DIRECTION"
    assert n2["composer"] == STANDARD_COMPOSER
    assert "numericDirectionOverride" not in n2["paragraphs"][0]
    assert all(r["characterDirection"] == "DEFAULT_DIRECTION" for r in n2["runs"])


def test_rtl_numeric_override_handles_separator_only_runs_and_preserves_existing_dir(make_doc):
    # separator runs across separately formatted numeric groups
    contents = "01 / 02 / 2026"
    runs = [run(0, "01", char_attrs()), run(2, " / ", char_attrs()), run(5, "02", char_attrs()), run(7, " / ", char_attrs()), run(10, "2026", char_attrs())]
    doc = make_doc([layer([_text_item("T", contents, [_para(contents, justification="RIGHT", paragraphDirection="RIGHT_TO_LEFT_DIRECTION")], runs)])])
    node = PlanBuilder(doc).build().plan["document"]["layers"][0]["items"][0]
    assert [r.get("characterDirection") for r in node["runs"]] == ["LEFT_TO_RIGHT_DIRECTION"] * 5
    assert node["paragraphs"][0]["numericDirectionOverride"] is True
    # the plan builder does not mutate the source document's run attributes
    assert doc.layers[0].items[0].runs[0].attributes["dirOverride"] == "DEFAULT_DIRECTION"


def test_arabic_indic_digits_and_mixed_scripts_stay_live(make_doc):
    contents = "رقم الطلب ١٢٣٤٥ — 2026"
    runs = [run(0, "رقم الطلب ١٢٣٤٥ — 2026", char_attrs(font="F37ZagmaArabicTrial-Book", fontFamily="F37 Zagma Arabic Trial",
                                                       fontStyle="Book", size=11, digitSet="HINDI_DIGITS"))]
    doc = make_doc([layer([_text_item("T", contents, [_para(contents, justification="RIGHT", paragraphDirection="RIGHT_TO_LEFT_DIRECTION")], runs)])])
    node = PlanBuilder(doc).build().plan["document"]["layers"][0]["items"][0]
    assert node["contents"] == contents
    assert node["runs"][0]["text"] == contents
    assert node["runs"][0]["digitsType"] == "HINDI_DIGITS"
    assert node["runs"][0]["font"]["postscript"] == "F37ZagmaArabicTrial-Book"


def test_guessed_direction_and_centered_anchor(make_doc):
    contents = "نص عربي بدون اتجاه صريح"
    bounds = (50, -50, 250, -100)
    item = _text_item("T", contents, [_para(contents, justification="CENTER")], [run(0, contents)],
                      bounds=bounds, anchor=(300, -60), textType="point")
    item["paragraphs"][0]["attributes"]["paragraphDirection"] = None
    doc = make_doc([layer([item])])
    res = PlanBuilder(doc).build()
    node = res.plan["document"]["layers"][0]["items"][0]
    assert any(i.code == "TEXT_DIRECTION_GUESSED" for i in res.warnings)
    assert node["paragraphs"][0]["direction"] == "RIGHT_TO_LEFT_DIRECTION"
    assert node["paragraphs"][0]["justification"] == "CENTER_ALIGN"
    frame_w = 200.0
    slack_w = max(24.0, frame_w * 0.6 + 12.0)
    fb = node["frameBounds"]
    assert fb[1] == pytest.approx(300 - (frame_w + slack_w) / 2.0)
    assert fb[3] == pytest.approx(300 + (frame_w + slack_w) / 2.0)
    assert node["firstBaselineOffset"] == pytest.approx(10.0)


def test_left_aligned_text_anchor_and_area_text(make_doc):
    contents = "English left anchored"
    item = _text_item("T", contents, [_para(contents, justification="LEFT", paragraphDirection="LEFT_TO_RIGHT_DIRECTION")],
                      [run(0, contents)], bounds=(100, -180, 300, -200), anchor=(120, -190))
    area = _text_item("A", "Area text", [_para("Area text", justification="LEFT", paragraphDirection="LEFT_TO_RIGHT_DIRECTION")],
                      [run(0, "Area text")], bounds=(20, -240, 220, -300), anchor=None, text_type="area")
    doc = make_doc([layer([item, area])])
    res = PlanBuilder(doc).build()
    items = res.plan["document"]["layers"][0]["items"]
    t = next(i for i in items if i["id"] == "T")
    assert t["frameBounds"][1] == pytest.approx(120.0)
    assert t["frameBounds"][3] > 120.0
    assert t["firstBaselineOffset"] == pytest.approx(10.0)
    a = next(i for i in items if i["id"] == "A")
    assert a["textType"] == "area"
    assert a["firstBaselineOffset"] is None
    assert a["frameBounds"][:2] == pytest.approx([240.0, 20.0])
    assert a["frameBounds"][2:] == pytest.approx([300.0, 220.0])


def test_text_on_path_and_rotation_warnings(make_doc):
    contents = "على المسار"
    item = _text_item("P", contents, [_para(contents, justification="RIGHT", paragraphDirection="RIGHT_TO_LEFT_DIRECTION")],
                      [run(0, contents)], text_type="path", matrix=[0, 1, -1, 0, 0, 0])
    doc = make_doc([layer([item])])
    res = PlanBuilder(doc).build()
    codes = {i.code for i in res.warnings}
    assert "TEXT_ON_PATH" in codes and "TEXT_ROTATION_APPROXIMATED" in codes
    node = res.plan["document"]["layers"][0]["items"][0]
    assert node["textType"] == "path" and node["rotation"] == pytest.approx(90.0)
    assert node["contents"] == contents


# ============================================================================
# Paths / compound paths / groups / images
# ============================================================================
def test_path_geometry_colors_and_stroke(make_doc):
    item = _path_item(
        "P", filled=True, stroked=True,
        fill={"type": "cmyk", "values": [0, 100, 35, 0]},
        stroke={"type": "spot", "name": "AI2ID Spot Magenta", "tint": 80, "base": {"type": "cmyk", "values": [0, 100, 35, 0]}},
        strokeWeight=2.0, strokeCap="ROUNDENDCAP", strokeJoin="ROUNDENDJOIN", miterLimit=6.0, dashes=[4, 2],
        opacity=60, blendMode="MULTIPLY",
    )
    doc = make_doc([layer([item])])
    res = PlanBuilder(doc).build()
    node = res.plan["document"]["layers"][0]["items"][0]
    assert node["kind"] == "path" and node["closed"] is True
    p0, p1 = node["points"]
    assert p0["a"] == [10.0, 20.0] and p0["l"] == [5.0, 25.0] and p0["r"] == [15.0, 20.0]
    assert p1["a"] == [110.0, 70.0] and p1["l"] == [100.0, 60.0] and p1["r"] == [120.0, 80.0]
    assert node["fill"] == {"kind": "process", "space": "CMYK", "values": [0.0, 100.0, 35.0, 0.0], "id": "cmyk:0,100,35,0"}
    assert node["stroke"]["kind"] == "spot" and node["stroke"]["name"] == "AI2ID Spot Magenta" and node["stroke"]["tint"] == 80.0
    assert node["strokeWeight"] == 2.0
    assert node["strokeCap"] == "ROUND_END_CAP" and node["strokeJoin"] == "ROUND_END_JOIN" and node["miterLimit"] == 6.0
    assert node["dashes"] == [4.0, 2.0]
    assert node["opacity"] == 60.0 and node["blendMode"] == "MULTIPLY"
    assert res.errors == []


def test_unfilled_unstroked_path_and_rgb_gray_mapping(make_doc):
    item = _path_item("P", filled=True, stroked=False, fill={"type": "gray", "values": [25]}, stroke={"type": "cmyk", "values": [0, 0, 0, 100]})
    doc = make_doc([layer([item])], color_space="RGB")
    node = PlanBuilder(doc).build().plan["document"]["layers"][0]["items"][0]
    assert node["fill"]["space"] == "RGB" and node["fill"]["values"] == [63.75, 63.75, 63.75]
    assert node["fill"]["mappedFrom"] == "gray"
    assert node["stroke"]["kind"] == "none" and node["strokeWeight"] == 0.0


def test_compound_path_subpaths_and_evenodd_warning(make_doc):
    item = {
        "id": "C", "type": "compoundPath", "index": 0, "name": "", "bounds": [30, -322, 104, -396], "opacity": 100, "blendMode": "NORMAL",
        "subPaths": [
            {"index": 0, "closed": True, "evenodd": False, "points": [{"anchor": [30, -322], "left": [30, -300], "right": [60, -360]}]},
            {"index": 1, "closed": True, "evenodd": True, "points": [{"anchor": [44, -336], "left": [44, -330], "right": [60, -350]}]},
        ],
        "fill": {"type": "cmyk", "values": [70, 15, 20, 5]}, "stroke": {"type": "none"},
        "strokeWeight": 0, "filled": True, "stroked": False,
    }
    doc = make_doc([layer([item])])
    res = PlanBuilder(doc).build()
    node = res.plan["document"]["layers"][0]["items"][0]
    assert node["kind"] == "compoundPath" and len(node["subPaths"]) == 2
    assert node["subPaths"][0]["points"][0]["a"] == [30.0, 322.0]
    assert node["subPaths"][1]["points"][0]["r"] == [60.0, 350.0]
    assert res.plan["stats"]["compoundPaths"] == 1


def test_group_clipping_and_empty_group_is_reported(make_doc):
    inner = _path_item("P", bounds=(10, -20, 40, -50))
    nested = {"id": "G1", "type": "group", "index": 0, "bounds": [0, 0, 100, -100], "clipped": True, "opacity": 80, "blendMode": "NORMAL",
              "children": [inner, _path_item("P2", bounds=(15, -25, 45, -55))]}
    empty = {"id": "G2", "type": "group", "index": 1, "bounds": [0, 0, 1, -1], "clipped": False, "children": []}
    doc = make_doc([layer([nested, empty])])
    res = PlanBuilder(doc).build()
    items = res.plan["document"]["layers"][0]["items"]
    assert len(items) == 1
    g = items[0]
    assert g["kind"] == "group" and g["clipped"] is True and g["opacity"] == 80.0
    assert [c["id"] for c in g["children"]] == ["P", "P2"]
    codes = [i.code for i in res.warnings]
    assert "CLIPPING_MASK_APPROXIMATED" in codes
    assert "EMPTY_GROUP" in codes
    assert res.plan["stats"]["groups"] == 1


def test_unsupported_off_artboard_and_images(make_doc):
    unsupported = {"id": "U", "type": "plugin", "index": 0, "bounds": [10, -10, 60, -60], "illustratorType": "PluginItem"}
    outside = _path_item("OUT", bounds=(-3143, -199, -2369, -642))
    missing_img = _image_item("MISS", asset=None, assetError="export failed")
    good_img = _image_item("IMG", asset="Assets/ai2id_raster_0001.png", bounds=(20, -30, 220, -130), opacity=75, blendMode="SCREEN")
    doc = make_doc([layer([unsupported, outside, missing_img, good_img])])
    res = PlanBuilder(doc, image_root="C:/jobs/job1/package").build()
    items = res.plan["document"]["layers"][0]["items"]
    assert [i["id"] for i in items] == ["IMG"]
    img = items[0]
    assert img["kind"] == "image" and img["asset"] == "Assets/ai2id_raster_0001.png"
    assert img["assetPath"] == r"C:\jobs\job1\package\Assets\ai2id_raster_0001.png" or img["assetPath"] == "C:\\jobs\\job1\\package\\Assets\\ai2id_raster_0001.png"
    assert img["bounds"] == [30.0, 20.0, 130.0, 220.0]
    assert img["opacity"] == 75.0 and img["blendMode"] == "SCREEN"
    assert res.plan["stats"]["images"] == 1
    assert res.plan["stats"]["unsupported"] == 1
    assert res.plan["stats"]["offArtboard"] == 1
    assert res.plan["stats"]["missingAssets"] == 1
    codes = {i.code: i.severity for i in res.issues}
    assert codes["UNSUPPORTED_OBJECT"] == "warning"
    assert codes["OUTSIDE_ARTBOARD"] == "warning"
    assert codes["IMAGE_ASSET_UNAVAILABLE"] == "error"
    assert any(i.code == "IMAGE_ASSET_UNAVAILABLE" and i.item_id == "MISS" for i in res.errors)


def test_layers_and_layer_properties_preserved(make_doc):
    top = layer([_path_item("T", bounds=(10, -20, 40, -50))], name="Top", index=0)
    bottom = layer([_path_item("B", bounds=(20, -30, 50, -60))], name="Bottom", visible=False, locked=True, printable=False, index=1)
    doc = make_doc([top, bottom])
    plan = PlanBuilder(doc).build().plan
    ls = plan["document"]["layers"]
    assert [l["name"] for l in ls] == ["Top", "Bottom"]
    assert ls[0]["visible"] is True and ls[1]["visible"] is False and ls[1]["locked"] is True and ls[1]["printable"] is False
    assert [i["id"] for i in ls[0]["items"]] == ["T"]
    assert [i["id"] for i in ls[1]["items"]] == ["B"]
    assert plan["document"]["pageWidth"] == 600.0 and plan["document"]["pageHeight"] == 400.0
    assert plan["stats"]["layers"] == 2


def test_direction_is_right():
    assert direction_is_right("RIGHT_ALIGN", "Hello")
    assert direction_is_right("RIGHT_JUSTIFIED", "Hello")
    assert not direction_is_right("LEFT_ALIGN", "مرحبا")
    assert not direction_is_right("CENTER_ALIGN", "مرحبا")
    assert direction_is_right("FULLY_JUSTIFIED", "مرحبا")
    assert not direction_is_right("FULLY_JUSTIFIED", "Hello")
