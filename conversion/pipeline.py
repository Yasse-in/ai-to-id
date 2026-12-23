"""End-to-end conversion pipeline for ai-to-id.

One call to :func:`convert_ai_to_indd` runs a complete, isolated job:

    preflight -> Illustrator extraction -> import plan -> InDesign import
    -> read-only InDesign verification -> plan-vs-document validation
    -> package publish -> JSON + Markdown reports

Design rules enforced here:
  * the source ``.ai`` is never written to (and its SHA-256 is checked before
    and after the run);
  * an existing destination ``.indd`` (or asset) is never silently replaced
    unless ``options.allow_overwrite`` is explicitly true;
  * every run lives in ``<workspace>/jobs/<jobId>/`` and the result is first
    saved as ``<job>/package/<stem>.indd`` with linked assets in
    ``<job>/package/Assets/``; publishing copies that package to the user's
    destination folder (copying assets first, the ``.indd`` last);
  * the status is derived from real evidence, never optimism:
      SUCCESS               conversion + verification clean
      SUCCESS WITH WARNINGS verified, only documented warnings
      PARTIAL               an .indd exists but something is missing /
                            unverified / faithfully not reproduced
      FAILED                no usable deliverable was produced/published

This module contains no COM code of its own; it drives the existing adapters
and pure conversion helpers so it can be tested with fakes.
"""
from __future__ import annotations

import hashlib
import logging
import os
import re
import secrets
import shutil
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from adapters.ai_adapter import extract_with_app
from adapters.com import AdapterError, ComApp
from adapters.id_adapter import import_with_app, verify_with_app
from app import APP_NAME
from app import __version__ as APP_VERSION
from app import paths as app_paths
from core.jsonio import write_json, write_text_atomic
from core.models import Issue
from core.validation import ValidationResult, validate_conversion

from .plan import PlanBuilder, PlanResult

log = logging.getLogger(__name__)

STATUS_SUCCESS = "SUCCESS"
STATUS_WARNINGS = "SUCCESS WITH WARNINGS"
STATUS_PARTIAL = "PARTIAL"
STATUS_FAILED = "FAILED"
STATUSES = (STATUS_SUCCESS, STATUS_WARNINGS, STATUS_PARTIAL, STATUS_FAILED)

SCHEMA_VERSION = "1.0"

ProgressCallback = Callable[[str, float, str], None]

# Issue codes that mean some source content was not (or not faithfully)
# imported. They are warnings in the plan/import stage but must make the job
# PARTIAL rather than a clean success with warnings.
OMISSION_CODES = frozenset({
    "UNSUPPORTED_OBJECT",
    "OUTSIDE_ARTBOARD",
    "IMAGE_ASSET_UNAVAILABLE",
    "IMAGE_ASSET_MISSING",
    "RASTER_EXPORT_FAILED",
    "IMAGE_EXPORT_FAILED",
    "LINK_COPY_FAILED",
    "TEXT_NO_BOUNDS",
    "TEXT_NO_RUNS",
    "TEXT_RUN_LIMIT",
    "EMPTY_PATH",
    "EMPTY_COMPOUND_PATH",
    "EMPTY_GROUP",
    "TEXT_CREATE_FAILED",
    "IMAGE_PLACE_FAILED",
    "GROUP_CREATE_FAILED",
    "ITEM_IMPORT_FAILED",
    "ITEM_EXTRACTION_FAILED",
})

STATUS_EXPLANATIONS = {
    STATUS_SUCCESS: "Live InDesign document created, imported and verified with no warnings or errors.",
    STATUS_WARNINGS: "Live InDesign document created and verified. Documented warnings remain; see the issues list.",
    STATUS_PARTIAL: "An InDesign document was produced, but some content was omitted, approximated, substituted or could not be fully verified.",
    STATUS_FAILED: "No usable InDesign deliverable was produced or published. See the errors below.",
}


# ============================================================================
# Options / result / job layout
# ============================================================================
@dataclass
class ConversionOptions:
    source_path: str
    output_dir: str | None = None
    workspace_root: str | None = None
    job_id: str | None = None
    artboard_index: int = 0
    export_images: bool = True
    image_scale: int = 200
    allow_overwrite: bool = False
    export_preview: bool = True
    illustrator_progid: str | None = None
    indesign_progid: str | None = None

    def normalized(self) -> "ConversionOptions":
        return ConversionOptions(
            source_path=str(self.source_path or ""),
            output_dir=str(self.output_dir) if self.output_dir else None,
            workspace_root=str(self.workspace_root) if self.workspace_root else None,
            job_id=str(self.job_id) if self.job_id else None,
            artboard_index=max(0, int(self.artboard_index or 0)),
            export_images=bool(self.export_images),
            image_scale=max(50, min(600, int(self.image_scale or 200))),
            allow_overwrite=bool(self.allow_overwrite),
            export_preview=bool(self.export_preview),
            illustrator_progid=self.illustrator_progid or None,
            indesign_progid=self.indesign_progid or None,
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "sourcePath": self.source_path,
            "outputDir": self.output_dir,
            "workspaceRoot": self.workspace_root,
            "artboardIndex": self.artboard_index,
            "exportImages": self.export_images,
            "imageScalePercent": self.image_scale,
            "allowOverwrite": self.allow_overwrite,
            "exportPreview": self.export_preview,
        }


@dataclass
class JobPaths:
    workspace_root: Path
    job_id: str
    asset_prefix: str
    job_dir: Path = field(init=False)

    def __post_init__(self) -> None:
        self.job_dir = self.workspace_root / "jobs" / self.job_id

    @property
    def extract_json(self) -> Path:
        return self.job_dir / "extract.json"

    @property
    def plan_json(self) -> Path:
        return self.job_dir / "import_plan.json"

    @property
    def package_dir(self) -> Path:
        return self.job_dir / "package"

    @property
    def assets_dir(self) -> Path:
        return self.package_dir / "Assets"

    @property
    def indd_path(self) -> Path:
        return self.package_dir / f"{self.indd_stem}.indd"

    indd_stem: str = "document"

    @property
    def import_result(self) -> Path:
        return self.job_dir / "import_result.json"

    @property
    def verify_result(self) -> Path:
        return self.job_dir / "verify_result.json"

    @property
    def validation_json(self) -> Path:
        return self.job_dir / "validation_result.json"

    @property
    def preview(self) -> Path:
        return self.job_dir / "preview.png"

    @property
    def report_json(self) -> Path:
        return self.job_dir / "report.json"

    @property
    def report_md(self) -> Path:
        return self.job_dir / "report.md"

    @property
    def logs_dir(self) -> Path:
        return self.job_dir / "logs"

    @property
    def import_log(self) -> Path:
        return self.logs_dir / "import_progress.log"

    def create(self) -> None:
        self.job_dir.mkdir(parents=True, exist_ok=True)
        self.assets_dir.mkdir(parents=True, exist_ok=True)
        self.logs_dir.mkdir(parents=True, exist_ok=True)


@dataclass
class ConversionResult:
    status: str
    job_id: str
    source_path: str
    output_path: str | None = None
    package_dir: str = ""
    workspace_dir: str = ""
    report_json: str = ""
    report_markdown: str = ""
    issues: list[Issue] = field(default_factory=list)
    report: dict[str, Any] = field(default_factory=dict)
    duration_s: float = 0.0
    published: bool = False

    @property
    def success(self) -> bool:
        return self.status in (STATUS_SUCCESS, STATUS_WARNINGS)

    @property
    def partial(self) -> bool:
        return self.status == STATUS_PARTIAL

    @property
    def failed(self) -> bool:
        return self.status == STATUS_FAILED

    @property
    def errors(self) -> list[Issue]:
        return [i for i in self.issues if i.severity == "error"]

    @property
    def warnings(self) -> list[Issue]:
        return [i for i in self.issues if i.severity == "warning"]


class PublishError(RuntimeError):
    def __init__(self, code: str, message: str, details: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.details = details or {}


# ============================================================================
# Small helpers
# ============================================================================
def _utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _sanitize_name(text: str, fallback: str = "document") -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_\-]+", "_", str(text or "")).strip("._-")
    return (cleaned[:60] or fallback)


def _new_job_id(jobs_root: Path, source_stem: str, explicit: str | None) -> str:
    if explicit:
        base = _sanitize_name(explicit, "job")
        return base
    base = _sanitize_name(source_stem, "document")
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    for _ in range(20):
        candidate = f"{base}_{stamp}_{secrets.token_hex(2)}"
        if not (jobs_root / candidate).exists():
            return candidate
    return f"{base}_{stamp}_{secrets.token_hex(4)}"


def _raw_issues(items: Any, *, severity: str, phase: str, skip_codes: set[str] | None = None) -> list[Issue]:
    out: list[Issue] = []
    if not isinstance(items, list):
        return out
    for raw in items:
        if isinstance(raw, dict):
            code = str(raw.get("code") or ("UNKNOWN_ERROR" if severity == "error" else "UNKNOWN_WARNING"))
            message = str(raw.get("message") or raw)
            item_id = raw.get("itemId") or raw.get("item_id")
            sev = str(raw.get("severity") or severity)
            if sev not in ("error", "warning", "info"):
                sev = severity
        else:
            code, message, item_id, sev = ("UNKNOWN", str(raw), None, severity)
        if skip_codes and code in skip_codes:
            continue
        out.append(Issue(code=code, message=message, item_id=str(item_id) if item_id else None, severity=sev, phase=phase))
    return out


def _issue_dict(issue: Issue) -> dict[str, Any]:
    return {
        "severity": issue.severity,
        "code": issue.code,
        "message": issue.message,
        "itemId": issue.item_id,
        "phase": issue.phase,
    }


def _atomic_copy(src: Path, dst: Path, *, overwrite: bool) -> None:
    """Copy ``src`` to ``dst`` via a sibling temp file and atomic replace.

    The caller is responsible for refusing forbidden overwrites; this helper
    only provides crash-safe replacement of a file we are allowed to write.
    """
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.parent / f".{dst.name}.{os.getpid()}.{secrets.token_hex(3)}.tmp"
    try:
        shutil.copy2(src, tmp)
        os.replace(tmp, dst)
    except Exception:
        try:
            tmp.unlink()
        except OSError:
            pass
        raise


def _md_cell(value: Any) -> str:
    text = "" if value is None else str(value)
    return text.replace("|", "\\|").replace("\r", " ").replace("\n", " ")


# ============================================================================
# Publishing the package to the user's destination folder
# ============================================================================
def publish_package(
    package_dir: Path,
    dest_dir: Path,
    *,
    stem: str,
    allow_overwrite: bool = False,
) -> dict[str, Any]:
    """Publish ``<package>/<stem>.indd`` + ``Assets/`` into ``dest_dir``.

    Refuses (before writing anything) when the destination ``.indd`` or any
    asset file already exists and overwriting was not explicitly allowed.
    Assets are copied first and the ``.indd`` last, so an interrupted publish
    never replaces a document with one pointing at missing assets.
    """
    package_dir = Path(package_dir).resolve()
    dest_dir = Path(dest_dir).resolve()
    package_indd = package_dir / f"{stem}.indd"
    if not package_indd.is_file() or package_indd.stat().st_size <= 0:
        raise PublishError("PACKAGE_INDD_MISSING", f"Packaged InDesign document is missing or empty: {package_indd}")

    try:
        dest_dir.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise PublishError("OUTPUT_DIR_CREATE_FAILED", f"Cannot create output folder {dest_dir}: {exc}") from exc
    if not dest_dir.is_dir():
        raise PublishError("OUTPUT_DIR_INVALID", f"Output destination is not a folder: {dest_dir}")

    target_indd = dest_dir / f"{stem}.indd"
    assets_src = package_dir / "Assets"
    asset_files: list[Path] = []
    if assets_src.is_dir():
        asset_files = sorted((p for p in assets_src.rglob("*") if p.is_file()), key=lambda p: p.relative_to(package_dir).as_posix())

    in_place = target_indd.resolve() == package_indd.resolve()
    collisions: list[str] = []
    if not in_place:
        if target_indd.exists():
            collisions.append(str(target_indd))
        for src in asset_files:
            rel = src.relative_to(package_dir)
            target_asset = dest_dir / rel
            if target_asset.exists():
                collisions.append(str(target_asset))
    if collisions and not allow_overwrite:
        listed = "; ".join(collisions[:5]) + (" ..." if len(collisions) > 5 else "")
        raise PublishError(
            "OUTPUT_EXISTS",
            f"Destination already exists and will not be overwritten: {listed}",
            {"collisions": collisions},
        )

    copied: list[dict[str, Any]] = []
    if not in_place:
        try:
            for src in asset_files:
                rel = src.relative_to(package_dir)
                target_asset = dest_dir / rel
                _atomic_copy(src, target_asset, overwrite=allow_overwrite)
                copied.append({
                    "relativePath": rel.as_posix(),
                    "path": str(target_asset),
                    "bytes": target_asset.stat().st_size,
                })
            # The document goes last so its links are already resolvable.
            _atomic_copy(package_indd, target_indd, overwrite=allow_overwrite)
        except PublishError:
            raise
        except Exception as exc:
            raise PublishError("PUBLISH_COPY_FAILED", f"Could not publish the package to {dest_dir}: {exc}") from exc
    else:
        for src in asset_files:
            rel = src.relative_to(package_dir)
            target_asset = dest_dir / rel
            copied.append({"relativePath": rel.as_posix(), "path": str(target_asset), "bytes": target_asset.stat().st_size})

    if not target_indd.is_file() or target_indd.stat().st_size <= 0:
        raise PublishError("PUBLISH_VERIFY_FAILED", f"Published InDesign document is missing or empty: {target_indd}")

    return {
        "inddPath": str(target_indd),
        "assetsDir": str(dest_dir / "Assets"),
        "assets": copied,
        "published": True,
        "inPlace": in_place,
        "overwritten": bool(collisions and allow_overwrite),
    }


# ============================================================================
# Status + reports
# ============================================================================
def derive_status(
    issues: list[Issue],
    *,
    package_has_indd: bool,
    publish_required: bool,
    publish_ok: bool,
) -> str:
    if publish_required and not publish_ok:
        return STATUS_FAILED
    if not package_has_indd:
        return STATUS_FAILED
    errors = [i for i in issues if i.severity == "error"]
    warnings = [i for i in issues if i.severity == "warning"]
    if errors or any(i.code in OMISSION_CODES for i in issues):
        return STATUS_PARTIAL
    if warnings:
        return STATUS_WARNINGS
    return STATUS_SUCCESS


def render_markdown_report(report: dict[str, Any]) -> str:
    """Human-readable companion to the machine JSON report."""
    status = str(report.get("status", STATUS_FAILED))
    src = report.get("source") or {}
    out = report.get("output") or {}
    summary = report.get("summary") or {}
    env = report.get("environment") or {}
    issues = report.get("issues") or []
    phases = report.get("phases") or []
    errors = [i for i in issues if i.get("severity") == "error"]
    warnings = [i for i in issues if i.get("severity") == "warning"]
    infos = [i for i in issues if i.get("severity") == "info"]

    lines: list[str] = []
    lines.append(f"# {APP_NAME} — Conversion Report")
    lines.append("")
    lines.append(f"**Status:** `{status}`  ")
    lines.append(f"{STATUS_EXPLANATIONS.get(status, '')}")
    lines.append("")
    lines.append("## Run")
    lines.append("")
    lines.append("| Field | Value |")
    lines.append("| --- | --- |")
    lines.append(f"| Job ID | `{_md_cell(report.get('jobId'))}` |")
    lines.append(f"| Source | `{_md_cell(src.get('name'))}` |")
    lines.append(f"| Source path | `{_md_cell(src.get('path'))}` |")
    lines.append(f"| Output document | `{_md_cell(out.get('inddPath') or '— not produced —')}` |")
    lines.append(f"| Published to destination | {'yes' if out.get('published') else 'no'} |")
    lines.append(f"| Started (UTC) | {_md_cell(report.get('startedAt'))} |")
    lines.append(f"| Duration | {float(report.get('durationSeconds') or 0):.2f} s |")
    lines.append(f"| Errors / Warnings / Info | {len(errors)} / {len(warnings)} / {len(infos)} |")
    lines.append(f"| Illustrator / InDesign | {_md_cell(env.get('illustrator') or '—')} / {_md_cell(env.get('indesign') or '—')} |")
    lines.append("")

    lines.append("## Source integrity")
    lines.append("")
    untouched = bool(src.get("untouched"))
    lines.append(f"- Source file never modified: **{'yes' if untouched else 'NO — investigate'}**")
    lines.append(f"- Size: {int(src.get('sizeBytes') or 0):,} bytes")
    lines.append(f"- SHA-256 before: `{_md_cell(src.get('sha256Before') or '—')}`")
    lines.append(f"- SHA-256 after: `{_md_cell(src.get('sha256After') or '—')}`")
    lines.append("")

    if out.get("published"):
        lines.append("## Published files")
        lines.append("")
        lines.append(f"- Document: `{_md_cell(out.get('inddPath'))}`")
        lines.append(f"- Reports: `{_md_cell(out.get('reportJsonPath'))}` and `{_md_cell(out.get('reportMarkdownPath'))}`")
        assets = out.get("assets") or []
        if assets:
            lines.append(f"- Linked assets ({len(assets)}):")
            for a in assets:
                lines.append(f"  - `{_md_cell(a.get('relativePath'))}` ({int(a.get('bytes') or 0):,} bytes)")
        else:
            lines.append("- Linked assets: none")
        lines.append("")

    lines.append("## Summary")
    lines.append("")
    lines.append("| Metric | Value |")
    lines.append("| --- | --- |")
    stat_rows = [
        ("Text frames planned", summary.get("textFramesPlanned", summary.get("textFrames", 0))),
        ("Text frames verified", summary.get("textFramesVerified", 0)),
        ("Characters planned", summary.get("charactersPlanned", summary.get("characters", 0))),
        ("Characters verified", summary.get("charactersVerified", 0)),
        ("Characters with identical formatting", summary.get("charactersMatched", 0)),
        ("All text content exact", "yes" if summary.get("allTextExact") else "no"),
        ("All formatting exact", "yes" if summary.get("allFormattingExact") else "no"),
        ("Maximum baseline drift (pt)", summary.get("maxBaselineDriftPt", 0)),
        ("Maximum frame drift (pt)", summary.get("maxFrameGeometryDriftPt", 0)),
        ("Images planned / links verified", f"{summary.get('imagesPlanned', 0)} / {summary.get('linksVerified', 0)}"),
        ("Unsupported source objects", summary.get("planStats", {}).get("unsupported", 0)),
        ("Objects outside selected artboard", summary.get("planStats", {}).get("offArtboard", 0)),
    ]
    for label, value in stat_rows:
        lines.append(f"| {label} | {_md_cell(value)} |")
    lines.append("")

    fonts_missing = summary.get("missingFonts") or []
    if fonts_missing:
        lines.append("### Missing fonts")
        lines.append("")
        lines.append("The following fonts are not installed in InDesign. The text remains live and editable, but those runs use InDesign's fallback font until the font is installed:")
        lines.append("")
        for f in fonts_missing:
            if isinstance(f, dict):
                lines.append(f"- `{_md_cell(f.get('postscript') or f.get('name') or '')}` ({_md_cell(f.get('family') or '')} {_md_cell(f.get('style') or '')})".rstrip())
            else:
                lines.append(f"- `{_md_cell(f)}`")
        lines.append("")

    lines.append("## Phases")
    lines.append("")
    lines.append("| Phase | Result | Duration (s) | Note |")
    lines.append("| --- | --- | --- | --- |")
    for ph in phases:
        lines.append(
            f"| {_md_cell(ph.get('name'))} | {_md_cell(ph.get('status'))} | "
            f"{float(ph.get('durationSeconds') or 0):.2f} | {_md_cell(ph.get('message') or '')} |"
        )
    lines.append("")

    lines.append("## Issues")
    lines.append("")
    if not issues:
        lines.append("No warnings or errors were reported.")
        lines.append("")
    else:
        lines.append("| Severity | Phase | Code | Item | Message |")
        lines.append("| --- | --- | --- | --- | --- |")
        for it in issues:
            lines.append(
                f"| {_md_cell(str(it.get('severity', '')).upper())} | {_md_cell(it.get('phase'))} | "
                f"`{_md_cell(it.get('code'))}` | {_md_cell(it.get('itemId') or '—')} | {_md_cell(it.get('message'))} |"
            )
        lines.append("")

    preview = out.get("previewPath")
    if preview:
        lines.append("## Preview")
        lines.append("")
        lines.append(f"The InDesign document was rendered for visual inspection: `{_md_cell(preview)}`")
        lines.append("")

    lines.append("---")
    lines.append("")
    lines.append(f"Generated by {APP_NAME}. Text is transferred as live editable InDesign text; nothing in this pipeline outlines, flattens or reorders source text.")
    lines.append("")
    return "\n".join(lines)


def _write_reports(paths: JobPaths, report: dict[str, Any]) -> tuple[Path, Path]:
    write_json(paths.report_json, report)
    write_text_atomic(paths.report_md, render_markdown_report(report), encoding="utf-8")
    return paths.report_json, paths.report_md


# ============================================================================
# Main conversion pipeline
# ============================================================================
def convert_ai_to_indd(options: ConversionOptions, progress: ProgressCallback | None = None) -> ConversionResult:
    """Run one complete AI -> InDesign conversion job. Never raises for
    expected failures; inspect ``result.status`` / ``result.issues``."""
    opts = options.normalized()
    t_start = time.perf_counter()
    started_at = _utc_now()

    workspace_root = Path(opts.workspace_root).expanduser() if opts.workspace_root else app_paths.default_workspace_root()
    try:
        workspace_root = workspace_root.resolve()
    except OSError:
        workspace_root = workspace_root.absolute()
    jobs_root = workspace_root / "jobs"
    raw_source = Path(opts.source_path).expanduser() if opts.source_path else Path("")
    source = raw_source
    try:
        if opts.source_path:
            source = raw_source.resolve()
    except OSError:
        source = raw_source
    source_stem = source.stem if source.name else "document"
    job_id = _new_job_id(jobs_root, source_stem, opts.job_id)
    paths = JobPaths(workspace_root=workspace_root, job_id=job_id, asset_prefix="ai-to-id_" + secrets.token_hex(3), indd_stem=source_stem or "document")

    issues: list[Issue] = []
    phases: list[dict[str, Any]] = []
    env_versions = {"illustrator": "", "indesign": ""}
    source_meta: dict[str, Any] = {
        "path": str(source),
        "name": source.name,
        "sizeBytes": 0,
        "sha256Before": None,
        "sha256After": None,
        "untouched": True,
    }
    extract_summary: dict[str, Any] = {}
    plan_stats: dict[str, Any] = {}
    import_raw: dict[str, Any] = {}
    verify_raw: dict[str, Any] = {}
    validation: ValidationResult | None = None
    verification_performed = False
    publish_required = bool(opts.output_dir)
    dest_dir: Path | None = None
    target_indd: Path | None = None
    publish_info: dict[str, Any] | None = None
    publish_error: Issue | None = None

    try:
        paths.create()
    except OSError as exc:
        issue = Issue(
            code="WORKSPACE_NOT_WRITABLE",
            message=f"Cannot create job workspace {paths.job_dir}: {exc}",
            severity="error",
            phase="preflight",
        )
        issues.append(issue)
        return ConversionResult(
            status=STATUS_FAILED,
            job_id=job_id,
            source_path=str(source),
            workspace_dir=str(paths.job_dir),
            issues=issues,
            duration_s=round(time.perf_counter() - t_start, 4),
        )

    def emit(phase: str, percent: float, message: str) -> None:
        log.info("[%s] %s (%.0f%%) %s", job_id, phase, percent, message)
        if progress is not None:
            try:
                progress(phase, max(0.0, min(100.0, float(percent))), message)
            except Exception:  # UI callback must never break a conversion
                log.debug("Progress callback failed", exc_info=True)

    def add_issues(new_issues: list[Issue]) -> None:
        seen = {(i.phase, i.code, i.item_id, i.message) for i in issues}
        for it in new_issues:
            key = (it.phase, it.code, it.item_id, it.message)
            if key not in seen:
                seen.add(key)
                issues.append(it)

    def run_phase(name: str, fn) -> tuple[bool, Any]:
        t0 = time.perf_counter()
        try:
            value = fn()
            phases.append({"name": name, "status": "ok", "durationSeconds": round(time.perf_counter() - t0, 4), "message": ""})
            return True, value
        except Exception as exc:  # noqa: BLE001 - pipeline boundary
            dur = round(time.perf_counter() - t0, 4)
            code = getattr(exc, "code", None) or f"{name.upper()}_FAILED"
            item = Issue(code=str(code), message=str(exc) or type(exc).__name__, severity="error", phase=name)
            add_issues([item])
            phases.append({"name": name, "status": "failed", "durationSeconds": dur, "message": str(exc)[:400]})
            log.exception("Phase %s failed: %s", name, exc)
            return False, exc

    # ------------------------------------------------------------------ 1. preflight
    emit("preflight", 1, "Checking source file and destination")
    preflight_ok = True
    preflight_issues: list[Issue] = []

    def pf_error(code: str, message: str) -> None:
        nonlocal preflight_ok
        preflight_ok = False
        preflight_issues.append(Issue(code=code, message=message, severity="error", phase="preflight"))

    if not opts.source_path:
        pf_error("SOURCE_MISSING", "No source .ai file was supplied.")
    elif not source.is_file():
        pf_error("SOURCE_MISSING", f"Source file does not exist or is not a file: {source}")
    elif source.suffix.lower() != ".ai":
        pf_error("INVALID_SOURCE_TYPE", f"Source file must be an Adobe Illustrator .ai document: {source}")
    else:
        try:
            stat = source.stat()
            source_meta["sizeBytes"] = int(stat.st_size)
            source_meta["sha256Before"] = _sha256_file(source)
            source_meta["sha256After"] = source_meta["sha256Before"]
        except OSError as exc:
            pf_error("SOURCE_UNREADABLE", f"Cannot read source file {source}: {exc}")

    if opts.output_dir:
        dest_dir = Path(opts.output_dir).expanduser()
        try:
            dest_dir = dest_dir.resolve()
        except OSError:
            dest_dir = dest_dir.absolute()
        target_indd = dest_dir / f"{paths.indd_stem}.indd"
        if dest_dir.exists() and not dest_dir.is_dir():
            pf_error("OUTPUT_DIR_INVALID", f"Output destination exists but is not a folder: {dest_dir}")
        elif target_indd.exists() and not opts.allow_overwrite:
            pf_error(
                "OUTPUT_EXISTS",
                f"Output file already exists and will not be overwritten: {target_indd}. "
                "Choose another destination or explicitly allow overwriting.",
            )
    else:
        target_indd = paths.indd_path

    add_issues(preflight_issues)
    if preflight_issues:
        phases.append({
            "name": "preflight",
            "status": "failed",
            "durationSeconds": round(time.perf_counter() - t_start, 4),
            "message": "; ".join(i.code for i in preflight_issues),
        })
    else:
        phases.append({"name": "preflight", "status": "ok", "durationSeconds": round(time.perf_counter() - t_start, 4), "message": ""})
    emit("preflight", 4, "Preflight passed" if preflight_ok else "Preflight failed")

    extraction_holder: dict[str, Any] = {}
    # ------------------------------------------------------------------ 2. extraction
    if preflight_ok:
        emit("extract", 6, "Connecting to Adobe Illustrator")

        def do_extract() -> None:
            with ComApp("illustrator", progid=opts.illustrator_progid) as ai_app:
                try:
                    env_versions["illustrator"] = ai_app.version()
                except Exception:
                    env_versions["illustrator"] = ""
                emit("extract", 10, "Extracting live objects, text runs and linked assets")
                extraction_holder["outcome"] = extract_with_app(
                    ai_app,
                    source,
                    paths.job_dir,
                    paths.extract_json,
                    paths.assets_dir,
                    artboard_index=opts.artboard_index,
                    image_scale=opts.image_scale,
                    export_images=opts.export_images,
                    asset_prefix=paths.asset_prefix,
                )

        ok, _ = run_phase("extract", do_extract)
        if ok:
            outcome = extraction_holder["outcome"]
            extract_raw = getattr(outcome, "raw", {}) or {}
            extract_summary = dict(extract_raw.get("summary") or {})
            # UNSUPPORTED_OBJECT / TEXT_ON_PATH are repeated with richer messages by the plan.
            add_issues(_raw_issues(extract_raw.get("warnings"), severity="warning", phase="extract",
                                   skip_codes={"UNSUPPORTED_OBJECT", "TEXT_ON_PATH"}))
            add_issues(_raw_issues(extract_raw.get("errors"), severity="error", phase="extract"))
            emit("extract", 28, f"Extracted {extract_summary.get('items', 0)} objects, {extract_summary.get('characters', 0)} characters")
        else:
            emit("extract", 28, "Extraction failed")

    # ------------------------------------------------------------------ 3. plan
    plan_result: PlanResult | None = None
    if preflight_ok and extraction_holder.get("outcome") is not None:
        emit("plan", 30, "Building InDesign import plan")

        def do_plan() -> None:
            nonlocal plan_result
            outcome = extraction_holder["outcome"]
            builder = PlanBuilder(outcome.document, image_root=str(paths.package_dir))
            plan_result = builder.build()
            write_json(paths.plan_json, plan_result.plan)
            plan_stats.update(plan_result.plan.get("stats") or {})

        ok, _ = run_phase("plan", do_plan)
        if ok and plan_result is not None:
            add_issues([Issue(code=i.code, message=i.message, item_id=i.item_id, severity=i.severity, phase="plan")
                        for i in plan_result.issues])
            if plan_result.errors:
                # Missing assets etc. can still yield a partial document; keep going.
                emit("plan", 42, f"Plan built with {len(plan_result.errors)} error(s) and {len(plan_result.warnings)} warning(s)")
            else:
                emit("plan", 42, f"Plan built: {plan_stats.get('textFrames', 0)} text frames, {plan_stats.get('images', 0)} images")
        else:
            emit("plan", 42, "Import plan could not be built")
    elif preflight_ok:
        phases.append({"name": "plan", "status": "skipped", "durationSeconds": 0.0, "message": "Extraction did not produce a document model"})

    # ------------------------------------------------------------------ 4. import
    if plan_result is not None:
        emit("import", 45, "Connecting to Adobe InDesign")

        def do_import() -> None:
            nonlocal import_raw
            with ComApp("indesign", progid=opts.indesign_progid) as id_app:
                try:
                    env_versions["indesign"] = id_app.version()
                except Exception:
                    pass
                emit("import", 50, "Creating native editable InDesign document")
                outcome = import_with_app(
                    id_app,
                    paths.plan_json,
                    paths.indd_path,
                    paths.import_result,
                    paths.job_dir,
                    allow_overwrite=True,
                    log_path=paths.import_log,
                )
                import_raw = outcome.result or {}
                add_issues(_raw_issues(import_raw.get("warnings"), severity="warning", phase="import"))
                add_issues(_raw_issues(import_raw.get("errors"), severity="error", phase="import"))
                emit("import", 72, f"InDesign import finished (ok={outcome.ok})")

        run_phase("import", do_import)

    # ------------------------------------------------------------------ 5. verify + validate
    if plan_result is not None and paths.indd_path.is_file() and paths.indd_path.stat().st_size > 0:
        emit("verify", 74, "Connecting to Adobe InDesign to verify the saved document")

        def do_verify() -> None:
            nonlocal verify_raw, verification_performed
            with ComApp("indesign", progid=opts.indesign_progid) as id_app:
                if not env_versions["indesign"]:
                    try:
                        env_versions["indesign"] = id_app.version()
                    except Exception:
                        pass
                emit("verify", 78, "Re-opening the saved document read-only to read back its contents")
                verify_raw = verify_with_app(
                    id_app,
                    paths.indd_path,
                    paths.verify_result,
                    paths.job_dir,
                    preview_path=paths.preview if opts.export_preview else None,
                )
                verification_performed = True
                add_issues(_raw_issues(verify_raw.get("warnings"), severity="warning", phase="verify"))
                add_issues(_raw_issues(verify_raw.get("errors"), severity="error", phase="verify"))
                emit("verify", 88, "InDesign verification data collected")

        ok, _ = run_phase("verify", do_verify)
        if ok and verification_performed:
            def do_validate() -> None:
                nonlocal validation
                emit("validate", 90, "Comparing InDesign contents, formatting, frames, links and fonts with the source plan")
                validation = validate_conversion(
                    plan_result.plan,
                    import_raw,
                    verify_raw,
                    package_dir=paths.package_dir,
                )
                add_issues([Issue(code=i.code, message=i.message, item_id=i.item_id, severity=i.severity, phase="validation")
                            for i in validation.issues])
                write_json(
                    paths.validation_json,
                    {
                        "ok": validation.ok,
                        "metrics": validation.metrics,
                        "issues": [_issue_dict(i) for i in validation.issues],
                    },
                )
                emit("validate", 93, f"Validation complete ({len(validation.errors)} errors, {len(validation.warnings)} warnings)")

            run_phase("validate", do_validate)
        else:
            phases.append({"name": "validate", "status": "skipped", "durationSeconds": 0.0, "message": "Verification failed"})
    elif plan_result is not None:
        phases.append({"name": "verify", "status": "skipped", "durationSeconds": 0.0, "message": "Import did not produce a document"})
        phases.append({"name": "validate", "status": "skipped", "durationSeconds": 0.0, "message": "No document to validate"})

    # ------------------------------------------------------------------ 6. source integrity
    if source_meta.get("sha256Before") and source.is_file():
        try:
            after = _sha256_file(source)
            source_meta["sha256After"] = after
            if after != source_meta["sha256Before"]:
                source_meta["untouched"] = False
                add_issues([Issue(
                    code="SOURCE_MODIFIED",
                    message="The source .ai file's SHA-256 changed during the conversion. It was not written to by ai-to-id; check whether another application saved over it.",
                    severity="error",
                    phase="finalize",
                )])
        except OSError as exc:
            add_issues([Issue(code="SOURCE_RECHECK_FAILED", message=f"Could not re-read the source file after conversion: {exc}", severity="error", phase="finalize")])

    # ------------------------------------------------------------------ 7. publish
    package_has_indd = paths.indd_path.is_file() and paths.indd_path.stat().st_size > 0
    publish_ok = not publish_required
    if publish_required and dest_dir is not None and target_indd is not None and preflight_ok and package_has_indd:
        emit("publish", 95, f"Publishing package to {dest_dir}")

        def do_publish() -> None:
            nonlocal publish_info, publish_ok
            publish_info = publish_package(
                paths.package_dir,
                dest_dir,
                stem=paths.indd_stem,
                allow_overwrite=opts.allow_overwrite,
            )
            publish_ok = True
            emit("publish", 98, "Package published")

        ok, exc = run_phase("publish", do_publish)
        if not ok:
            publish_ok = False
            publish_error = Issue(
                code=str(getattr(exc, "code", None) or "PUBLISH_FAILED"),
                message=str(exc) or "Publishing failed",
                severity="error",
                phase="publish",
            )
            # run_phase already added an equivalent issue; keep reference for status/report.
        elif paths.preview.is_file():
            # Copy the preview next to the published document for convenience.
            try:
                preview_target = dest_dir / f"{paths.indd_stem}_preview.png"
                _atomic_copy(paths.preview, preview_target, overwrite=True)
                if publish_info is not None:
                    publish_info["previewPath"] = str(preview_target)
            except OSError as exc:
                log.warning("Could not copy preview next to published document: %s", exc)
    elif publish_required and not preflight_ok:
        phases.append({"name": "publish", "status": "skipped", "durationSeconds": 0.0, "message": "Preflight failed"})
    elif publish_required and not package_has_indd:
        phases.append({"name": "publish", "status": "skipped", "durationSeconds": 0.0, "message": "No packaged document to publish"})

    # ------------------------------------------------------------------ 8. status + reports
    status = derive_status(
        issues,
        package_has_indd=package_has_indd,
        publish_required=publish_required,
        publish_ok=publish_ok,
    )

    if publish_required and dest_dir is not None and publish_ok:
        final_output: Path | None = dest_dir / f"{paths.indd_stem}.indd"
        dest_report_json: Path | None = dest_dir / f"{paths.indd_stem}_report.json"
        dest_report_md: Path | None = dest_dir / f"{paths.indd_stem}_report.md"
    else:
        final_output = paths.indd_path if (package_has_indd and not publish_required) else None
        dest_report_json = None
        dest_report_md = None

    def build_report() -> dict[str, Any]:
        vm = validation.metrics if validation is not None else {}
        assets_info: list[dict[str, Any]] = []
        if publish_info is not None:
            assets_info = list(publish_info.get("assets") or [])
        elif paths.assets_dir.is_dir():
            for f in sorted(p for p in paths.assets_dir.rglob("*") if p.is_file()):
                assets_info.append({
                    "relativePath": f.relative_to(paths.package_dir).as_posix(),
                    "path": str(f),
                    "bytes": f.stat().st_size,
                })
        summary = {
            "textFrames": plan_stats.get("textFrames", 0),
            "characters": plan_stats.get("characters", 0),
            "textFramesPlanned": vm.get("textFramesPlanned", plan_stats.get("textFrames", 0)),
            "textFramesVerified": vm.get("textFramesVerified", 0),
            "charactersPlanned": vm.get("charactersPlanned", plan_stats.get("characters", 0)),
            "charactersVerified": vm.get("charactersVerified", 0),
            "charactersMatched": vm.get("charactersMatched", 0),
            "styleMismatchCharacters": vm.get("styleMismatchCharacters", 0),
            "paragraphMismatches": vm.get("paragraphMismatches", 0),
            "allTextExact": bool(vm.get("allTextExact", False)) if validation is not None else False,
            "allFormattingExact": bool(vm.get("allFormattingExact", False)) if validation is not None else False,
            "maxBaselineDriftPt": vm.get("maxBaselineDriftPt", 0.0),
            "maxFrameGeometryDriftPt": vm.get("maxFrameGeometryDriftPt", 0.0),
            "overflows": vm.get("overflows", []),
            "imagesPlanned": vm.get("imagesPlanned", plan_stats.get("images", 0)),
            "linksVerified": vm.get("linksVerified", 0),
            "linkStatuses": vm.get("linkStatuses", []),
            "itemCounts": vm.get("itemCounts", {}),
            "verificationPerformed": verification_performed,
            "planStats": dict(plan_stats),
            "extractSummary": dict(extract_summary),
            "missingFonts": list(import_raw.get("missingFonts") or []),
            "fontsResolved": list(import_raw.get("fontsResolved") or []),
            "importCounts": dict(import_raw.get("counts") or {}),
            "links": list(verify_raw.get("links") or []),
            "documentFonts": list(verify_raw.get("documentFonts") or []),
        }
        published = bool(publish_info and publish_info.get("published"))
        return {
            "schemaVersion": SCHEMA_VERSION,
            "reportType": "ai-to-id-conversion-report",
            "generator": {"application": APP_NAME, "version": APP_VERSION, "component": "conversion.pipeline"},
            "jobId": job_id,
            "status": status,
            "statusExplanation": STATUS_EXPLANATIONS.get(status, ""),
            "startedAt": started_at,
            "finishedAt": _utc_now(),
            "durationSeconds": round(time.perf_counter() - t_start, 4),
            "source": dict(source_meta),
            "options": opts.to_dict(),
            "environment": dict(env_versions),
            "output": {
                "inddPath": str(final_output) if final_output else None,
                "plannedInddPath": str(target_indd) if target_indd else None,
                "published": published,
                "publishRequested": publish_required,
                "publishOk": bool(publish_ok),
                "packageDir": str(paths.package_dir),
                "packageInddPath": str(paths.indd_path) if package_has_indd else None,
                "assetsDir": str(paths.assets_dir),
                "assets": assets_info,
                "previewPath": str(publish_info.get("previewPath")) if publish_info and publish_info.get("previewPath") else (str(paths.preview) if paths.preview.is_file() else None),
                "workspacePreviewPath": str(paths.preview) if paths.preview.is_file() else None,
                "reportJsonPath": str(dest_report_json) if (dest_report_json and published) else str(paths.report_json),
                "reportMarkdownPath": str(dest_report_md) if (dest_report_md and published) else str(paths.report_md),
                "workspaceReportJson": str(paths.report_json),
                "workspaceReportMarkdown": str(paths.report_md),
            },
            "phases": list(phases),
            "summary": summary,
            "issues": [_issue_dict(i) for i in issues],
            "issueCounts": {
                "errors": sum(1 for i in issues if i.severity == "error"),
                "warnings": sum(1 for i in issues if i.severity == "warning"),
                "info": sum(1 for i in issues if i.severity == "info"),
            },
            "artifacts": {
                "jobDir": str(paths.job_dir),
                "extractJson": str(paths.extract_json) if paths.extract_json.is_file() else None,
                "planJson": str(paths.plan_json) if paths.plan_json.is_file() else None,
                "importResultJson": str(paths.import_result) if paths.import_result.is_file() else None,
                "verifyResultJson": str(paths.verify_result) if paths.verify_result.is_file() else None,
                "validationJson": str(paths.validation_json) if paths.validation_json.is_file() else None,
                "importLog": str(paths.import_log) if paths.import_log.is_file() else None,
            },
        }

    report = build_report()
    try:
        # The report itself refers to the destination report paths; write the
        # workspace copy first, then publish the same bytes to the destination.
        write_json(paths.report_json, report)
        md_text = render_markdown_report(report)
        write_text_atomic(paths.report_md, md_text, encoding="utf-8")
        if publish_required and publish_ok and dest_dir is not None and dest_report_json is not None and dest_report_md is not None:
            _atomic_copy(paths.report_json, dest_report_json, overwrite=True)
            _atomic_copy(paths.report_md, dest_report_md, overwrite=True)
    except OSError as exc:
        log.exception("Could not write conversion reports")
        add_issues([Issue(code="REPORT_WRITE_FAILED", message=f"Could not write conversion report: {exc}", severity="warning", phase="report")])
        # Rebuild status after a report-only warning (never turns a failure into a success).
        status = derive_status(issues, package_has_indd=package_has_indd, publish_required=publish_required, publish_ok=publish_ok)
        report = build_report()
        try:
            _write_reports(paths, report)
            if publish_required and publish_ok and dest_dir is not None and dest_report_json is not None and dest_report_md is not None:
                _atomic_copy(paths.report_json, dest_report_json, overwrite=True)
                _atomic_copy(paths.report_md, dest_report_md, overwrite=True)
        except OSError:
            log.exception("Could not rewrite conversion reports")

    emit("report", 100, f"Finished with status {status}")
    duration = round(time.perf_counter() - t_start, 4)
    output_path_str = str(final_output) if final_output is not None else None
    report_json_path = str(dest_report_json) if (dest_report_json and publish_ok and publish_required and dest_report_json.exists()) else str(paths.report_json)
    report_md_path = str(dest_report_md) if (dest_report_md and publish_ok and publish_required and dest_report_md.exists()) else str(paths.report_md)
    return ConversionResult(
        status=status,
        job_id=job_id,
        source_path=str(source),
        output_path=output_path_str,
        package_dir=str(paths.package_dir),
        workspace_dir=str(paths.job_dir),
        report_json=report_json_path,
        report_markdown=report_md_path,
        issues=list(issues),
        report=report,
        duration_s=duration,
        published=bool(publish_info and publish_info.get("published") and publish_required),
    )
