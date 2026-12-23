"""Real-world regression: convert the production Arabic reference .ai and
verify live text, RTL paragraphs, runs, baselines, reports and no-overwrite.

Requires the installed Adobe Illustrator + InDesign COM applications.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from conversion.pipeline import ConversionOptions, convert_ai_to_indd

ROOT = Path(__file__).resolve().parent.parent
REFERENCE = ROOT / "workspace" / "inspect" / "AI_reference_source.ai"

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(not REFERENCE.is_file(), reason="real-world AI_reference_source.ai is not present in workspace/inspect"),
]

EXPECTED_TEXTS = {
    "L0-0-2": "صحيفة الساحات العربية",
    "L0-0-6": "أمانة منطقة القصيم تواصل تنفيذ أعمال العناية بالمقابر بمحافظة الشماسية",
    "L0-0-7": "03-09-2026",
    "L0-0-8": "تـاريـخ النشـر",
    "L0-2": "امسـح الـ QR لمشـاهدة الخبـــر",
    "L0-5": "12",
    "L0-6": "جائـزة الأداء المتميز في أمانة منطقة القصيم - بلدية محافظة الشماسية",
    "L0-7": "الصحــف الأخبــاريــة",
}


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _flatten(items):
    for it in items:
        yield it
        if it.get("kind") == "group":
            yield from _flatten(it.get("children") or [])


@pytest.fixture(scope="module")
def reference_run(tmp_path_factory):
    if not REFERENCE.is_file():
        pytest.skip("reference .ai missing")
    base = tmp_path_factory.mktemp("ref_run")
    dest = base / "dest"
    ws = base / "ws"
    before = _sha(REFERENCE)
    res = convert_ai_to_indd(
        ConversionOptions(source_path=str(REFERENCE), output_dir=str(dest), workspace_root=str(ws), export_preview=True)
    )
    return {"res": res, "dest": dest, "ws": ws, "base": base, "sha_before": before, "sha_after": _sha(REFERENCE)}


def test_reference_converts_to_clean_success_with_published_package(reference_run):
    res = reference_run["res"]
    dest = reference_run["dest"]
    assert res.status == "SUCCESS", [(i.severity, i.code, i.message) for i in res.issues]
    assert res.issues == [] and res.errors == [] and res.warnings == []
    assert res.published is True
    out = Path(res.output_path)
    assert out == dest.resolve() / "AI_reference_source.indd"
    assert out.is_file() and out.stat().st_size > 0
    assert (dest / "AI_reference_source_report.json").is_file()
    assert (dest / "AI_reference_source_report.md").is_file()
    assert (dest / "AI_reference_source_preview.png").is_file()
    assert Path(res.report_json) == (dest.resolve() / "AI_reference_source_report.json")
    assert Path(res.package_dir).is_dir() and (Path(res.package_dir) / "Assets").is_dir()
    # source file never modified
    assert reference_run["sha_before"] == reference_run["sha_after"]
    assert res.report["source"]["untouched"] is True
    assert res.report["source"]["sha256Before"] == reference_run["sha_before"]
    assert res.report["source"]["sha256After"] == reference_run["sha_before"]


def test_reference_machine_and_human_reports_are_complete(reference_run):
    res = reference_run["res"]
    report = json.loads(Path(res.report_json).read_text(encoding="utf-8"))
    assert report["status"] == "SUCCESS"
    assert report["issueCounts"] == {"errors": 0, "warnings": 0, "info": 0}
    assert report["source"]["name"] == "AI_reference_source.ai"
    assert report["options"]["sourcePath"].endswith("AI_reference_source.ai")
    assert report["environment"]["illustrator"] and report["environment"]["indesign"]
    assert [p["name"] for p in report["phases"]] == ["preflight", "extract", "plan", "import", "verify", "validate", "publish"]
    assert all(p["status"] == "ok" for p in report["phases"])
    summary = report["summary"]
    assert summary["textFramesPlanned"] == summary["textFramesVerified"] == 8
    assert summary["charactersPlanned"] == summary["charactersVerified"] == summary["charactersMatched"] == 235
    assert summary["allTextExact"] is True and summary["allFormattingExact"] is True
    assert summary["overflows"] == []
    assert summary["imagesPlanned"] == 0 and summary["linksVerified"] == 0
    assert summary["missingFonts"] == []
    assert summary["maxBaselineDriftPt"] <= 0.75 and summary["maxFrameGeometryDriftPt"] <= 1.0
    assert summary["verificationPerformed"] is True
    assert summary["planStats"]["unsupported"] == 0
    md = Path(res.report_markdown).read_text(encoding="utf-8")
    assert "`SUCCESS`" in md and "AI_reference_source.indd" in md
    assert "Source file never modified: **yes**" in md
    assert "All text content exact | yes" in md
    assert "All formatting exact | yes" in md
    assert "No warnings or errors were reported." in md


def test_reference_indesign_readback_text_rtl_runs_and_baselines(reference_run):
    res = reference_run["res"]
    job = Path(res.workspace_dir)
    verify = json.loads((job / "verify_result.json").read_text(encoding="utf-8"))
    plan = json.loads((job / "import_plan.json").read_text(encoding="utf-8"))
    assert verify["ok"] is True
    assert verify["stats"] == {"Group": 2, "Polygon": 21, "TextFrame": 8, "GraphicLine": 4, "total": 35}
    frames = {tf["label"]: tf for tf in verify["textFrames"]}
    assert set(frames) == set(EXPECTED_TEXTS)
    for label, expected in EXPECTED_TEXTS.items():
        tf = frames[label]
        # exact code points: diacritics, tatweel, spaces and mixed Latin kept
        assert tf["contents"] == expected
        assert tf["storyContents"] == expected
        assert tf["characters"] == len(expected)
        assert tf["overflows"] is False
        assert tf["storyDirection"] == "RIGHT_TO_LEFT_DIRECTION"
        assert tf["paragraphs"], label
        for para in tf["paragraphs"]:
            assert para["direction"] == "RIGHT_TO_LEFT_DIRECTION", (label, para)
            assert "World-Ready" in para["composer"], (label, para["composer"])
            assert para["hyphenation"] is False
        assert tf["runs"], label
        assert "".join(r["text"] for r in tf["runs"]) == expected

    # plan nodes: fixed baseline offset matches actual firstLineBaseline of every frame
    plan_nodes = [n for layer in plan["document"]["layers"] for n in _flatten(layer["items"]) if n.get("kind") == "text"]
    assert len(plan_nodes) == 8
    for node in plan_nodes:
        tf = frames[node["id"]]
        # frame geometry matches the plan (area frames are placed by bounds only)
        assert max(abs(float(a) - float(b)) for a, b in zip(node["frameBounds"], tf["geometricBounds"])) < 1.0, node["id"]
        if node.get("firstBaselineOffset") is None:
            # area text (L0-0-6 in the real file) is not point text: it has no anchor/FBO
            assert node["textType"] == "area", node["id"]
            continue
        expected_baseline = node["frameBounds"][0] + node["firstBaselineOffset"]
        assert abs(tf["firstLineBaseline"] - expected_baseline) < 0.05, node["id"]
        assert tf["frame"]["firstBaselineOffset"] == "FIXED_HEIGHT"
        # per-character run formatting is present for every character
        assert tf["runs"] and sum(r["end"] - r["start"] + 1 for r in tf["runs"]) == len(tf["contents"])
        for r in node["runs"]:
            for ci in range(r["start"], r["end"] + 1):
                assert ci < tf["characters"]

    # the date: 5 separately formatted runs, all LTR-overridden with ARABIC_DIGITS
    date = frames["L0-0-7"]
    assert [(r["text"], r["attributes"]["font"], r["attributes"]["digitsType"], r["attributes"]["characterDirection"]) for r in date["runs"]] == [
        ("03", "F37ZagmaArabicTrial-Bold", "ARABIC_DIGITS", "LEFT_TO_RIGHT_DIRECTION"),
        ("-", "AdobeArabic-Regular", "ARABIC_DIGITS", "LEFT_TO_RIGHT_DIRECTION"),
        ("09", "F37ZagmaArabicTrial-Bold", "ARABIC_DIGITS", "LEFT_TO_RIGHT_DIRECTION"),
        ("-", "AdobeArabic-Regular", "ARABIC_DIGITS", "LEFT_TO_RIGHT_DIRECTION"),
        ("2026", "F37ZagmaArabicTrial-Bold", "ARABIC_DIGITS", "LEFT_TO_RIGHT_DIRECTION"),
    ]
    # other Arabic frames keep their source digit set and default character direction
    assert frames["L0-2"]["runs"][0]["attributes"]["digitsType"] == "HINDI_DIGITS"
    assert frames["L0-2"]["runs"][0]["attributes"]["characterDirection"] == "DEFAULT_DIRECTION"
    # tatweel-heavy frames read back exactly
    assert frames["L0-0-8"]["contents"] == "تـاريـخ النشـر"
    assert frames["L0-2"]["contents"] == "امسـح الـ QR لمشـاهدة الخبـــر"
    assert frames["L0-7"]["contents"] == "الصحــف الأخبــاريــة"
    assert "جائـزة" in frames["L0-6"]["contents"]
    assert len(frames["L0-6"]["runs"]) == 4


def test_reference_existing_destination_is_never_overwritten(reference_run):
    res = reference_run["res"]
    dest = reference_run["dest"]
    before = _sha(Path(res.output_path))
    again = convert_ai_to_indd(
        ConversionOptions(source_path=str(REFERENCE), output_dir=str(dest), workspace_root=str(reference_run["ws"]))
    )
    assert again.status == "FAILED"
    assert [i.code for i in again.errors] == ["OUTPUT_EXISTS"]
    assert again.output_path is None and again.published is False
    assert _sha(Path(res.output_path)) == before  # original deliverable untouched
    # a failure report still exists in a fresh workspace job, separate from the delivered one
    assert Path(again.workspace_dir) != Path(res.workspace_dir)
    rep = json.loads(Path(again.report_json).read_text(encoding="utf-8"))
    assert rep["status"] == "FAILED" and rep["issueCounts"]["errors"] == 1
    assert reference_run["sha_before"] == _sha(REFERENCE)
