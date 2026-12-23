"""Unit tests for pipeline helpers that need no Adobe applications."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from conversion.pipeline import (
    ConversionOptions,
    JobPaths,
    OMISSION_CODES,
    PublishError,
    STATUS_FAILED,
    STATUS_PARTIAL,
    STATUS_SUCCESS,
    STATUS_WARNINGS,
    convert_ai_to_indd,
    derive_status,
    publish_package,
    render_markdown_report,
)
from core.models import Issue


# ============================================================================
# publish_package
# ============================================================================
def _make_package(tmp_path: Path, *, stem: str = "doc") -> Path:
    pkg = tmp_path / "package"
    (pkg / "Assets").mkdir(parents=True, exist_ok=True)
    (pkg / "Assets" / "ai2id_raster_0001.png").write_bytes(b"PNGDATA")
    (pkg / "Assets" / "ai2id_linked_0001.jpg").write_bytes(b"JPGDATA")
    (pkg / f"{stem}.indd").write_bytes(b"INDESIGN-NEW")
    return pkg


def test_publish_package_copies_assets_and_document(tmp_path):
    pkg = _make_package(tmp_path)
    dest = tmp_path / "out"
    info = publish_package(pkg, dest, stem="doc")
    assert info["published"] is True and info["inPlace"] is False
    assert info["overwritten"] is False
    assert (dest / "doc.indd").read_bytes() == b"INDESIGN-NEW"
    assert (dest / "Assets" / "ai2id_raster_0001.png").read_bytes() == b"PNGDATA"
    assert (dest / "Assets" / "ai2id_linked_0001.jpg").read_bytes() == b"JPGDATA"
    rels = sorted(a["relativePath"] for a in info["assets"])
    assert rels == ["Assets/ai2id_linked_0001.jpg", "Assets/ai2id_raster_0001.png"]
    for a in info["assets"]:
        assert (dest / a["relativePath"]).is_file()
        assert a["bytes"] == (dest / a["relativePath"]).stat().st_size
    assert info["inddPath"] == str(dest.resolve() / "doc.indd")


def test_publish_package_refuses_existing_document_without_touching_anything(tmp_path):
    pkg = _make_package(tmp_path)
    dest = tmp_path / "out"
    dest.mkdir()
    (dest / "doc.indd").write_bytes(b"KEEP-OLD-DOCUMENT")
    with pytest.raises(PublishError) as ei:
        publish_package(pkg, dest, stem="doc")
    assert ei.value.code == "OUTPUT_EXISTS"
    assert (dest / "doc.indd").read_bytes() == b"KEEP-OLD-DOCUMENT"
    # nothing else was copied before the refusal
    assert not (dest / "Assets").exists()


def test_publish_package_refuses_existing_asset_collision(tmp_path):
    pkg = _make_package(tmp_path)
    dest = tmp_path / "out"
    (dest / "Assets").mkdir(parents=True)
    (dest / "Assets" / "ai2id_raster_0001.png").write_bytes(b"KEEP-ASSET")
    with pytest.raises(PublishError) as ei:
        publish_package(pkg, dest, stem="doc")
    assert ei.value.code == "OUTPUT_EXISTS"
    assert (dest / "Assets" / "ai2id_raster_0001.png").read_bytes() == b"KEEP-ASSET"
    assert not (dest / "doc.indd").exists()
    # the other non-colliding asset is also not copied because refusal happens before writes
    assert not (dest / "Assets" / "ai2id_linked_0001.jpg").exists()


def test_publish_package_allow_overwrite_replaces(tmp_path):
    pkg = _make_package(tmp_path)
    dest = tmp_path / "out"
    (dest / "Assets").mkdir(parents=True)
    (dest / "Assets" / "ai2id_raster_0001.png").write_bytes(b"OLD-ASSET")
    (dest / "doc.indd").write_bytes(b"OLD-DOC")
    info = publish_package(pkg, dest, stem="doc", allow_overwrite=True)
    assert info["overwritten"] is True
    assert (dest / "doc.indd").read_bytes() == b"INDESIGN-NEW"
    assert (dest / "Assets" / "ai2id_raster_0001.png").read_bytes() == b"PNGDATA"


def test_publish_package_missing_document_fails(tmp_path):
    pkg = tmp_path / "package"
    (pkg / "Assets").mkdir(parents=True)
    with pytest.raises(PublishError) as ei:
        publish_package(pkg, tmp_path / "out", stem="doc")
    assert ei.value.code == "PACKAGE_INDD_MISSING"


def test_publish_package_in_place_does_not_rewrite(tmp_path):
    pkg = _make_package(tmp_path)
    info = publish_package(pkg, pkg, stem="doc")
    assert info["inPlace"] is True and info["published"] is True
    assert (pkg / "doc.indd").read_bytes() == b"INDESIGN-NEW"
    assert sorted(a["relativePath"] for a in info["assets"]) == ["Assets/ai2id_linked_0001.jpg", "Assets/ai2id_raster_0001.png"]


# ============================================================================
# derive_status
# ============================================================================
def _issue(code: str, severity: str = "warning") -> Issue:
    return Issue(code=code, message="m", severity=severity)


def test_derive_status_matrix():
    assert derive_status([], package_has_indd=True, publish_required=False, publish_ok=True) == STATUS_SUCCESS
    assert derive_status([], package_has_indd=True, publish_required=True, publish_ok=True) == STATUS_SUCCESS
    assert derive_status([_issue("GROUP_SINGLE_CHILD")], package_has_indd=True, publish_required=True, publish_ok=True) == STATUS_WARNINGS
    assert derive_status([_issue("CLIPPING_MASK_APPROXIMATED")], package_has_indd=True, publish_required=False, publish_ok=True) == STATUS_WARNINGS
    # documented omissions make it PARTIAL even though the issue is a warning
    for code in ("UNSUPPORTED_OBJECT", "OUTSIDE_ARTBOARD", "IMAGE_ASSET_UNAVAILABLE", "TEXT_RUN_LIMIT"):
        assert code in OMISSION_CODES
        assert derive_status([_issue(code)], package_has_indd=True, publish_required=False, publish_ok=True) == STATUS_PARTIAL
    assert derive_status([_issue("TEXT_OVERSET", "error")], package_has_indd=True, publish_required=False, publish_ok=True) == STATUS_PARTIAL
    # errors or omissions never become SUCCESS/WARNINGS
    assert derive_status([], package_has_indd=False, publish_required=False, publish_ok=True) == STATUS_FAILED
    assert derive_status([], package_has_indd=True, publish_required=True, publish_ok=False) == STATUS_FAILED
    assert derive_status([_issue("GROUP_SINGLE_CHILD")], package_has_indd=True, publish_required=True, publish_ok=False) == STATUS_FAILED


# ============================================================================
# Markdown rendering
# ============================================================================
def test_render_markdown_report_has_human_readable_sections():
    report = {
        "jobId": "job_1",
        "status": STATUS_WARNINGS,
        "startedAt": "2026-12-22T10:00:00Z",
        "durationSeconds": 12.345,
        "source": {"name": "x.ai", "path": "C:/in/x.ai", "sizeBytes": 12345, "sha256Before": "abc", "sha256After": "abc", "untouched": True},
        "environment": {"illustrator": "30.8.2", "indesign": "22.0.1"},
        "output": {"inddPath": "C:/out/x.indd", "published": True, "assets": [{"relativePath": "Assets/x_raster_0001.png", "bytes": 2048}],
                   "reportJsonPath": "C:/out/x_report.json", "reportMarkdownPath": "C:/out/x_report.md"},
        "summary": {"textFramesPlanned": 2, "textFramesVerified": 2, "charactersPlanned": 2, "charactersVerified": 2,
                    "charactersMatched": 2, "allTextExact": True, "allFormattingExact": True,
                    "maxBaselineDriftPt": 0.0, "maxFrameGeometryDriftPt": 0.0, "imagesPlanned": 1, "linksVerified": 1,
                    "planStats": {"unsupported": 0, "offArtboard": 0}, "missingFonts": [{"postscript": "Missing-Font", "family": "Missing", "style": "Regular"}]},
        "phases": [{"name": "extract", "status": "ok", "durationSeconds": 1.2, "message": ""}],
        "issues": [{"severity": "warning", "phase": "import", "code": "MISSING_FONT", "itemId": "T1", "message": "Font missing | fallback used\nline2"}],
    }
    md = render_markdown_report(report)
    assert "# ai-to-id — Conversion Report" in md
    assert "`SUCCESS WITH WARNINGS`" in md
    assert "Source file never modified: **yes**" in md
    assert "C:/out/x.indd" in md
    assert "Assets/x_raster_0001.png" in md
    assert "Missing-Font" in md
    assert "MISSING_FONT" in md
    assert "| WARNING | import | `MISSING_FONT` | T1 | Font missing \\| fallback used line2 |" in md
    assert "Generated by ai-to-id" in md


# ============================================================================
# Preflight failures through the public pipeline entry point (no COM reached)
# ============================================================================
def test_preflight_missing_source_fails_cleanly_with_reports(tmp_path):
    res = convert_ai_to_indd(ConversionOptions(source_path=str(tmp_path / "nope.ai"), output_dir=str(tmp_path / "out"), workspace_root=str(tmp_path / "ws")))
    assert res.status == STATUS_FAILED and res.output_path is None and res.published is False
    assert [i.code for i in res.errors] == ["SOURCE_MISSING"]
    assert res.errors[0].phase == "preflight"
    assert Path(res.report_json).is_file() and Path(res.report_markdown).is_file()
    report = json.loads(Path(res.report_json).read_text(encoding="utf-8"))
    assert report["status"] == STATUS_FAILED
    assert report["source"]["untouched"] is True
    assert report["output"]["inddPath"] is None
    assert report["output"]["published"] is False
    assert report["issueCounts"]["errors"] == 1
    assert "SOURCE_MISSING" in Path(res.report_markdown).read_text(encoding="utf-8")
    assert res.report_json == str(Path(res.workspace_dir) / "report.json")


def test_preflight_invalid_extension_is_rejected(tmp_path):
    src = tmp_path / "drawing.pdf"
    src.write_bytes(b"%PDF-1.4")
    res = convert_ai_to_indd(ConversionOptions(source_path=str(src), output_dir=str(tmp_path / "out"), workspace_root=str(tmp_path / "ws")))
    assert res.status == STATUS_FAILED
    assert [i.code for i in res.errors] == ["INVALID_SOURCE_TYPE"]
    assert not (tmp_path / "out").exists()


def test_preflight_existing_output_is_never_overwritten(tmp_path):
    src = tmp_path / "poster.ai"
    src.write_bytes(b"not opened by Adobe because preflight stops first")
    dest = tmp_path / "out"
    dest.mkdir()
    existing = dest / "poster.indd"
    existing.write_bytes(b"KEEP-ME")
    before = src.read_bytes()
    res = convert_ai_to_indd(ConversionOptions(source_path=str(src), output_dir=str(dest), workspace_root=str(tmp_path / "ws")))
    assert res.status == STATUS_FAILED
    assert [i.code for i in res.errors] == ["OUTPUT_EXISTS"]
    assert res.output_path is None and res.published is False
    assert existing.read_bytes() == b"KEEP-ME"  # untouched
    assert src.read_bytes() == before
    report = json.loads(Path(res.report_json).read_text(encoding="utf-8"))
    assert report["output"]["plannedInddPath"] == str(existing.resolve())
    assert report["output"]["inddPath"] is None
    assert report["output"]["publishOk"] is False
    assert "OUTPUT_EXISTS" in Path(res.report_markdown).read_text(encoding="utf-8")


def test_job_paths_and_asset_prefix_are_workspace_relative(tmp_path):
    paths = JobPaths(workspace_root=tmp_path, job_id="job_x", asset_prefix="ai2id_abc123", indd_stem="poster")
    paths.create()
    assert paths.package_dir == tmp_path / "jobs" / "job_x" / "package"
    assert paths.assets_dir == paths.package_dir / "Assets"
    assert paths.indd_path == paths.package_dir / "poster.indd"
    assert paths.assets_dir.is_dir() and paths.logs_dir.is_dir()


def test_job_id_from_explicit_option_is_sanitised(tmp_path):
    res = convert_ai_to_indd(ConversionOptions(
        source_path=str(tmp_path / "missing.ai"),
        output_dir=str(tmp_path / "out"),
        workspace_root=str(tmp_path / "ws"),
        job_id="my job/../../evil",
    ))
    job_dir = Path(res.workspace_dir).resolve()
    jobs_root = (tmp_path / "ws" / "jobs").resolve()
    assert res.status == STATUS_FAILED and res.errors[0].code == "SOURCE_MISSING"
    assert job_dir.parent == jobs_root
    assert ".." not in res.job_id and "/" not in res.job_id and "\\" not in res.job_id
    assert res.job_id == "my_job_evil"
