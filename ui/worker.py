"""Background workers so Adobe COM work never blocks the Qt event loop."""
from __future__ import annotations

import logging
from typing import Any

from PySide6.QtCore import QThread, Signal

from conversion.analysis import AnalysisResult, analyze_ai
from conversion.pipeline import ConversionOptions, ConversionResult, convert_ai_to_indd

log = logging.getLogger(__name__)


class ConversionWorker(QThread):
    progress = Signal(str, float, str)
    result_ready = Signal(object)
    failed = Signal(str)

    def __init__(self, options: ConversionOptions, parent: Any = None) -> None:
        super().__init__(parent)
        self.options = options

    def run(self) -> None:  # noqa: D401 - QThread entry point
        try:
            result: ConversionResult = convert_ai_to_indd(
                self.options,
                progress=lambda phase, pct, msg: self.progress.emit(phase, float(pct), str(msg)),
            )
            self.result_ready.emit(result)
        except Exception as exc:  # programming/environment failure boundary
            log.exception("Conversion worker crashed")
            self.failed.emit(str(exc) or type(exc).__name__)


class AnalysisWorker(QThread):
    progress = Signal(str, float, str)
    result_ready = Signal(object)
    failed = Signal(str)

    def __init__(
        self,
        source_path: str,
        workspace_root: str,
        output_dir: str | None = None,
        artboard_index: int = 0,
        parent: Any = None,
    ) -> None:
        super().__init__(parent)
        self.source_path = source_path
        self.workspace_root = workspace_root
        self.output_dir = output_dir
        self.artboard_index = artboard_index

    def run(self) -> None:  # noqa: D401
        try:
            result: AnalysisResult = analyze_ai(
                self.source_path,
                workspace_root=self.workspace_root,
                output_dir=self.output_dir,
                artboard_index=self.artboard_index,
                export_images=False,
                progress=lambda phase, pct, msg: self.progress.emit(phase, float(pct), str(msg)),
            )
            self.result_ready.emit(result)
        except Exception as exc:
            log.exception("Analysis worker crashed")
            self.failed.emit(str(exc) or type(exc).__name__)
