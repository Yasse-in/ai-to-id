"""ai-to-id entry point.

Modes:
  python main.py                                   launch the desktop UI
  python main.py --convert SOURCE.ai --output DIR  headless conversion + reports
  python main.py --smoke-test                      build the window and exit (packaging smoke test)
"""
from __future__ import annotations

import argparse
import logging
import os
import sys
import tempfile
from pathlib import Path

from app import APP_NAME, __version__
from app import logging_setup
from app.config import AppConfig, RecentStore


def _run_cli_convert(args: argparse.Namespace) -> int:
    from conversion.pipeline import ConversionOptions, convert_ai_to_indd

    cfg = AppConfig.load()
    logging_setup.setup_logging("DEBUG" if args.verbose else cfg.log_level)

    def _progress(phase: str, pct: float, msg: str) -> None:
        print(f"[{pct:5.1f}%] {phase}: {msg}", flush=True)

    result = convert_ai_to_indd(
        ConversionOptions(
            source_path=args.convert,
            output_dir=args.output,
            workspace_root=args.workspace or cfg.workspace_dir,
            allow_overwrite=bool(args.overwrite),
            image_scale=int(args.image_scale),
            export_images=not args.no_images,
            export_preview=not args.no_preview,
        ),
        progress=_progress,
    )
    print(f"STATUS: {result.status}")
    if result.output_path:
        print(f"OUTPUT: {result.output_path}")
    if result.report_json:
        print(f"REPORT: {result.report_json}")
    if result.report_markdown:
        print(f"REPORT_MD: {result.report_markdown}")
    for issue in result.issues:
        print(f"  {issue.severity.upper()} [{issue.phase}] {issue.code}: {issue.message}")
    if result.status in ("SUCCESS", "SUCCESS WITH WARNINGS"):
        return 0
    if result.status == "PARTIAL":
        return 2
    return 1


def _run_smoke_test(lang: str | None) -> int:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication

    from ui.main_window import MainWindow

    app = QApplication(sys.argv[:1])
    app.setStyle("Fusion")
    # Isolated temporary config/workspace so smoke tests never touch the user's
    # settings or create runtime folders next to the executable.
    with tempfile.TemporaryDirectory(prefix="ai-to-id-smoke-") as tmp:
        base = Path(tmp)
        cfg = AppConfig(
            workspace_dir=str(base / "workspace"),
            default_output_dir=str(base / "out"),
            language=lang if lang in ("en", "ar") else "en",
        )
        win = MainWindow(cfg, RecentStore(path=base / "recent.json", limit=4))
        win.show()
        QTimer.singleShot(600, app.quit)
        app.exec()
        smoke_lang = win.lang
        win.close()
    print(f"AI_TO_ID_UI_SMOKE_OK lang={smoke_lang} version={__version__}", flush=True)
    return 0


def _run_gui() -> int:
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication

    from ui.i18n import layout_direction
    from ui.main_window import MainWindow
    from ui.theme import app_icon, build_stylesheet

    cfg = AppConfig.load()
    logging_setup.setup_logging(cfg.log_level)
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setOrganizationName(APP_NAME)
    app.setApplicationVersion(__version__)
    app.setStyle("Fusion")
    app.setWindowIcon(app_icon())
    app.setLayoutDirection(layout_direction(cfg.language))
    app.setStyleSheet(build_stylesheet())
    win = MainWindow(cfg)
    win.show()
    return app.exec()


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    parser = argparse.ArgumentParser(prog="ai-to-id", description="ai-to-id — Adobe Illustrator to Adobe InDesign Conversion Studio")
    parser.add_argument("--version", action="version", version=f"{APP_NAME} {__version__}")
    parser.add_argument("--convert", metavar="SOURCE.ai", help="headless conversion of one .ai file")
    parser.add_argument("--output", metavar="DIR", help="destination folder for --convert")
    parser.add_argument("--workspace", metavar="DIR", help="workspace root override for --convert")
    parser.add_argument("--overwrite", action="store_true", help="allow replacing an existing destination .indd (default: never)")
    parser.add_argument("--image-scale", type=int, default=200, help="raster export scale percent (50-600, default 200)")
    parser.add_argument("--no-images", action="store_true", help="do not export image assets")
    parser.add_argument("--no-preview", action="store_true", help="do not render a preview PNG")
    parser.add_argument("--verbose", action="store_true", help="debug logging in CLI mode")
    parser.add_argument("--smoke-test", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--lang", choices=["en", "ar"], help=argparse.SUPPRESS)
    args = parser.parse_args(argv)

    if args.convert:
        if not args.output:
            parser.error("--convert requires --output DIR")
        return _run_cli_convert(args)
    if args.smoke_test:
        return _run_smoke_test(args.lang)
    return _run_gui()


if __name__ == "__main__":
    sys.exit(main())
