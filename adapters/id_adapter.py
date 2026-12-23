"""InDesign import / verification adapters (Python side).

Runs ``adapters/indesign/import_id.jsx`` to build the native document and
``adapters/indesign/verify_id.jsx`` to re-open the result read-only and report
what InDesign actually stored (text, formatting, geometry, links, layers).
"""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from app import paths as app_paths
from core.jsonio import JsonIoError, read_json

from .com import AdapterError, ComApp, ScriptFailedError

log = logging.getLogger(__name__)


class OutputExistsError(AdapterError):
    """The destination .indd already exists and overwriting was not allowed."""

    def __init__(self, path: str | Path) -> None:
        super().__init__(
            f"Output file already exists and will not be overwritten: {path}",
            code="OUTPUT_EXISTS",
            details={"output": str(path)},
        )


@dataclass
class ImportOutcome:
    result: dict[str, Any] = field(default_factory=dict)
    return_value: str = ""
    duration_s: float = 0.0
    output_path: str = ""

    @property
    def ok(self) -> bool:
        return bool(self.result.get("ok"))


def _scripts_dir() -> Path:
    return app_paths.adapters_dir() / "indesign"


def _read_result(result_path: Path, code: str, ret: str) -> dict[str, Any]:
    if not result_path.is_file() or result_path.stat().st_size == 0:
        raise ScriptFailedError(
            f"InDesign did not write its result file (script returned {ret!r}).",
            code=code,
            details={"return": ret},
        )
    try:
        raw = read_json(result_path)
    except JsonIoError as exc:
        raise ScriptFailedError(f"InDesign result file is invalid: {exc}", code=code + "_INVALID") from exc
    if not isinstance(raw, dict):
        raise ScriptFailedError("InDesign result file is not a JSON object.", code=code + "_INVALID")
    return raw


def import_with_app(
    app: ComApp,
    plan_path: str | Path,
    output_path: str | Path,
    result_path: str | Path,
    work_dir: str | Path,
    *,
    allow_overwrite: bool = False,
    log_path: str | Path | None = None,
) -> ImportOutcome:
    """Run the import plan with an already-connected InDesign session."""
    plan = Path(plan_path).resolve()
    output = Path(output_path).resolve()
    result = Path(result_path).resolve()
    work = Path(work_dir).resolve()
    jsx = _scripts_dir() / "import_id.jsx"

    if not plan.is_file():
        raise AdapterError(f"Import plan does not exist: {plan}", code="PLAN_MISSING")
    if not jsx.is_file():
        raise AdapterError(f"InDesign import script is missing: {jsx}", code="ADAPTER_SCRIPT_MISSING")
    if output.exists() and not allow_overwrite:
        raise OutputExistsError(output)

    work.mkdir(parents=True, exist_ok=True)
    output.parent.mkdir(parents=True, exist_ok=True)
    if result.exists():
        result.unlink()

    cfg = {
        "planPath": str(plan),
        "outputPath": str(output),
        "resultPath": str(result),
        "allowOverwrite": bool(allow_overwrite),
        "logPath": str(Path(log_path).resolve()) if log_path else "",
    }
    runner = work / "_run_import_id.jsx"
    t0 = time.perf_counter()
    ret = app.run_jsx(jsx, cfg, runner)
    duration = time.perf_counter() - t0

    raw = _read_result(result, "IMPORT_RESULT_MISSING", ret)
    outcome = ImportOutcome(result=raw, return_value=ret, duration_s=duration, output_path=str(output))
    if not raw.get("ok"):
        errors = raw.get("errors") or []
        if not output.is_file() or output.stat().st_size <= 0:
            detail = "; ".join(
                f"{e.get('code', 'ERROR')}: {e.get('message', '')}" for e in errors if isinstance(e, dict)
            ) or "unknown import error"
            raise ScriptFailedError(
                f"InDesign import failed: {detail}",
                code="IMPORT_FAILED",
                details={"return": ret, "result": raw},
            )
        # Some objects could not be imported, but InDesign still produced a
        # document. Return the outcome (ok=False) so the caller can report a
        # PARTIAL conversion instead of discarding the usable output.
        return outcome
    if not output.is_file() or output.stat().st_size <= 0:
        raise ScriptFailedError(
            "InDesign reported success but the output .indd is missing or empty.",
            code="IMPORT_OUTPUT_MISSING",
            details={"output": str(output), "return": ret, "result": raw},
        )
    return outcome


def import_plan(
    plan_path: str | Path,
    output_path: str | Path,
    result_path: str | Path,
    work_dir: str | Path,
    *,
    allow_overwrite: bool = False,
    log_path: str | Path | None = None,
    progid: str | None = None,
) -> ImportOutcome:
    with ComApp("indesign", progid=progid) as app:
        return import_with_app(
            app, plan_path, output_path, result_path, work_dir,
            allow_overwrite=allow_overwrite, log_path=log_path,
        )


def verify_with_app(
    app: ComApp,
    indd_path: str | Path,
    result_path: str | Path,
    work_dir: str | Path,
    *,
    preview_path: str | Path | None = None,
) -> dict[str, Any]:
    """Open the output .indd read-only in InDesign and dump its real contents."""
    indd = Path(indd_path).resolve()
    result = Path(result_path).resolve()
    work = Path(work_dir).resolve()
    jsx = _scripts_dir() / "verify_id.jsx"
    if not indd.is_file():
        raise AdapterError(f"Document to verify does not exist: {indd}", code="INDD_MISSING")
    if not jsx.is_file():
        raise AdapterError(f"InDesign verify script is missing: {jsx}", code="ADAPTER_SCRIPT_MISSING")
    work.mkdir(parents=True, exist_ok=True)
    if result.exists():
        result.unlink()

    cfg = {
        "inputPath": str(indd),
        "resultPath": str(result),
        "previewPath": str(Path(preview_path).resolve()) if preview_path else "",
    }
    runner = work / "_run_verify_id.jsx"
    ret = app.run_jsx(jsx, cfg, runner)
    raw = _read_result(result, "VERIFY_RESULT_MISSING", ret)
    if not raw.get("ok"):
        errors = raw.get("errors") or []
        detail = "; ".join(str(e.get("message", e)) for e in errors if isinstance(e, dict)) or "verification failed"
        raise ScriptFailedError(
            f"InDesign verification failed: {detail}",
            code="VERIFY_FAILED",
            details={"return": ret, "result": raw},
        )
    return raw


def verify_indd(
    indd_path: str | Path,
    result_path: str | Path,
    work_dir: str | Path,
    *,
    preview_path: str | Path | None = None,
    progid: str | None = None,
) -> dict[str, Any]:
    with ComApp("indesign", progid=progid) as app:
        return verify_with_app(app, indd_path, result_path, work_dir, preview_path=preview_path)


def list_fonts(result_path: str | Path, work_dir: str | Path, *, progid: str | None = None) -> dict[str, Any]:
    """Return the fonts installed for InDesign (for analysis / font coverage)."""
    result = Path(result_path).resolve()
    work = Path(work_dir).resolve()
    jsx = _scripts_dir() / "list_fonts.jsx"
    if result.exists():
        result.unlink()
    work.mkdir(parents=True, exist_ok=True)
    with ComApp("indesign", progid=progid) as app:
        ret = app.run_jsx(jsx, {"resultPath": str(result)}, work / "_run_list_fonts.jsx")
        raw = _read_result(result, "FONTS_RESULT_MISSING", ret)
    if not raw.get("ok"):
        raise ScriptFailedError(
            f"Could not list InDesign fonts: {raw.get('error', 'unknown error')}",
            code="FONTS_FAILED",
            details={"return": ret},
        )
    return raw
