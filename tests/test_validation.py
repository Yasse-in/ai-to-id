"""Unit tests for plan-vs-InDesign validation (pure Python, no COM)."""
from __future__ import annotations

from copy import deepcopy
from pathlib import Path

from core.validation import validate_conversion

CONTENT = "مرحباً 2026"


def _plan_fill():
    return {"kind": "process", "space": "CMYK", "values": [0.0, 0.0, 0.0, 100.0], "id": "cmyk:0,0,0,100"}


def _plan_run(start: int, text: str, *, font="ArialMT", size=12.0, fill=None, character_direction="DEFAULT_DIRECTION", digits="HINDI_DIGITS"):
    return {
        "start": start, "end": start + len(text) - 1, "text": text,
        "font": {"postscript": font, "family": "Arial", "style": "Regular"},
        "size": size, "leading": size * 1.2, "autoLeading": True, "tracking": 0.0, "kerningValue": None, "kerningMethod": "Metrics",
        "fill": fill or _plan_fill(), "stroke": {"kind": "none", "id": "none"}, "strokeWeight": 1.0,
        "underline": False, "strikeThru": False, "baselineShift": 0.0, "horizontalScale": 100.0, "verticalScale": 100.0,
        "characterRotation": 0.0, "capitalization": "NORMAL", "ligatures": True, "noBreak": False,
        "digitsType": digits, "characterDirection": character_direction, "truncated": False,
    }


def _verify_run(start: int, text: str, *, font="ArialMT", size=12.0, fill=None, character_direction="DEFAULT_DIRECTION", digits="HINDI_DIGITS"):
    return {
        "start": start, "end": start + len(text) - 1, "text": text,
        "attributes": {
            "font": font, "fontName": "Arial\tRegular", "size": size, "leading": size * 1.2, "tracking": 0,
            "kerning": None, "fill": fill or {"type": "cmyk", "values": [0, 0, 0, 100], "swatch": "AI2ID CMYK"},
            "fillTint": -1, "stroke": {"type": "none"}, "strokeWeight": 1, "strokeTint": -1,
            "baselineShift": 0, "horizontalScale": 100, "verticalScale": 100, "underline": False, "strikeThru": False,
            "noBreak": False, "ligatures": True, "capitalization": "NORMAL", "digitsType": digits,
            "characterDirection": character_direction, "characterRotation": 0,
        },
    }


def make_plan(*, contents=CONTENT, runs=None, images=False):
    runs = runs or [_plan_run(0, contents)]
    nodes = [{
        "kind": "text", "id": "T1", "textType": "point", "contents": contents,
        "frameBounds": [20.0, 10.0, 90.0, 410.0], "firstBaselineOffset": 15.0,
        "storyDirection": "RIGHT_TO_LEFT_DIRECTION", "composer": "Adobe World-Ready Paragraph Composer",
        "rotation": 0.0, "opacity": 100.0, "blendMode": "NORMAL",
        "paragraphs": [{
            "text": contents, "length": len(contents), "justification": "RIGHT_ALIGN",
            "direction": "RIGHT_TO_LEFT_DIRECTION", "composer": "Adobe World-Ready Paragraph Composer",
            "firstLineIndent": 0.0, "leftIndent": 0.0, "rightIndent": 0.0, "spaceBefore": 0.0, "spaceAfter": 0.0,
            "hyphenation": False, "autoLeading": 120.0,
        }],
        "runs": runs,
    }]
    if images:
        nodes.append({
            "kind": "image", "id": "IMG1", "bounds": [200.0, 20.0, 300.0, 220.0],
            "asset": "Assets/img.png", "assetPath": "/pkg/Assets/img.png",
            "opacity": 100.0, "blendMode": "NORMAL", "embedded": True, "pixelWidth": 400.0, "pixelHeight": 200.0,
        })
    return {
        "schemaVersion": "1.0",
        "document": {"pageWidth": 400.0, "pageHeight": 600.0, "sourceColorSpace": "CMYK", "title": "t.ai",
                     "layers": [{"name": "Layer 1", "visible": True, "locked": False, "printable": True, "opacity": 100.0, "items": nodes}]},
        "stats": {},
        "warnings": [], "errors": [],
    }


def make_import(*, contents=CONTENT, images=False):
    return {
        "ok": True,
        "counts": {
            "textFrames": 1, "polygons": 0, "graphicLines": 0, "groups": 0,
            "rectangles": 1 if images else 0, "images": 1 if images else 0, "compoundPaths": 0,
            "allPageItems": 3 if images else 1, "docTextFrames": 1,
        },
        "textFrames": [], "fontsResolved": [], "missingFonts": [], "warnings": [], "errors": [],
    }


def make_verify(*, contents=CONTENT, text_runs=None, images=False, paragraphs=None, links=None):
    runs = text_runs or [_verify_run(0, contents)]
    paras = paragraphs or [{
        "text": contents, "direction": "RIGHT_TO_LEFT_DIRECTION", "justification": "RIGHT_ALIGN",
        "composer": "Adobe World-Ready Paragraph Composer", "pointSize": 12.0, "leading": 14.4,
        "autoLeading": 120.0, "leftIndent": 0.0, "rightIndent": 0.0, "firstLineIndent": 0.0,
        "spaceBefore": 0.0, "spaceAfter": 0.0, "hyphenation": False,
    }]
    tf = {
        "label": "T1", "contents": contents, "storyContents": contents, "characters": len(contents),
        "overflows": False, "storyDirection": "RIGHT_TO_LEFT_DIRECTION",
        "geometricBounds": [20.0, 10.0, 90.0, 410.0], "firstLineBaseline": 35.0,
        "paragraphs": paras, "runs": runs,
        "frame": {"firstBaselineOffset": "FIXED_HEIGHT", "minimumFirstBaselineOffset": 15.0, "autoSizingType": "OFF"},
    }
    stats = {"TextFrame": 1, "total": 1}
    if images:
        stats = {"TextFrame": 1, "Rectangle": 1, "Image": 1, "total": 3}
        links = links if links is not None else []
    return {
        "ok": True,
        "document": {"pageWidth": 400.0, "pageHeight": 600.0, "facingPages": False, "pages": 1},
        "layers": [{"name": "Layer 1", "visible": True, "locked": False, "printable": True, "opacity": 100.0}],
        "links": links or [],
        "documentFonts": [{"name": "Arial\tRegular", "status": "INSTALLED"}],
        "textFrames": [tf],
        "stats": stats,
        "preview": None, "warnings": [], "errors": [],
    }


def _codes(result, severity=None):
    return [i.code for i in result.issues if severity is None or i.severity == severity]


def test_clean_conversion_has_no_issues_and_all_metrics_true():
    r = validate_conversion(make_plan(), make_import(), make_verify(), package_dir="/pkg")
    assert r.ok and r.issues == []
    m = r.metrics
    assert m["allTextExact"] is True and m["allFormattingExact"] is True
    assert m["textFramesPlanned"] == m["textFramesVerified"] == m["textFramesContentExact"] == m["textFramesStyledExact"] == 1
    assert m["charactersPlanned"] == m["charactersVerified"] == m["charactersMatched"] == len(CONTENT)
    assert m["styleMismatchCharacters"] == 0 and m["overflows"] == []
    assert m["maxBaselineDriftPt"] == 0.0 and m["maxFrameGeometryDriftPt"] == 0.0


def test_numeric_runs_direction_and_digit_set_are_compared():
    contents = "03-09-2026"
    plan_runs = [
        _plan_run(0, "03", font="Arial-BoldMT", character_direction="LEFT_TO_RIGHT_DIRECTION", digits="ARABIC_DIGITS"),
        _plan_run(2, "-", character_direction="LEFT_TO_RIGHT_DIRECTION", digits="ARABIC_DIGITS"),
        _plan_run(3, "09", font="Arial-BoldMT", character_direction="LEFT_TO_RIGHT_DIRECTION", digits="ARABIC_DIGITS"),
        _plan_run(5, "-", character_direction="LEFT_TO_RIGHT_DIRECTION", digits="ARABIC_DIGITS"),
        _plan_run(6, "2026", font="Arial-BoldMT", character_direction="LEFT_TO_RIGHT_DIRECTION", digits="ARABIC_DIGITS"),
    ]
    ver_runs = [
        _verify_run(0, "03", font="Arial-BoldMT", character_direction="LEFT_TO_RIGHT_DIRECTION", digits="ARABIC_DIGITS"),
        _verify_run(2, "-", character_direction="LEFT_TO_RIGHT_DIRECTION", digits="ARABIC_DIGITS"),
        _verify_run(3, "09", font="Arial-BoldMT", character_direction="LEFT_TO_RIGHT_DIRECTION", digits="ARABIC_DIGITS"),
        _verify_run(5, "-", character_direction="LEFT_TO_RIGHT_DIRECTION", digits="ARABIC_DIGITS"),
        _verify_run(6, "2026", font="Arial-BoldMT", character_direction="LEFT_TO_RIGHT_DIRECTION", digits="ARABIC_DIGITS"),
    ]
    r = validate_conversion(make_plan(contents=contents, runs=plan_runs), make_import(contents=contents), make_verify(contents=contents, text_runs=ver_runs))
    assert r.ok and r.issues == []
    # wrong character direction is an error
    bad_runs = deepcopy(ver_runs)
    bad_runs[1]["attributes"]["characterDirection"] = "DEFAULT_DIRECTION"
    r2 = validate_conversion(make_plan(contents=contents, runs=plan_runs), make_import(contents=contents), make_verify(contents=contents, text_runs=bad_runs))
    assert "TEXT_RUN_CHARACTERDIRECTION_MISMATCH" in _codes(r2, "error")
    # wrong digit set is a warning only
    bad_digits = deepcopy(ver_runs)
    bad_digits[0]["attributes"]["digitsType"] = "FULL_FARSI_DIGITS"
    r3 = validate_conversion(make_plan(contents=contents, runs=plan_runs), make_import(contents=contents), make_verify(contents=contents, text_runs=bad_digits))
    assert r3.ok and "TEXT_RUN_DIGITSTYPE_MISMATCH" in _codes(r3, "warning")


def test_multiline_paragraph_contents_with_in_design_trailing_cr_matches():
    contents = "الفقرة الأولى\rالفقرة الثانية"
    plan = make_plan(contents=contents)
    plan["document"]["layers"][0]["items"][0]["paragraphs"] = [
        {"text": "الفقرة الأولى", "direction": "RIGHT_TO_LEFT_DIRECTION", "justification": "RIGHT_ALIGN", "composer": "Adobe World-Ready Paragraph Composer"},
        {"text": "الفقرة الثانية", "direction": "RIGHT_TO_LEFT_DIRECTION", "justification": "RIGHT_ALIGN", "composer": "Adobe World-Ready Paragraph Composer"},
    ]
    verify = make_verify(contents=contents)
    verify["textFrames"][0]["paragraphs"] = [
        {"text": "الفقرة الأولى\r", "direction": "RIGHT_TO_LEFT_DIRECTION", "justification": "RIGHT_ALIGN", "composer": "Adobe World-Ready Paragraph Composer"},
        {"text": "الفقرة الثانية", "direction": "RIGHT_TO_LEFT_DIRECTION", "justification": "RIGHT_ALIGN", "composer": "Adobe World-Ready Paragraph Composer"},
    ]
    r = validate_conversion(plan, make_import(contents=contents), verify)
    assert r.ok and r.issues == [] and r.metrics["paragraphMismatches"] == 0
    # a real text difference is still an error
    verify["textFrames"][0]["paragraphs"][1]["text"] = "الفقرة الثالثة"
    r2 = validate_conversion(plan, make_import(contents=contents), verify)
    assert "TEXT_PARAGRAPH_TEXT_MISMATCH" in _codes(r2, "error")


def test_text_content_story_and_length_mismatches_are_errors():
    plan = make_plan()
    verify = make_verify()
    verify["textFrames"][0]["contents"] = "مرحباً 2025"
    verify["textFrames"][0]["storyContents"] = "مرحباً 2025"
    verify["textFrames"][0]["characters"] = 10
    verify["textFrames"][0]["runs"] = [_verify_run(0, "مرحباً 202")]
    verify["textFrames"][0]["paragraphs"][0]["text"] = "مرحباً 2025"
    r = validate_conversion(plan, make_import(), verify)
    codes = _codes(r, "error")
    assert "TEXT_CONTENT_MISMATCH" in codes
    assert "TEXT_STORY_MISMATCH" in codes
    # characters reported by InDesign differ from source length
    assert "TEXT_LENGTH_MISMATCH" in codes
    assert r.metrics["allTextExact"] is False and r.metrics["textFramesContentExact"] == 0
    assert any("at character 10" in i.message for i in r.issues if i.code == "TEXT_CONTENT_MISMATCH")


def test_missing_frame_and_unexpected_frame():
    plan = make_plan()
    verify = make_verify()
    verify["textFrames"] = []
    verify["stats"] = {"total": 0}
    r = validate_conversion(plan, make_import(), verify)
    assert "TEXT_FRAME_MISSING" in _codes(r, "error")
    assert "ITEM_COUNT_MISMATCH" in _codes(r, "error")
    assert r.metrics["textFramesMissing"] == 1 and r.metrics["allTextExact"] is False


def test_overset_rtl_direction_and_story_errors():
    plan = make_plan()
    verify = make_verify()
    verify["textFrames"][0]["overflows"] = True
    verify["textFrames"][0]["storyDirection"] = "LEFT_TO_RIGHT_DIRECTION"
    verify["textFrames"][0]["paragraphs"][0]["direction"] = "LEFT_TO_RIGHT_DIRECTION"
    verify["textFrames"][0]["paragraphs"][0]["justification"] = "LEFT_ALIGN"
    r = validate_conversion(plan, make_import(), verify)
    codes = _codes(r, "error")
    assert "TEXT_OVERSET" in codes
    assert "TEXT_STORY_DIRECTION_MISMATCH" in codes
    assert "TEXT_PARAGRAPH_DIRECTION_MISMATCH" in codes
    assert "TEXT_PARAGRAPH_JUSTIFICATION_MISMATCH" in codes
    assert r.metrics["overflows"] == ["T1"]
    assert r.metrics["paragraphMismatches"] >= 2


def test_font_mismatch_is_error_but_documented_missing_font_substitution_is_warning():
    plan = make_plan(runs=[_plan_run(0, CONTENT, font="FancyArabic-Book")], contents=CONTENT)
    verify = make_verify(text_runs=[_verify_run(0, CONTENT, font="ArialMT")], contents=CONTENT)
    r = validate_conversion(plan, make_import(), verify)
    assert "TEXT_RUN_FONT_MISMATCH" in _codes(r, "error")
    assert "TEXT_FONT_SUBSTITUTED" not in _codes(r)
    assert r.metrics["charactersMatched"] == 0
    # Same situation, but import reports the font as missing (substitution documented)
    imp = make_import()
    imp["missingFonts"] = [{"postscript": "FancyArabic-Book", "family": "Fancy Arabic", "style": "Book"}]
    r2 = validate_conversion(plan, imp, verify)
    assert r2.ok and not _codes(r2, "error")
    assert "TEXT_FONT_SUBSTITUTED" in _codes(r2, "warning")
    assert r2.metrics["allFormattingExact"] is False
    # Resolved by family/style to a different PostScript name is also documented substitution
    imp2 = make_import()
    imp2["fontsResolved"] = [{"requested": {"postscript": "FancyArabic-Book"}, "resolved": "Fancy\tBook", "resolvedPostscript": "FancyArabic-Regular", "matchedBy": "family"}]
    r3 = validate_conversion(plan, imp2, verify)
    assert r3.ok and "TEXT_FONT_SUBSTITUTED" in _codes(r3, "warning")


def test_fill_size_and_cosmetic_differences():
    plan = make_plan()
    # fill changed to RGB -> error
    ver_runs = [_verify_run(0, CONTENT, fill={"type": "rgb", "values": [255, 0, 0]})]
    r = validate_conversion(plan, make_import(), make_verify(text_runs=ver_runs))
    assert "TEXT_RUN_FILL_MISMATCH" in _codes(r, "error")
    assert r.metrics["allFormattingExact"] is False
    # size changed beyond tolerance -> error
    ver_runs = [_verify_run(0, CONTENT, size=18.0)]
    r2 = validate_conversion(plan, make_import(), make_verify(text_runs=ver_runs))
    assert "TEXT_RUN_SIZE_MISMATCH" in _codes(r2, "error")
    # small floating noise within tolerance -> clean
    ver_runs = [_verify_run(0, CONTENT, size=12.03)]
    r3 = validate_conversion(plan, make_import(), make_verify(text_runs=ver_runs))
    assert r3.ok and r3.issues == []
    # tracking difference is cosmetic -> warning only
    plan_runs = deepcopy(plan["document"]["layers"][0]["items"][0]["runs"])
    plan_runs[0]["tracking"] = 50.0
    ver_runs = [deepcopy(_verify_run(0, CONTENT))]
    ver_runs[0]["attributes"]["tracking"] = 0
    r4 = validate_conversion(make_plan(runs=plan_runs), make_import(), make_verify(text_runs=ver_runs))
    assert r4.ok and "TEXT_RUN_TRACKING_MISMATCH" in _codes(r4, "warning")


def test_run_coverage_gap_is_error():
    plan_runs = [_plan_run(0, "مرحباً "), _plan_run(7, "2026")]
    verify_runs = [_verify_run(0, "مرحباً ")]  # missing the second half of the frame
    r = validate_conversion(make_plan(runs=plan_runs), make_import(), make_verify(text_runs=verify_runs))
    assert "TEXT_RUN_COVERAGE" in _codes(r, "error")


def test_document_geometry_layers_and_counts():
    plan = make_plan()
    verify = make_verify()
    verify["document"]["pageWidth"] = 500.0
    verify["document"]["pageHeight"] = 700.0
    verify["document"]["facingPages"] = True
    verify["layers"] = [{"name": "Other", "visible": False}]
    verify["stats"] = {"TextFrame": 2, "Polygon": 1, "total": 3}
    r = validate_conversion(plan, make_import(), verify)
    codes = _codes(r, "error")
    assert "PAGE_SIZE_MISMATCH" in codes
    assert "LAYER_MISMATCH" in codes
    assert "ITEM_COUNT_MISMATCH" in codes
    assert "PAGE_ITEM_TOTAL_MISMATCH" in codes
    assert "FACING_PAGES_ENABLED" in _codes(r, "warning")


def test_layer_visibility_mismatch_is_warning():
    plan = make_plan()
    verify = make_verify()
    verify["layers"][0]["visible"] = False
    r = validate_conversion(plan, make_import(), verify)
    assert r.ok and "LAYER_VISIBILITY_MISMATCH" in _codes(r, "warning")


def test_baseline_and_frame_geometry_drift_warnings():
    plan = make_plan()
    verify = make_verify()
    verify["textFrames"][0]["firstLineBaseline"] = 37.5  # expected 35.0
    verify["textFrames"][0]["geometricBounds"] = [21.5, 10.0, 90.0, 410.0]
    r = validate_conversion(plan, make_import(), verify)
    assert r.ok
    assert "TEXT_BASELINE_DRIFT" in _codes(r, "warning")
    assert "TEXT_FRAME_GEOMETRY_DRIFT" in _codes(r, "warning")
    assert r.metrics["maxBaselineDriftPt"] == 2.5
    assert r.metrics["maxFrameGeometryDriftPt"] == 1.5


def test_font_not_installed_in_document_fonts_is_warning():
    verify = make_verify()
    verify["documentFonts"] = [{"name": "Arial\tRegular", "status": "NOT_AVAILABLE"}]
    r = validate_conversion(make_plan(), make_import(), verify)
    assert r.ok and "DOCUMENT_FONT_NOT_INSTALLED" in _codes(r, "warning")


def test_images_and_links_validation(tmp_path):
    pkg = tmp_path / "pkg"
    (pkg / "Assets").mkdir(parents=True)
    img = pkg / "Assets" / "img.png"
    img.write_bytes(b"PNG")
    plan = make_plan(images=True)
    imp = make_import(images=True)
    links_ok = [{"name": "img.png", "filePath": str(img), "status": "NORMAL", "linkType": "Portable Network Graphics (PNG)"}]
    r = validate_conversion(plan, imp, make_verify(images=True, links=links_ok), package_dir=pkg)
    assert r.ok and r.issues == []
    assert r.metrics["imagesPlanned"] == 1 and r.metrics["linksVerified"] == 1
    assert r.metrics["linkStatuses"] == ["NORMAL"]

    # no links reported -> count mismatch
    r2 = validate_conversion(plan, imp, make_verify(images=True, links=[]), package_dir=pkg)
    assert "IMAGE_LINK_COUNT_MISMATCH" in _codes(r2, "error")

    # link outside the package folder
    outside = tmp_path / "elsewhere.png"
    outside.write_bytes(b"x")
    r3 = validate_conversion(plan, imp, make_verify(images=True, links=[{"name": "x.png", "filePath": str(outside), "status": "NORMAL"}]), package_dir=pkg)
    assert "LINK_OUTSIDE_PACKAGE" in _codes(r3, "error")

    # missing file, bad status, empty path
    missing = pkg / "Assets" / "gone.png"
    r4 = validate_conversion(plan, imp, make_verify(images=True, links=[{"name": "gone.png", "filePath": str(missing), "status": "LINK_OUTDATED"}]), package_dir=pkg)
    codes = _codes(r4, "error")
    assert "LINK_FILE_MISSING" in codes and "LINK_NOT_NORMAL" in codes
    r5 = validate_conversion(plan, imp, make_verify(images=True, links=[{"name": "x", "filePath": "", "status": "NORMAL"}]), package_dir=pkg)
    assert "LINK_PATH_MISSING" in _codes(r5, "error")


def test_invalid_inputs_are_reported():
    assert "PLAN_INVALID" in _codes(validate_conversion({}, {}, {}), "error")
    assert "VERIFICATION_MISSING" in _codes(validate_conversion(make_plan(), make_import(), None), "error")
    bad_verify = make_verify()
    bad_verify["ok"] = False
    assert "VERIFICATION_MISSING" in _codes(validate_conversion(make_plan(), make_import(), bad_verify), "error")
