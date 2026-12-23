"""End-to-end conversion of the generated sample fixture (live Arabic/mixed
text, raster asset, gradient, spot colour, compound path, dashed stroke) and
portable link checks. Requires installed Adobe Illustrator + InDesign.
"""
from __future__ import annotations

import hashlib
import json
import shutil
from pathlib import Path

import pytest

from adapters.id_adapter import verify_indd
from conversion.analysis import analyze_ai
from conversion.pipeline import ConversionOptions, convert_ai_to_indd

ROOT = Path(__file__).resolve().parent.parent
SAMPLE = ROOT / "tests" / "fixtures" / "sample_mixed.ai"

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(not SAMPLE.is_file(), reason="sample fixture tests/fixtures/sample_mixed.ai is missing"),
]

EXPECTED_CONTENTS = {
    "ai-to-id — Editable text sample",
    "03-09-2026",
    "مرحباً بك في ai-to-id 2026\rالإصدار 2.0 — 03-09-2026",
    "تحويل ملفات إليستريتور إلى إن ديزاين",
    "مرحباً بك في ai-to-id",
}


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.fixture(scope="module")
def sample_run(tmp_path_factory):
    if not SAMPLE.is_file():
        pytest.skip("sample fixture missing")
    base = tmp_path_factory.mktemp("sample_run")
    dest = base / "dest"
    ws = base / "ws"
    before = _sha(SAMPLE)
    res = convert_ai_to_indd(
        ConversionOptions(source_path=str(SAMPLE), output_dir=str(dest), workspace_root=str(ws), export_preview=True)
    )
    return {"res": res, "dest": dest, "ws": ws, "base": base, "sha_before": before, "sha_after": _sha(SAMPLE)}


def test_sample_converts_cleanly_with_assets_links_and_reports(sample_run):
    res = sample_run["res"]
    dest = sample_run["dest"]
    assert res.status == "SUCCESS", [(i.severity, i.code, i.message) for i in res.issues]
    assert res.issues == []
    assert res.published is True
    assert sample_run["sha_before"] == sample_run["sha_after"]

    report = json.loads(Path(res.report_json).read_text(encoding="utf-8"))
    summary = report["summary"]
    assert summary["textFramesPlanned"] == summary["textFramesVerified"] == 5
    assert summary["charactersPlanned"] == summary["charactersVerified"] == summary["charactersMatched"] == 149
    assert summary["allTextExact"] is True and summary["allFormattingExact"] is True
    assert summary["overflows"] == []
    assert summary["imagesPlanned"] == 1 and summary["linksVerified"] == 1
    assert summary["linkStatuses"] == ["NORMAL"]
    assert summary["itemCounts"] == {"TextFrame": 5, "Polygon": 4, "Rectangle": 1, "Image": 1, "total": 11}
    assert summary["planStats"]["images"] == 1 and summary["planStats"]["compoundPaths"] == 1
    assert summary["planStats"]["unsupported"] == 0 and summary["planStats"]["offArtboard"] == 0
    assert summary["missingFonts"] == []
    assert {f["resolvedPostscript"] for f in summary["fontsResolved"]} == {"ArialMT", "Arial-BoldMT"}
    assert summary["verificationPerformed"] is True

    # package and published copies
    out = Path(res.output_path)
    assert out == dest.resolve() / "sample_mixed.indd" and out.is_file()
    assert (dest / "sample_mixed_preview.png").is_file()
    pkg_assets = sorted((Path(res.package_dir) / "Assets").glob("*.png"))
    dest_assets = sorted((dest / "Assets").glob("*.png"))
    assert len(pkg_assets) == 1 and len(dest_assets) == 1
    assert dest_assets[0].name == pkg_assets[0].name
    assert dest_assets[0].name.startswith("ai-to-id_") and dest_assets[0].read_bytes() == pkg_assets[0].read_bytes()
    assert dest_assets[0].stat().st_size > 1000
    assets = report["output"]["assets"]
    assert len(assets) == 1 and assets[0]["relativePath"] == f"Assets/{dest_assets[0].name}"

    # links reported by InDesign verification resolve inside the workspace package
    links = summary["links"]
    assert len(links) == 1
    assert links[0]["status"] == "NORMAL"
    link_path = Path(links[0]["filePath"]).resolve()
    assert link_path.is_file()
    assert link_path.is_relative_to((Path(res.package_dir) / "Assets").resolve())
    assert links[0]["linkType"].startswith("Portable Network Graphics")

    # verify data: every live frame is present and texts match exactly
    job = Path(res.workspace_dir)
    verify = json.loads((job / "verify_result.json").read_text(encoding="utf-8"))
    assert verify["ok"] is True
    assert {tf["contents"] for tf in verify["textFrames"]} == EXPECTED_CONTENTS
    assert all(tf["overflows"] is False for tf in verify["textFrames"])
    by_text = {tf["contents"]: tf for tf in verify["textFrames"]}
    for tf in verify["textFrames"]:
        # The generated fixture is authored in a default LTR Illustrator text
        # engine (right-aligned Arabic). The converter must respect that source
        # direction instead of guessing, and still apply the World-Ready composer
        # to Arabic-script frames.
        if tf["contents"] == "ai-to-id — Editable text sample":
            assert tf["storyDirection"] == "LEFT_TO_RIGHT_DIRECTION"
            for para in tf["paragraphs"]:
                assert para["direction"] == "LEFT_TO_RIGHT_DIRECTION"
                assert para["justification"] == "LEFT_ALIGN"
                assert para["composer"] == "Adobe Paragraph Composer"
        else:
            assert tf["storyDirection"] == "LEFT_TO_RIGHT_DIRECTION", tf["contents"]
            for para in tf["paragraphs"]:
                assert para["direction"] == "LEFT_TO_RIGHT_DIRECTION"
                assert para["justification"] == "RIGHT_ALIGN"
                if tf["contents"] != "03-09-2026":  # the digit-only date frame has no Arabic script
                    assert "World-Ready" in para["composer"]
    # multi-paragraph RTL-script frame: mixed fonts/sizes/colors kept as live runs
    mixed = by_text["مرحباً بك في ai-to-id 2026\rالإصدار 2.0 — 03-09-2026"]
    assert len(mixed["paragraphs"]) == 2
    fonts = {r["attributes"]["font"] for r in mixed["runs"]}
    assert fonts == {"ArialMT", "Arial-BoldMT"}
    assert len(mixed["runs"]) == 8
    date_runs = mixed["runs"][-5:]
    assert [r["text"] for r in date_runs] == ["03", "-", "09", "-", "2026"]
    assert all(r["attributes"]["digitsType"] == "ARABIC_DIGITS" for r in date_runs)
    # LTR paragraph: no direction override is necessary, so runs stay default
    assert all(r["attributes"]["characterDirection"] == "DEFAULT_DIRECTION" for r in date_runs)
    # standalone date frame split into 5 runs exactly like the source
    date_frame = by_text["03-09-2026"]
    assert [(r["text"], r["attributes"]["font"]) for r in date_frame["runs"]] == [
        ("03", "Arial-BoldMT"), ("-", "ArialMT"), ("09", "Arial-BoldMT"), ("-", "ArialMT"), ("2026", "Arial-BoldMT"),
    ]
    assert all(r["attributes"]["characterDirection"] == "DEFAULT_DIRECTION" for r in date_frame["runs"])
    assert all(r["attributes"]["digitsType"] == "ARABIC_DIGITS" for r in date_frame["runs"])


def test_sample_preview_png_is_rendered(sample_run):
    preview = sample_run["dest"] / "sample_mixed_preview.png"
    assert preview.is_file()
    data = preview.read_bytes()
    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    assert len(data) > 5000
    from PIL import Image

    with Image.open(preview) as im:
        assert im.size[0] > 400 and im.size[1] > 250
        # the preview must not be a blank page
        extrema = im.convert("RGB").getextrema()
        assert any(lo != hi for lo, hi in extrema)


def test_sample_published_folder_is_portable_when_original_package_is_gone(sample_run, tmp_path):
    res = sample_run["res"]
    dest = sample_run["dest"]
    moved = tmp_path / "moved"
    shutil.copytree(dest, moved)
    stage = tmp_path / "verify"
    stage.mkdir()
    pkg = Path(res.package_dir)
    hidden = pkg.with_name("package__hidden_for_portability_test")
    assert pkg.is_dir() and not hidden.exists()
    pkg.rename(hidden)
    try:
        ver = verify_indd(moved / "sample_mixed.indd", stage / "verify.json", stage, preview_path=None)
        assert ver["ok"] is True
        assert len(ver["links"]) == 1
        link = ver["links"][0]
        assert link["status"] == "NORMAL"
        resolved = Path(link["filePath"]).resolve()
        assert resolved.is_file()
        assert resolved.is_relative_to(moved.resolve()), "InDesign did not resolve the moved document's own Assets folder"
        assert resolved.parent == (moved / "Assets").resolve()
        assert link["name"] == resolved.name
    finally:
        if hidden.exists() and not pkg.exists():
            hidden.rename(pkg)


def test_analysis_reads_the_sample_without_modifying_it(tmp_path):
    before = _sha(SAMPLE)
    res = analyze_ai(str(SAMPLE), workspace_root=str(tmp_path / "analysis_ws"), output_dir=str(tmp_path / "out"), export_images=False)
    assert res.ok is True and res.errors == []
    assert res.source["name"] == "sample_mixed.ai"
    assert res.source["documentColorSpace"] == "CMYK"
    assert res.source["width"] == 640 and res.source["height"] == 420
    assert res.summary["textFrames"] == 5 and res.summary["images"] == 1
    assert len(res.text_frames) == 5
    assert all(tf["characters"] > 0 for tf in res.text_frames)
    assert any(tf["hasArabic"] for tf in res.text_frames)
    assert {f["postscript"] for f in res.fonts} == {"ArialMT", "Arial-BoldMT"}
    assert next(f for f in res.fonts if f["postscript"] == "Arial-BoldMT")["characters"] > 0
    assert res.output_collision is False
    assert Path(res.artifact_dir, "extract.json").is_file()
    assert Path(res.artifact_dir, "analysis.json").is_file()
    assert _sha(SAMPLE) == before
