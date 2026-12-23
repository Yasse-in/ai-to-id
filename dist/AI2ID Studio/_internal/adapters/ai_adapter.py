"""Illustrator extraction adapter (Python side).

Runs ``adapters/illustrator/extract_ai.jsx`` through COM and validates the
JSON intermediate document it writes. The source .ai is opened read-only in
practice: the JSX closes it with ``SaveOptions.DONOTSAVECHANGES`` and never
calls save on it.
"""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from app import paths as app_paths
from core.jsonio import JsonIoError, read_json
from core.models import AiDocument

from .com import AdapterError, ComApp, ScriptFailedError

log = logging.getLogger(__name__)


@dataclass
class ExtractionOutcome:
    document: AiDocument
    raw: dict[str, Any] = field(default_factory=dict)
    return_value: str = ""
    duration_s: float = 0.0
    output_json: str = ""
    assets_dir: str = ""


def extractor_script() -> Path:
    return app_paths.adapters_dir() / "illustrator" / "extract_ai.jsx"


def extract_with_app(
    app: ComApp,
    source_path: str | Path,
    work_dir: str | Path,
    output_json: str | Path,
    assets_dir: str | Path,
    *,
    artboard_index: int = 0,
    image_scale: int = 200,
    export_images: bool = True,
    asset_prefix: str = "",
) -> ExtractionOutcome:
    """Run the extractor on an already-connected Illustrator COM session."""
    source = Path(source_path).resolve()
    work = Path(work_dir).resolve()
    out_json = Path(output_json).resolve()
    assets = Path(assets_dir).resolve()

    if not source.is_file():
        raise AdapterError(f"Source file does not exist: {source}", code="SOURCE_MISSING")
    work.mkdir(parents=True, exist_ok=True)
    assets.mkdir(parents=True, exist_ok=True)
    # Never trust a stale intermediate from a previous run.
    if out_json.exists():
        out_json.unlink()

    jsx = extractor_script()
    if not jsx.is_file():
        raise AdapterError(f"Extractor script is missing: {jsx}", code="ADAPTER_SCRIPT_MISSING")

    cfg = {
        "sourcePath": str(source),
        "outputPath": str(out_json),
        "assetsDir": str(assets),
        "artboard": int(artboard_index),
        "imageScale": int(image_scale),
        "exportImages": bool(export_images),
        "assetPrefix": str(asset_prefix or ""),
    }
    runner = work / "_run_extract_ai.jsx"
    t0 = time.perf_counter()
    ret = app.run_jsx(jsx, cfg, runner)
    duration = time.perf_counter() - t0

    if not out_json.is_file() or out_json.stat().st_size == 0:
        raise ScriptFailedError(
            f"Illustrator did not produce an extraction file (script returned {ret!r}).",
            code="EXTRACTION_OUTPUT_MISSING",
            details={"return": ret, "source": str(source)},
        )
    try:
        raw = read_json(out_json)
    except JsonIoError as exc:
        raise ScriptFailedError(
            f"Extraction file written by Illustrator is not valid UTF-8 JSON: {exc}",
            code="EXTRACTION_OUTPUT_INVALID",
            details={"return": ret},
        ) from exc
    if not isinstance(raw, dict):
        raise ScriptFailedError("Extraction output is not a JSON object.", code="EXTRACTION_OUTPUT_INVALID")

    if not raw.get("ok"):
        errors = raw.get("errors") or []
        detail = "; ".join(str(e.get("message", e)) for e in errors if isinstance(e, dict)) or "unknown extraction error"
        raise ScriptFailedError(
            f"Illustrator extraction failed: {detail}",
            code="EXTRACTION_FAILED",
            details={"return": ret, "errors": errors},
        )

    try:
        doc = AiDocument.from_dict(raw)
    except Exception as exc:  # malformed structure from the adapter
        raise ScriptFailedError(
            f"Extraction output could not be parsed into the document model: {exc}",
            code="EXTRACTION_MODEL_INVALID",
            details={"return": ret},
        ) from exc

    return ExtractionOutcome(
        document=doc,
        raw=raw,
        return_value=ret,
        duration_s=duration,
        output_json=str(out_json),
        assets_dir=str(assets),
    )


def extract_illustrator(
    source_path: str | Path,
    work_dir: str | Path,
    output_json: str | Path,
    assets_dir: str | Path,
    *,
    artboard_index: int = 0,
    image_scale: int = 200,
    export_images: bool = True,
    asset_prefix: str = "",
    progid: str | None = None,
) -> ExtractionOutcome:
    """Connect to Illustrator, extract, and disconnect (thread-safe usage)."""
    with ComApp("illustrator", progid=progid) as app:
        return extract_with_app(
            app, source_path, work_dir, output_json, assets_dir,
            artboard_index=artboard_index, image_scale=image_scale, export_images=export_images,
            asset_prefix=asset_prefix,
        )
