"""Read-only source analysis (Illustrator extraction only, no InDesign).

Used by the Analysis screen to show what ai-to-id will convert before the
user starts a conversion: artboards, layers, object counts, live text frames,
fonts, RTL paragraphs and extraction warnings. Nothing is written next to the
source file; analysis artifacts live under ``<workspace>/analysis/``.
"""
from __future__ import annotations

import logging
import re
import secrets
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

from adapters.ai_adapter import extract_with_app
from adapters.com import ComApp
from app import paths as app_paths
from core.arabic import contains_arabic_letters
from core.models import AiDocument, GroupItem, ImageItem, Issue, TextItem
from core.jsonio import write_json

log = logging.getLogger(__name__)

AnalysisProgress = Callable[[str, float, str], None]


@dataclass
class AnalysisResult:
    ok: bool
    source_path: str
    display_name: str = ""
    summary: dict[str, Any] = field(default_factory=dict)
    source: dict[str, Any] = field(default_factory=dict)
    text_frames: list[dict[str, Any]] = field(default_factory=list)
    fonts: list[dict[str, Any]] = field(default_factory=list)
    issues: list[Issue] = field(default_factory=list)
    warnings: list[Issue] = field(default_factory=list)
    errors: list[Issue] = field(default_factory=list)
    artifact_dir: str = ""
    extract_json: str = ""
    duration_s: float = 0.0
    illustrator_version: str = ""
    output_collision: bool = False
    output_path: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "sourcePath": self.source_path,
            "displayName": self.display_name,
            "summary": self.summary,
            "source": self.source,
            "textFrames": self.text_frames,
            "fonts": self.fonts,
            "warnings": [self._issue_dict(i) for i in self.warnings],
            "errors": [self._issue_dict(i) for i in self.errors],
            "artifactDir": self.artifact_dir,
            "extractJson": self.extract_json,
            "durationSeconds": self.duration_s,
            "illustratorVersion": self.illustrator_version,
            "outputCollision": self.output_collision,
            "outputPath": self.output_path,
        }

    @staticmethod
    def _issue_dict(i: Issue) -> dict[str, Any]:
        return {"severity": i.severity, "code": i.code, "message": i.message, "itemId": i.item_id, "phase": i.phase}


def _iter_text_items(items: list[Any]):
    for item in items:
        if isinstance(item, TextItem):
            yield item
        elif isinstance(item, GroupItem):
            yield from _iter_text_items(item.children)


def analyze_ai(
    source_path: str | Path,
    *,
    workspace_root: str | Path | None = None,
    artboard_index: int = 0,
    output_dir: str | Path | None = None,
    export_images: bool = False,
    image_scale: int = 200,
    progid: str | None = None,
    progress: AnalysisProgress | None = None,
) -> AnalysisResult:
    """Extract a source .ai read-only and summarise it for the UI.

    Never raises for expected failures; inspect ``ok`` / ``errors``.
    """
    t0 = time.perf_counter()
    src = Path(source_path).expanduser()
    try:
        src = src.resolve()
    except OSError:
        src = src.absolute()
    stem = src.stem or "document"
    workspace = Path(workspace_root).expanduser() if workspace_root else app_paths.default_workspace_root()
    try:
        workspace = workspace.resolve()
    except OSError:
        workspace = workspace.absolute()
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    art_dir = workspace / "analysis" / f"{re.sub(r'[^A-Za-z0-9_-]+', '_', stem) or 'document'}_{stamp}_{secrets.token_hex(2)}"
    result = AnalysisResult(ok=False, source_path=str(src), display_name=src.name, artifact_dir=str(art_dir))

    def emit(phase: str, pct: float, msg: str) -> None:
        if progress is not None:
            try:
                progress(phase, pct, msg)
            except Exception:
                log.debug("analysis progress callback failed", exc_info=True)

    def add_issue(issue: Issue) -> None:
        result.issues.append(issue)
        (result.errors if issue.severity == "error" else result.warnings).append(issue)

    # output destination pre-check (useful on the Analysis screen)
    if output_dir:
        out_stem = src.stem or "document"
        result.output_path = str(Path(output_dir).expanduser() / f"{out_stem}.indd")
        try:
            result.output_collision = Path(result.output_path).exists()
        except OSError:
            result.output_collision = False

    # ---- preflight
    if not source_path or not src.is_file():
        add_issue(Issue(code="SOURCE_MISSING", message=f"Source file does not exist or is not a file: {src}", severity="error", phase="analysis"))
        result.duration_s = round(time.perf_counter() - t0, 3)
        return result
    if src.suffix.lower() != ".ai":
        add_issue(Issue(code="INVALID_SOURCE_TYPE", message=f"Source file must be an Adobe Illustrator .ai document: {src}", severity="error", phase="analysis"))
        result.duration_s = round(time.perf_counter() - t0, 3)
        return result

    emit("preflight", 5, "Source file found")
    try:
        art_dir.mkdir(parents=True, exist_ok=True)
        assets_dir = art_dir / "Assets"
        assets_dir.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        add_issue(Issue(code="WORKSPACE_NOT_WRITABLE", message=f"Cannot create analysis workspace {art_dir}: {exc}", severity="error", phase="preflight"))
        result.duration_s = round(time.perf_counter() - t0, 3)
        return result

    extract_json = art_dir / "extract.json"
    extract_raw: dict[str, Any] = {}
    try:
        emit("extract", 20, "Opening the source in Adobe Illustrator (read-only)")
        with ComApp("illustrator", progid=progid) as ai_app:
            try:
                result.illustrator_version = ai_app.version()
            except Exception:
                pass
            emit("extract", 35, "Reading layers, live text runs, paths and images")
            outcome = extract_with_app(
                ai_app,
                src,
                art_dir,
                extract_json,
                assets_dir,
                artboard_index=max(0, int(artboard_index or 0)),
                image_scale=max(50, min(600, int(image_scale or 200))),
                export_images=bool(export_images),
                asset_prefix="analysis",
            )
            doc: AiDocument = outcome.document
            extract_raw = outcome.raw or {}
    except Exception as exc:  # noqa: BLE001
        add_issue(Issue(
            code=str(getattr(exc, "code", None) or "ANALYSIS_FAILED"),
            message=str(exc) or type(exc).__name__,
            severity="error",
            phase="extract",
        ))
        result.duration_s = round(time.perf_counter() - t0, 3)
        emit("done", 100, "Analysis failed")
        return result

    # ---- warnings / errors (drop the expected "image export disabled" notice)
    for raw in extract_raw.get("warnings") or []:
        if not isinstance(raw, dict):
            continue
        code = str(raw.get("code") or "WARNING")
        msg = str(raw.get("message") or "")
        if code in ("RASTER_EXPORT_FAILED", "IMAGE_EXPORT_FAILED") and "export disabled" in msg.lower():
            continue
        add_issue(Issue(code=code, message=msg, item_id=(str(raw.get("itemId")) if raw.get("itemId") else None), severity="warning", phase="extract"))
    for raw in extract_raw.get("errors") or []:
        if isinstance(raw, dict):
            add_issue(Issue(code=str(raw.get("code") or "ERROR"), message=str(raw.get("message") or raw), item_id=(str(raw.get("itemId")) if raw.get("itemId") else None), severity="error", phase="extract"))

    summary = dict(extract_raw.get("summary") or {})
    doc_info: dict[str, Any] = {"path": str(src), "name": src.name}
    try:
        stat = src.stat()
        doc_info["sizeBytes"] = stat.st_size
    except OSError:
        doc_info["sizeBytes"] = 0
    if doc.source is not None:
        doc_info.update({
            "application": doc.source.application,
            "applicationVersion": doc.source.application_version,
            "documentColorSpace": doc.source.document_color_space,
            "rulerUnits": doc.source.ruler_units,
            "width": doc.source.width,
            "height": doc.source.height,
            "activeArtboard": doc.source.active_artboard,
            "artboards": [a.to_dict() for a in doc.source.artboards],
        })
    if doc.coordinate_system is not None:
        doc_info["artboardRect"] = list(doc.coordinate_system.artboard_rect)
    doc_info["layers"] = [{"name": l.name, "visible": l.visible, "locked": l.locked, "itemCount": len(l.items)} for l in doc.layers]
    result.source = doc_info
    result.summary = summary
    result.illustrator_version = result.illustrator_version or (doc.source.application_version if doc.source else "")

    # ---- text frames + fonts
    font_map: dict[str, dict[str, Any]] = {}
    text_frames: list[dict[str, Any]] = []
    for layer in doc.layers:
        for item in _iter_text_items(layer.items):
            runs = []
            frame_fonts: set[str] = set()
            for run in item.runs:
                a = run.attributes
                ps = str(a.get("font") or "")
                size = a.get("size")
                if ps:
                    frame_fonts.add(ps)
                    entry = font_map.setdefault(ps, {
                        "postscript": ps,
                        "family": str(a.get("fontFamily") or ""),
                        "style": str(a.get("fontStyle") or ""),
                        "frames": set(),
                        "runs": 0,
                        "characters": 0,
                    })
                    entry["frames"].add(item.id)
                    entry["runs"] += 1
                    entry["characters"] += len(run.text)
                runs.append({
                    "text": run.text[:80],
                    "font": ps,
                    "size": size,
                    "start": run.start,
                    "end": run.end,
                })
            first_par = item.paragraphs[0].attributes if item.paragraphs else {}
            text_frames.append({
                "id": item.id,
                "layer": layer.name,
                "textType": item.text_type,
                "characters": len(item.contents),
                "preview": item.contents if len(item.contents) <= 120 else item.contents[:117] + "...",
                "paragraphs": len(item.paragraphs),
                "runs": len(item.runs),
                "fontCount": len(frame_fonts),
                "primaryFont": next(iter(frame_fonts), ""),
                "direction": str(first_par.get("paragraphDirection") or "DEFAULT"),
                "hasArabic": contains_arabic_letters(item.contents),
                "fonts": sorted(frame_fonts),
            })
    fonts = []
    for entry in font_map.values():
        fonts.append({
            "postscript": entry["postscript"],
            "family": entry["family"],
            "style": entry["style"],
            "frames": sorted(entry["frames"]),
            "runs": entry["runs"],
            "characters": entry["characters"],
        })
    fonts.sort(key=lambda f: (-f["characters"], f["postscript"]))
    result.text_frames = text_frames
    result.fonts = fonts

    result.ok = not result.errors
    emit("done", 100, "Analysis complete")
    result.duration_s = round(time.perf_counter() - t0, 3)
    try:
        write_json(art_dir / "analysis.json", result.to_dict())
        result.extract_json = str(extract_json)
    except OSError:
        log.warning("Could not write analysis summary", exc_info=True)
    return result
