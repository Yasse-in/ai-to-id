"""AI2ID Studio main window and application controller."""
from __future__ import annotations

import logging
from datetime import datetime
from pathlib import Path
from typing import Any

from PySide6.QtCore import Qt, QUrl, QSize
from PySide6.QtGui import QDesktopServices, QDragEnterEvent, QDropEvent, QIcon
from PySide6.QtWidgets import (
    QApplication,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QSizePolicy,
    QStackedWidget,
    QStatusBar,
    QVBoxLayout,
    QWidget,
)

from app import APP_NAME, __version__ as APP_VERSION
from app import logging_setup
from app.config import LOG_LEVELS, LANGUAGES, AppConfig, RecentEntry, RecentStore
from conversion.analysis import AnalysisResult
from conversion.pipeline import ConversionOptions, ConversionResult, STATUS_FAILED

from .i18n import display_status, layout_direction, t
from .pages import AnalysisPage, ConversionPage, HomePage, ResultsPage, SettingsPage
from .theme import BRAND_DARK, BRAND_PINK, app_icon, build_stylesheet
from .worker import AnalysisWorker, ConversionWorker

log = logging.getLogger(__name__)

NAV_KEYS = ("home", "analysis", "conversion", "results", "settings")


class MainWindow(QMainWindow):
    def __init__(self, config: AppConfig | None = None, recent_store: RecentStore | None = None) -> None:
        super().__init__()
        self.config = config or AppConfig.load()
        self.lang = self.config.language if self.config.language in LANGUAGES else "en"
        self.recent = recent_store or RecentStore(limit=max(3, int(getattr(self.config, "max_recent", 8) or 8)))
        self.source_path: str = ""
        self.output_dir: str = str(getattr(self.config, "default_output_dir", "") or "")
        self.analysis_result: AnalysisResult | None = None
        self.conversion_result: ConversionResult | None = None
        self._worker: AnalysisWorker | ConversionWorker | None = None
        self._busy = False
        self._busy_kind = ""

        self.setWindowTitle(t(self.lang, "window_title", app=APP_NAME))
        self.setWindowIcon(app_icon())
        self.setMinimumSize(1120, 740)
        self.resize(1280, 820)
        self.setAcceptDrops(True)
        app = QApplication.instance()
        if app is not None:
            app.setStyleSheet(build_stylesheet())
            app.setWindowIcon(app_icon())

        central = QWidget()
        central.setObjectName("Root")
        self.setCentralWidget(central)
        root = QHBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # ---------------- sidebar
        self.sidebar = QFrame()
        self.sidebar.setObjectName("Sidebar")
        self.sidebar.setFixedWidth(238)
        sb = QVBoxLayout(self.sidebar)
        sb.setContentsMargins(16, 22, 16, 16)
        sb.setSpacing(8)

        brand_row = QHBoxLayout()
        brand_row.setSpacing(10)
        logo = QLabel()
        logo.setPixmap(app_icon(46).pixmap(46, 46))
        logo.setFixedSize(46, 46)
        brand_text = QVBoxLayout()
        brand_text.setSpacing(0)
        self.brand_title = QLabel(APP_NAME)
        self.brand_title.setObjectName("BrandTitle")
        self.brand_tagline = QLabel()
        self.brand_tagline.setObjectName("BrandTagline")
        brand_text.addWidget(self.brand_title)
        brand_text.addWidget(self.brand_tagline)
        brand_row.addWidget(logo)
        brand_row.addLayout(brand_text, 1)
        sb.addLayout(brand_row)
        sb.addSpacing(16)

        self.nav_buttons: dict[str, QPushButton] = {}
        for key in NAV_KEYS:
            btn = QPushButton()
            btn.setObjectName("NavButton")
            btn.setCheckable(True)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda _=False, k=key: self.show_page(k))
            sb.addWidget(btn)
            self.nav_buttons[key] = btn
        sb.addStretch(1)

        self.footer_note = QLabel()
        self.footer_note.setObjectName("BrandTagline")
        self.footer_note.setWordWrap(True)
        sb.addWidget(self.footer_note)
        sb.addSpacing(6)
        self.lang_btn = QPushButton()
        self.lang_btn.setObjectName("LangButton")
        self.lang_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.lang_btn.clicked.connect(self.toggle_language)
        sb.addWidget(self.lang_btn)
        self.version_label = QLabel()
        self.version_label.setObjectName("SidebarVersion")
        self.version_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        sb.addWidget(self.version_label)

        # ---------------- pages
        self.stack = QStackedWidget()
        self.home_page = HomePage(self, self.lang)
        self.analysis_page = AnalysisPage(self, self.lang)
        self.conversion_page = ConversionPage(self, self.lang)
        self.results_page = ResultsPage(self, self.lang)
        self.settings_page = SettingsPage(self, self.lang)
        self.pages: dict[str, QWidget] = {
            "home": self.home_page,
            "analysis": self.analysis_page,
            "conversion": self.conversion_page,
            "results": self.results_page,
            "settings": self.settings_page,
        }
        for key in NAV_KEYS:
            self.stack.addWidget(self.pages[key])

        root.addWidget(self.sidebar)
        root.addWidget(self.stack, 1)

        self.setStatusBar(QStatusBar(self))
        self.setStyleSheet("")

        # ---------------- initial state
        self.settings_page.load_config(self.config)
        self.conversion_page.apply_defaults(self.config)
        self.home_page.set_output(self.output_dir)
        self.home_page.set_source("")
        self.conversion_page.set_context("", self.output_dir)
        self.refresh_recent()
        self.set_language(self.lang, persist=False)
        self.show_page("home")
        self._set_busy(False)
        self.statusBar().showMessage(t(self.lang, "status_ready"))

    # ================================================================== navigation
    def show_page(self, key: str) -> None:
        if key not in self.pages:
            return
        self.stack.setCurrentWidget(self.pages[key])
        for k, btn in self.nav_buttons.items():
            btn.setChecked(k == key)
        if key == "conversion":
            self._sync_conversion_context()
        self.statusBar().showMessage(t(self.lang, "status_ready"))

    def _sync_conversion_context(self) -> None:
        self.conversion_page.set_context(self.source_path, self.output_dir)

    # ================================================================== language
    def toggle_language(self) -> None:
        new_lang = "ar" if self.lang == "en" else "en"
        self.set_language(new_lang, persist=True)

    def set_language(self, lang: str, *, persist: bool = True) -> None:
        if lang not in LANGUAGES:
            lang = "en"
        self.lang = lang
        app = QApplication.instance()
        if app is not None:
            app.setLayoutDirection(layout_direction(lang))
        self.setWindowTitle(t(lang, "window_title", app=APP_NAME))
        self.brand_tagline.setText(t(lang, "app_tagline"))
        self.footer_note.setText(t(lang, "footer_note"))
        self.version_label.setText(t(lang, "version", version=APP_VERSION))
        self.lang_btn.setText(t(lang, "language_toggle"))
        for key, btn in self.nav_buttons.items():
            btn.setText(t(lang, f"nav_{key}"))
            btn.setStyleSheet(f"text-align: {'right' if lang == 'ar' else 'left'};")
        for page in (self.home_page, self.analysis_page, self.conversion_page, self.results_page, self.settings_page):
            page.lang = lang
            page.retranslate()
        # reflect language in settings combo without changing user's pending edits elsewhere
        idx = self.settings_page.language_combo.findData(lang)
        if idx >= 0 and self.settings_page.language_combo.currentIndex() != idx:
            self.settings_page.language_combo.setCurrentIndex(idx)
        self.config.language = lang
        if persist:
            self.config.save()
        self.refresh_recent()
        self._set_busy(self._busy)

    # ================================================================== source / output
    def browse_source(self) -> None:
        if self._busy:
            return
        start_dir = str(Path(self.source_path).parent) if self.source_path else str(Path.home())
        path, _ = QFileDialog.getOpenFileName(self, t(self.lang, "choose_ai"), start_dir, t(self.lang, "ai_filter"))
        if path:
            self.set_source(path)

    def set_source(self, path: str) -> None:
        if self._busy:
            return
        path = str(path or "")
        if path and Path(path).suffix.lower() != ".ai":
            QMessageBox.warning(self, t(self.lang, "dialog_error"), t(self.lang, "invalid_source_type"))
            return
        if path and not Path(path).is_file():
            QMessageBox.warning(self, t(self.lang, "dialog_error"), t(self.lang, "source_none"))
            return
        self.source_path = path
        self.analysis_result = None
        self.home_page.set_source(path)
        self.conversion_page.set_context(self.source_path, self.output_dir)
        self.analysis_page.show_result(None)
        self.analysis_page.run_btn.setText(t(self.lang, "analysis_run"))
        if path:
            self.statusBar().showMessage(t(self.lang, "status_source_set", name=Path(path).name))
        else:
            self.statusBar().showMessage(t(self.lang, "status_no_source"))
        self._set_busy(self._busy)

    def browse_output(self) -> None:
        if self._busy:
            return
        start = self.output_dir if self.output_dir and Path(self.output_dir).is_dir() else str(Path.home())
        chosen = QFileDialog.getExistingDirectory(self, t(self.lang, "choose_folder"), start)
        if chosen:
            self.set_output_dir(chosen)

    def set_output_dir(self, path: str) -> None:
        self.output_dir = str(path or "").strip()
        self.config.default_output_dir = self.output_dir or self.config.default_output_dir
        self.home_page.set_output(self.output_dir)
        self.conversion_page.set_context(self.source_path, self.output_dir)
        if self.output_dir:
            self.statusBar().showMessage(t(self.lang, "status_folder_set", path=self.output_dir))
        self._set_busy(self._busy)

    # ================================================================== recent
    def refresh_recent(self) -> None:
        entries = [e.to_dict() for e in self.recent.entries]
        self.home_page.set_recent(entries)

    def clear_recent(self) -> None:
        if self._busy:
            return
        self.recent.clear()
        self.refresh_recent()
        self.statusBar().showMessage(t(self.lang, "recent_cleared"))

    def load_recent(self, entry: dict[str, Any]) -> None:
        src = str(entry.get("source_path", ""))
        if src and Path(src).is_file():
            self.set_source(src)
            self.show_page("home")
        else:
            QMessageBox.warning(self, t(self.lang, "dialog_error"), t(self.lang, "source_none"))

    # ================================================================== busy state
    def is_busy(self) -> bool:
        return self._busy

    def _set_busy(self, busy: bool, kind: str = "") -> None:
        self._busy = bool(busy)
        self._busy_kind = kind if busy else ""
        has_source = bool(self.source_path)
        self.home_page.set_busy(self._busy)
        self.analysis_page.run_btn.setEnabled(not self._busy and has_source)
        self.analysis_page.proceed_btn.setEnabled(not self._busy and has_source)
        self.conversion_page.start_btn.setEnabled(not self._busy and has_source)
        for w in (self.conversion_page.scale_spin, self.conversion_page.export_images_cb,
                  self.conversion_page.export_preview_cb, self.conversion_page.allow_overwrite_cb):
            w.setEnabled(not self._busy)
        if self._busy:
            self.statusBar().showMessage(t(self.lang, "status_busy"))
        elif not self.statusBar().currentMessage():
            self.statusBar().showMessage(t(self.lang, "status_ready"))

    def _finish_worker(self) -> None:
        w = self._worker
        self._worker = None
        if w is not None:
            try:
                w.quit()
                w.wait(4000)
                w.deleteLater()
            except Exception:
                log.debug("worker cleanup issue", exc_info=True)

    # ================================================================== analysis
    def start_analysis(self) -> None:
        if self._busy:
            return
        if not self.source_path:
            QMessageBox.information(self, t(self.lang, "dialog_info"), t(self.lang, "not_ready"))
            return
        self.show_page("analysis")
        self._set_busy(True, "analysis")
        self.analysis_page.set_running(True)
        self._set_busy(True, "analysis")
        worker = AnalysisWorker(
            self.source_path,
            self.config.workspace_dir,
            output_dir=self.output_dir or None,
            parent=self,
        )
        worker.progress.connect(self.analysis_page.set_progress)
        worker.result_ready.connect(self._on_analysis_ready)
        worker.failed.connect(lambda msg: self._on_worker_failed("analysis", msg))
        self._worker = worker
        worker.start()

    def _on_analysis_ready(self, result: AnalysisResult) -> None:
        self._finish_worker()
        self.analysis_result = result
        self.analysis_page._running = False
        self.analysis_page.set_running(False)
        self.analysis_page.progress_row.setVisible(False)
        self.analysis_page.show_result(result)
        self._set_busy(False)
        if result.ok:
            self.statusBar().showMessage(t(self.lang, "status_analysis_ok", name=Path(self.source_path).name))
        else:
            self.statusBar().showMessage(t(self.lang, "analysis_failed"))

    # ================================================================== conversion
    def convert_now(self) -> None:
        if self._busy:
            return
        if not self.source_path:
            QMessageBox.information(self, t(self.lang, "dialog_info"), t(self.lang, "not_ready"))
            return
        if not self.output_dir:
            self.browse_output()
            if not self.output_dir:
                return
        self.show_page("conversion")
        self.start_conversion()

    def start_conversion(self) -> None:
        if self._busy:
            return
        if not self.source_path:
            QMessageBox.information(self, t(self.lang, "dialog_info"), t(self.lang, "not_ready"))
            return
        if not self.output_dir:
            self.browse_output()
            if not self.output_dir:
                return
        self.show_page("conversion")
        opts = self.conversion_page.options()
        options = ConversionOptions(
            source_path=self.source_path,
            output_dir=self.output_dir,
            workspace_root=self.config.workspace_dir,
            artboard_index=0,
            export_images=bool(opts["export_images"]),
            image_scale=int(opts["image_scale"]),
            allow_overwrite=bool(opts["allow_overwrite"]),
            export_preview=bool(opts["export_preview"]),
        )
        self.conversion_page.reset_for_run()
        self._set_busy(True, "conversion")
        self.conversion_page.set_running(True)
        self._set_busy(True, "conversion")
        worker = ConversionWorker(options, parent=self)
        worker.progress.connect(self.conversion_page.set_progress)
        worker.result_ready.connect(self._on_conversion_ready)
        worker.failed.connect(lambda msg: self._on_worker_failed("conversion", msg))
        self._worker = worker
        worker.start()

    def _on_conversion_ready(self, result: ConversionResult) -> None:
        self._finish_worker()
        self.conversion_result = result
        self.conversion_page.set_running(False)
        self._set_busy(False)
        self.results_page.show_result(result)
        self.show_page("results")
        self.statusBar().showMessage(t(self.lang, "status_conversion_finished", status=display_status(self.lang, result.status)))
        if result.output_path and result.status != STATUS_FAILED:
            try:
                self.recent.record(RecentEntry(
                    source_path=self.source_path,
                    output_path=result.output_path,
                    when=datetime.now().strftime("%Y-%m-%d %H:%M"),
                    status=result.status,
                    frames=int((result.report.get("summary") or {}).get("textFramesVerified", 0) or 0),
                    chars=int((result.report.get("summary") or {}).get("charactersVerified", 0) or 0),
                ))
                self.refresh_recent()
            except Exception:
                log.warning("Could not record recent conversion", exc_info=True)
        if self.config.auto_open_result and result.output_path and Path(result.output_path).is_file():
            QDesktopServices.openUrl(QUrl.fromLocalFile(result.output_path))

    def _on_worker_failed(self, kind: str, message: str) -> None:
        self._finish_worker()
        if kind == "analysis":
            self.analysis_page._running = False
            self.analysis_page.set_running(False)
            self.analysis_page.progress_row.setVisible(False)
        else:
            self.conversion_page.set_running(False)
            self.conversion_page.append_log(f"ERROR: {message}")
        self._set_busy(False)
        QMessageBox.critical(self, t(self.lang, "dialog_error"), t(self.lang, "conversion_error", error=message))

    # ================================================================== settings
    def save_settings(self, data: dict[str, Any]) -> None:
        old_lang = self.lang
        old_default_output = str(self.config.default_output_dir or "")
        workspace = str(data.get("workspace_dir") or "").strip()
        default_output = str(data.get("default_output_dir") or "").strip()
        if not workspace:
            self.settings_page.show_saved(t(self.lang, "settings_save_failed", error=t(self.lang, "set_workspace")))
            return
        if not default_output:
            default_output = str(self.config.default_output_dir or "")
        language = str(data.get("language") or "en")
        if language not in LANGUAGES:
            language = "en"
        log_level = str(data.get("log_level") or "INFO")
        if log_level not in LOG_LEVELS:
            log_level = "INFO"
        try:
            scale = max(50, min(600, int(data.get("image_scale_percent", 200))))
        except (TypeError, ValueError):
            scale = 200
        self.config.language = language
        self.config.workspace_dir = workspace
        self.config.default_output_dir = default_output
        self.config.illustrator_exe = str(data.get("illustrator_exe") or "").strip()
        self.config.indesign_exe = str(data.get("indesign_exe") or "").strip()
        self.config.log_level = log_level
        self.config.image_scale_percent = scale
        self.config.export_images = bool(data.get("export_images", True))
        self.config.export_preview = bool(data.get("export_preview", True))
        self.config.auto_open_result = bool(data.get("auto_open_result", False))
        self.config.save()
        try:
            logging_setup.setup_logging(log_level)
        except Exception:
            log.warning("Could not apply log level", exc_info=True)
        # Adopt the new default destination when the session had none or was
        # still using the previous default; a custom per-session choice stays.
        if (not self.output_dir) or self.output_dir == old_default_output:
            self.output_dir = default_output
        self.home_page.set_output(self.output_dir)
        self.conversion_page.apply_defaults(self.config)
        self.conversion_page.set_context(self.source_path, self.output_dir)
        lang_changed = language != old_lang
        if lang_changed:
            self.set_language(language, persist=False)
        self._set_busy(self._busy)
        self.settings_page.show_saved(t(self.lang, "settings_saved_lang" if lang_changed else "settings_saved"))

    # ================================================================== misc
    def open_path(self, path: str | None, *, folder: bool = False) -> None:
        if not path:
            return
        p = Path(path)
        if not p.exists():
            QMessageBox.warning(self, t(self.lang, "dialog_error"), f"{path}\n\n{t(self.lang, 'report_missing')}")
            return
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(p if not folder else p)))

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:  # noqa: N802
        if self._busy:
            return
        md = event.mimeData()
        if md.hasUrls() and any(u.toLocalFile().lower().endswith(".ai") and Path(u.toLocalFile()).is_file() for u in md.urls()):
            event.acceptProposedAction()

    def dropEvent(self, event: QDropEvent) -> None:  # noqa: N802
        if self._busy:
            return
        for u in event.mimeData().urls():
            p = u.toLocalFile()
            if p.lower().endswith(".ai") and Path(p).is_file():
                self.set_source(p)
                event.acceptProposedAction()
                break

    def closeEvent(self, event) -> None:  # noqa: N802
        if self._busy:
            QMessageBox.information(self, t(self.lang, "dialog_info"), t(self.lang, "confirm_close_running"))
            event.ignore()
            return
        if self._worker is not None:
            self._finish_worker()
        event.accept()
