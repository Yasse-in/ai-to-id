"""The five pages of AI2ID Studio: Home, Analysis, Conversion, Results, Settings."""
from __future__ import annotations

import html
import logging
from pathlib import Path
from typing import Any, Callable

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QBrush, QColor, QDesktopServices, QFont, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QSizePolicy,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app import __version__ as APP_VERSION
from app.config import LOG_LEVELS
from conversion.analysis import AnalysisResult
from conversion.pipeline import ConversionResult

from .i18n import LANGUAGE_LABELS, display_status, phase_label, status_expl_key, t
from .theme import BRAND_DARK, BRAND_GREY, BRAND_PINK, BRAND_PINK_DARK, STATUS_COLORS
from .widgets import Card, IssueTable, StatTile, StatusBadge, label_grid_rows, make_scroll_page, page_header

log = logging.getLogger(__name__)


def _clear_layout(layout: QVBoxLayout | QHBoxLayout | QGridLayout) -> None:
    while layout.count():
        item = layout.takeAt(0)
        w = item.widget()
        if w is not None:
            w.setParent(None)
            w.deleteLater()
        elif item.layout() is not None:
            _clear_layout(item.layout())  # type: ignore[arg-type]


def _fmt_bytes(n: Any) -> str:
    try:
        v = float(n or 0)
    except (TypeError, ValueError):
        return "—"
    if v >= 1024 * 1024:
        return f"{v / (1024 * 1024):.2f} MB"
    if v >= 1024:
        return f"{v / 1024:.1f} KB"
    return f"{int(v)} B"


def _make_table(headers: list[str], stretch_col: int | None = None) -> QTableWidget:
    table = QTableWidget(0, len(headers))
    table.setHorizontalHeaderLabels(headers)
    table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    table.setAlternatingRowColors(True)
    table.verticalHeader().setVisible(False)
    table.setShowGrid(False)
    hh = table.horizontalHeader()
    for c in range(len(headers)):
        hh.setSectionResizeMode(c, QHeaderView.ResizeMode.Stretch if c == stretch_col else QHeaderView.ResizeMode.ResizeToContents)
    return table


def _put_row(table: QTableWidget, row: int, values: list[str], *, mono_cols: tuple[int, ...] = (), bold_cols: tuple[int, ...] = (), max_len: int = 300) -> None:
    for c, val in enumerate(values):
        text = str(val)
        cell = QTableWidgetItem(text if len(text) <= max_len else text[: max_len - 1] + "…")
        cell.setToolTip(text if len(text) <= 2000 else text[:2000] + "…")
        if c in mono_cols:
            cell.setFont(QFont("Cascadia Mono", 9))
        if c in bold_cols:
            f = cell.font()
            f.setBold(True)
            cell.setFont(f)
        table.setItem(row, c, cell)


# ============================================================================
# Home
# ============================================================================
class HomePage(QWidget):
    def __init__(self, ctrl: Any, lang: str) -> None:
        super().__init__()
        self.ctrl = ctrl
        self.lang = lang
        self._source_path = ""
        self._output_dir = ""
        self._entries: list[dict[str, Any]] = []

        root = QVBoxLayout(self)
        root.setContentsMargins(28, 24, 28, 28)
        root.setSpacing(18)
        self.title = QLabel()
        self.subtitle = QLabel()
        root.addLayout(page_header(self.title, self.subtitle))

        # source + destination cards side by side
        top_row = QHBoxLayout()
        top_row.setSpacing(16)

        self.source_card = Card()
        self.source_title = QLabel()
        self.source_title.setObjectName("SectionTitle")
        self.source_card.add(self.source_title)
        self.source_name_label = QLabel()
        self.source_name_label.setWordWrap(True)
        self.source_name_label.setStyleSheet("font-weight: 600; font-size: 11pt;")
        self.source_path_label = QLabel()
        self.source_path_label.setObjectName("Mono")
        self.source_path_label.setWordWrap(True)
        self.source_path_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.source_card.add(self.source_name_label)
        self.source_card.add(self.source_path_label)
        src_btn_row = QHBoxLayout()
        self.choose_ai_btn = QPushButton()
        self.choose_ai_btn.setObjectName("SecondaryButton")
        self.choose_ai_btn.clicked.connect(self.ctrl.browse_source)
        self.drop_hint = QLabel()
        self.drop_hint.setObjectName("Hint")
        src_btn_row.addWidget(self.choose_ai_btn)
        src_btn_row.addWidget(self.drop_hint, 1)
        self.source_card.body.addLayout(src_btn_row)
        top_row.addWidget(self.source_card, 1)

        self.output_card = Card()
        self.output_title = QLabel()
        self.output_title.setObjectName("SectionTitle")
        self.output_card.add(self.output_title)
        self.output_label = QLabel()
        self.output_label.setWordWrap(True)
        self.output_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.output_label.setStyleSheet("font-weight: 600;")
        self.output_path_label = QLabel()
        self.output_path_label.setObjectName("Mono")
        self.output_path_label.setWordWrap(True)
        self.output_card.add(self.output_label)
        self.output_card.add(self.output_path_label)
        out_btn_row = QHBoxLayout()
        self.choose_folder_btn = QPushButton()
        self.choose_folder_btn.setObjectName("SecondaryButton")
        self.choose_folder_btn.clicked.connect(self.ctrl.browse_output)
        out_btn_row.addWidget(self.choose_folder_btn)
        out_btn_row.addStretch(1)
        self.output_card.body.addLayout(out_btn_row)
        self.output_hint = QLabel()
        self.output_hint.setObjectName("Hint")
        self.output_hint.setWordWrap(True)
        self.output_card.add(self.output_hint)
        top_row.addWidget(self.output_card, 1)
        root.addLayout(top_row)

        # actions
        action_row = QHBoxLayout()
        self.analyze_btn = QPushButton()
        self.analyze_btn.setObjectName("SecondaryButton")
        self.analyze_btn.clicked.connect(self.ctrl.start_analysis)
        self.convert_btn = QPushButton()
        self.convert_btn.setObjectName("PrimaryButton")
        self.convert_btn.clicked.connect(self.ctrl.convert_now)
        action_row.addWidget(self.analyze_btn)
        action_row.addWidget(self.convert_btn)
        action_row.addStretch(1)
        root.addLayout(action_row)

        # steps
        self.steps_card = Card()
        self.steps_title = QLabel()
        self.steps_title.setObjectName("SectionTitle")
        self.steps_card.add(self.steps_title)
        steps_row = QHBoxLayout()
        steps_row.setSpacing(16)
        self._step_labels: list[tuple[QLabel, QLabel, QLabel]] = []
        for i in range(3):
            col = QVBoxLayout()
            col.setSpacing(6)
            num = QLabel(str(i + 1))
            num.setObjectName("StepNumber")
            num.setAlignment(Qt.AlignmentFlag.AlignCenter)
            num.setFixedSize(36, 36)
            st = QLabel()
            st.setStyleSheet("font-weight: 700; font-size: 10.5pt;")
            sd = QLabel()
            sd.setObjectName("Hint")
            sd.setWordWrap(True)
            col.addWidget(num)
            col.addWidget(st)
            col.addWidget(sd)
            col.addStretch(1)
            wrap = QWidget()
            wrap.setLayout(col)
            steps_row.addWidget(wrap, 1)
            self._step_labels.append((num, st, sd))
        self.steps_card.body.addLayout(steps_row)
        root.addWidget(self.steps_card)

        # recent
        self.recent_card = Card()
        rec_head = QHBoxLayout()
        self.recent_title = QLabel()
        self.recent_title.setObjectName("SectionTitle")
        self.recent_clear_btn = QPushButton()
        self.recent_clear_btn.setObjectName("LinkButton")
        self.recent_clear_btn.clicked.connect(self.ctrl.clear_recent)
        rec_head.addWidget(self.recent_title)
        rec_head.addStretch(1)
        rec_head.addWidget(self.recent_clear_btn)
        self.recent_card.body.addLayout(rec_head)
        self.recent_list = QListWidget()
        self.recent_list.setMinimumHeight(130)
        self.recent_list.itemDoubleClicked.connect(self._recent_activated)
        self.recent_card.add(self.recent_list)
        self.recent_empty = QLabel()
        self.recent_empty.setObjectName("Hint")
        self.recent_card.add(self.recent_empty)
        root.addWidget(self.recent_card, 1)

        self.retranslate()

    def _recent_activated(self, item: QListWidgetItem) -> None:
        source = item.data(Qt.ItemDataRole.UserRole)
        if source:
            self.ctrl.set_source(str(source))

    def set_source(self, path: str) -> None:
        self._source_path = path or ""
        self._update_source_labels()

    def set_output(self, path: str) -> None:
        self._output_dir = path or ""
        self._update_output_labels()

    def _update_source_labels(self) -> None:
        if self._source_path:
            p = Path(self._source_path)
            self.source_name_label.setText(p.name)
            self.source_path_label.setText(str(p))
            self.source_path_label.setVisible(True)
        else:
            self.source_name_label.setText(t(self.lang, "source_none"))
            self.source_path_label.setText("")
            self.source_path_label.setVisible(False)

    def _update_output_labels(self) -> None:
        if self._output_dir:
            self.output_label.setText(Path(self._output_dir).name or self._output_dir)
            self.output_path_label.setText(self._output_dir)
        else:
            self.output_label.setText(t(self.lang, "output_none"))
            self.output_path_label.setText("")

    def set_recent(self, entries: list[dict[str, Any]]) -> None:
        self._entries = list(entries)
        self._update_recent()

    def _update_recent(self) -> None:
        self.recent_list.clear()
        for e in self._entries:
            name = Path(str(e.get("source_path", ""))).name
            status = display_status(self.lang, str(e.get("status", "")))
            text = t(self.lang, "recent_item", name=name, status=status, when=str(e.get("when", "")))
            item = QListWidgetItem(text)
            item.setData(Qt.ItemDataRole.UserRole, str(e.get("source_path", "")))
            item.setToolTip(str(e.get("source_path", "")))
            self.recent_list.addItem(item)
        has = bool(self._entries)
        self.recent_list.setVisible(has)
        self.recent_empty.setVisible(not has)

    def set_busy(self, busy: bool) -> None:
        self.choose_ai_btn.setEnabled(not busy)
        self.choose_folder_btn.setEnabled(not busy)
        self.analyze_btn.setEnabled(not busy and bool(self._source_path))
        self.convert_btn.setEnabled(not busy and bool(self._source_path))
        if busy:
            self.analyze_btn.setToolTip("")
        else:
            self.analyze_btn.setToolTip("" if self._source_path else t(self.lang, "not_ready"))

    def retranslate(self) -> None:
        self.title.setText(t(self.lang, "home_title"))
        self.subtitle.setText(t(self.lang, "home_subtitle"))
        self.source_title.setText(t(self.lang, "source_title"))
        self.choose_ai_btn.setText(t(self.lang, "choose_ai"))
        self.drop_hint.setText(t(self.lang, "drop_hint"))
        self.output_title.setText(t(self.lang, "output_title"))
        self.choose_folder_btn.setText(t(self.lang, "choose_folder"))
        self.output_hint.setText(t(self.lang, "output_hint"))
        self.analyze_btn.setText(t(self.lang, "analyze_btn"))
        self.convert_btn.setText(t(self.lang, "convert_btn"))
        self.steps_title.setText(t(self.lang, "steps_title"))
        for i, (_, st, sd) in enumerate(self._step_labels):
            st.setText(t(self.lang, f"step{i + 1}_title"))
            sd.setText(t(self.lang, f"step{i + 1}_desc"))
        self.recent_title.setText(t(self.lang, "recent_title"))
        self.recent_clear_btn.setText(t(self.lang, "recent_clear"))
        self.recent_empty.setText(t(self.lang, "recent_empty"))
        self._update_source_labels()
        self._update_output_labels()
        self._update_recent()
        busy = bool(getattr(self.ctrl, "is_busy", lambda: False)())
        self.set_busy(busy)


# ============================================================================
# Analysis
# ============================================================================
class AnalysisPage(QWidget):
    def __init__(self, ctrl: Any, lang: str) -> None:
        super().__init__()
        self.ctrl = ctrl
        self.lang = lang
        self._result: AnalysisResult | None = None
        self._running = False

        scroll, body, root = make_scroll_page()
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(scroll)

        self.title = QLabel()
        self.subtitle = QLabel()
        root.addLayout(page_header(self.title, self.subtitle))

        action_row = QHBoxLayout()
        self.run_btn = QPushButton()
        self.run_btn.setObjectName("SecondaryButton")
        self.run_btn.clicked.connect(self.ctrl.start_analysis)
        self.proceed_btn = QPushButton()
        self.proceed_btn.setObjectName("PrimaryButton")
        self.proceed_btn.clicked.connect(lambda: self.ctrl.show_page("conversion"))
        action_row.addWidget(self.run_btn)
        action_row.addWidget(self.proceed_btn)
        action_row.addStretch(1)
        root.addLayout(action_row)

        self.progress_row = QWidget()
        pr = QVBoxLayout(self.progress_row)
        pr.setContentsMargins(0, 0, 0, 0)
        pr.setSpacing(5)
        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        self.progress_label = QLabel()
        self.progress_label.setObjectName("Hint")
        pr.addWidget(self.progress)
        pr.addWidget(self.progress_label)
        root.addWidget(self.progress_row)
        self.progress_row.setVisible(False)

        self.empty_label = QLabel()
        self.empty_label.setObjectName("Muted")
        self.empty_label.setWordWrap(True)
        root.addWidget(self.empty_label)

        self.results_container = QWidget()
        self.results_layout = QVBoxLayout(self.results_container)
        self.results_layout.setContentsMargins(0, 0, 0, 0)
        self.results_layout.setSpacing(16)
        root.addWidget(self.results_container)
        root.addStretch(1)

        self.retranslate()

    # ------------------------------------------------------------------ state
    def set_running(self, running: bool) -> None:
        self._running = running
        self.run_btn.setEnabled(not running and bool(getattr(self.ctrl, "source_path", "")))
        self.proceed_btn.setEnabled(not running and bool(getattr(self.ctrl, "source_path", "")))
        self.progress_row.setVisible(running)
        if running:
            self.progress.setValue(0)
            self.progress_label.setText(t(self.lang, "analysis_running"))

    def set_progress(self, phase: str, pct: float, msg: str) -> None:
        if not self._running:
            self.progress_row.setVisible(True)
        self.progress.setValue(int(round(pct)))
        self.progress_label.setText(f"{phase_label(self.lang, phase)} — {msg}")

    def show_result(self, result: AnalysisResult | None) -> None:
        self._result = result
        _clear_layout(self.results_layout)
        if result is None:
            self.empty_label.setVisible(True)
            self.empty_label.setText(t(self.lang, "analysis_empty"))
            self.results_container.setVisible(False)
            return
        self.empty_label.setVisible(False)
        self.results_container.setVisible(True)
        self._build(result)

    def _build(self, res: AnalysisResult) -> None:
        lang = self.lang
        if res.errors:
            card = Card(t(lang, "analysis_failed"))
            table = IssueTable()
            table.populate(res.errors, lang)
            card.add(table)
            self.results_layout.addWidget(card)

        src = res.source or {}
        summary = res.summary or {}

        # source card
        card = Card(t(lang, "analysis_source_title"))
        art_size = f"{float(src.get('width') or 0):.2f} × {float(src.get('height') or 0):.2f} pt"
        artboards = src.get("artboards") or []
        layers = src.get("layers") or []
        pairs = [
            (t(lang, "field_file"), str(src.get("name") or "—")),
            (t(lang, "field_path"), str(src.get("path") or res.source_path or "—")),
            (t(lang, "field_size"), _fmt_bytes(src.get("sizeBytes"))),
            (t(lang, "field_page"), art_size),
            (t(lang, "field_color"), str(src.get("documentColorSpace") or "—")),
            (t(lang, "field_ruler"), str(src.get("rulerUnits") or "—")),
            (t(lang, "field_layers"), f"{len(layers)}" + (" — " + ", ".join(str(l.get("name", "")) for l in layers[:6]) if layers else "")),
            (t(lang, "field_artboards"), f"{len(artboards)} (active #{int(src.get('activeArtboard') or 0) + 1})" if artboards else "—"),
            (t(lang, "field_artboard_rect"), ", ".join(f"{float(v):.2f}" for v in (src.get("artboardRect") or []))),
            (t(lang, "field_ai_version"), str(src.get("applicationVersion") or res.illustrator_version or "—")),
        ]
        card.add(label_grid_rows(pairs))
        self.results_layout.addWidget(card)

        # counts card
        card = Card(t(lang, "analysis_counts_title"))
        grid = QGridLayout()
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(12)
        arabic_frames = sum(1 for tf in res.text_frames if tf.get("hasArabic"))
        tiles = [
            (str(int(summary.get("textFrames", 0) or 0)), t(lang, "count_text_frames")),
            (str(int(summary.get("characters", 0) or 0)), t(lang, "count_characters")),
            (str(int(summary.get("paths", 0) or 0)), t(lang, "count_paths")),
            (str(int(summary.get("compoundPaths", 0) or 0)), t(lang, "count_compound")),
            (str(int(summary.get("groups", 0) or 0)), t(lang, "count_groups")),
            (str(int(summary.get("images", 0) or 0)), t(lang, "count_images")),
            (str(int(summary.get("gradients", 0) or 0)), t(lang, "count_gradients")),
            (str(int(summary.get("spotColors", 0) or 0)), t(lang, "count_spot")),
            (str(arabic_frames), t(lang, "count_arabic_frames")),
            (str(int(summary.get("unsupported", 0) or 0)), t(lang, "count_unsupported")),
            (str(len(res.warnings)), t(lang, "count_warnings")),
            (str(len(res.errors)), t(lang, "count_errors")),
        ]
        for i, (val, cap) in enumerate(tiles):
            grid.addWidget(StatTile(val, cap), i // 4, i % 4)
        for c in range(4):
            grid.setColumnStretch(c, 1)
        card.body.addLayout(grid)
        self.results_layout.addWidget(card)

        # fonts card
        card = Card(t(lang, "analysis_fonts_title"))
        if res.fonts:
            table = _make_table([
                t(lang, "font_postscript"), t(lang, "font_family"), t(lang, "font_style"),
                t(lang, "font_chars"), t(lang, "font_frames"),
            ], stretch_col=0)
            table.setRowCount(len(res.fonts))
            for r, f in enumerate(res.fonts):
                _put_row(table, r, [
                    str(f.get("postscript", "")), str(f.get("family", "")), str(f.get("style", "")),
                    str(f.get("characters", 0)), str(len(f.get("frames") or [])),
                ], mono_cols=(0,), bold_cols=(0,))
            table.setMinimumHeight(min(260, 44 + 30 * len(res.fonts)))
            card.add(table)
        else:
            lbl = QLabel(t(lang, "no_fonts"))
            lbl.setObjectName("Muted")
            card.add(lbl)
        self.results_layout.addWidget(card)

        # text frames card
        card = Card(t(lang, "analysis_text_title"))
        if res.text_frames:
            table = _make_table([
                t(lang, "text_id"), t(lang, "text_preview"), t(lang, "text_dir"),
                t(lang, "text_paragraphs"), t(lang, "text_runs"), t(lang, "text_fonts"),
            ], stretch_col=1)
            table.setRowCount(len(res.text_frames))
            for r, tf in enumerate(res.text_frames):
                direction = str(tf.get("direction") or "")
                dlabel = t(lang, "rtl") if "RIGHT" in direction.upper() else (t(lang, "ltr") if "LEFT" in direction.upper() else direction or "—")
                fonts_txt = ", ".join(tf.get("fonts") or [])
                _put_row(table, r, [
                    str(tf.get("id", "")), str(tf.get("preview", "")), dlabel,
                    str(tf.get("paragraphs", 0)), str(tf.get("runs", 0)), fonts_txt,
                ], mono_cols=(0, 5))
                preview_cell = table.item(r, 1)
                if preview_cell is not None:
                    f = QFont("Tahoma", 10)
                    preview_cell.setFont(f)
            table.setMinimumHeight(min(380, 46 + 32 * len(res.text_frames)))
            card.add(table)
        else:
            lbl = QLabel(t(lang, "no_text"))
            lbl.setObjectName("Muted")
            card.add(lbl)
        self.results_layout.addWidget(card)

        # issues
        card = Card(t(lang, "analysis_issues_title"))
        table = IssueTable()
        table.populate(res.issues, lang, empty_text=t(lang, "no_findings"))
        table.setMinimumHeight(120 if res.issues else 70)
        card.add(table)
        if res.output_path:
            note = t(lang, "output_collision", path=res.output_path) if res.output_collision else t(lang, "output_free", path=res.output_path)
            lbl = QLabel(note)
            lbl.setWordWrap(True)
            lbl.setStyleSheet(f"color:{'#9A3B06' if res.output_collision else BRAND_GREY}; font-size:9pt;")
            card.add(lbl)
        if res.artifact_dir:
            lbl = QLabel(res.artifact_dir)
            lbl.setObjectName("Mono")
            lbl.setWordWrap(True)
            lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            card.add(lbl)
        self.results_layout.addWidget(card)

    def retranslate(self) -> None:
        self.title.setText(t(self.lang, "analysis_title"))
        self.subtitle.setText(t(self.lang, "analysis_subtitle"))
        self.run_btn.setText(t(self.lang, "analysis_rerun") if self._result is not None else t(self.lang, "analysis_run"))
        self.proceed_btn.setText(t(self.lang, "proceed_convert"))
        has_source = bool(getattr(self.ctrl, "source_path", ""))
        self.run_btn.setEnabled(not self._running and has_source)
        self.proceed_btn.setEnabled(not self._running and has_source)
        if self._running:
            self.progress_label.setText(t(self.lang, "analysis_running"))
        if self._result is not None:
            self.show_result(self._result)
        else:
            self.empty_label.setText(t(self.lang, "analysis_empty"))
            self.empty_label.setVisible(True)
            self.results_container.setVisible(False)


# ============================================================================
# Conversion
# ============================================================================
class ConversionPage(QWidget):
    def __init__(self, ctrl: Any, lang: str) -> None:
        super().__init__()
        self.ctrl = ctrl
        self.lang = lang
        self._running = False
        self._source = ""
        self._dest = ""

        scroll, body, root = make_scroll_page()
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(scroll)

        self.title = QLabel()
        self.subtitle = QLabel()
        root.addLayout(page_header(self.title, self.subtitle))

        # options
        self.options_card = Card()
        self.options_title = QLabel()
        self.options_title.setObjectName("SectionTitle")
        self.options_card.add(self.options_title)

        self.opt_source_label = QLabel()
        self.opt_source_value = QLabel("—")
        self.opt_source_value.setWordWrap(True)
        self.opt_source_value.setObjectName("Mono")
        self.opt_source_value.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.opt_dest_label = QLabel()
        self.opt_dest_value = QLabel("—")
        self.opt_dest_value.setWordWrap(True)
        self.opt_dest_value.setObjectName("Mono")
        self.opt_dest_value.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        grid = QGridLayout()
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(10)
        grid.setColumnStretch(1, 1)
        grid.addWidget(self.opt_source_label, 0, 0)
        grid.addWidget(self.opt_source_value, 0, 1)
        grid.addWidget(self.opt_dest_label, 1, 0)
        grid.addWidget(self.opt_dest_value, 1, 1)
        self.options_card.body.addLayout(grid)

        self.scale_row = QHBoxLayout()
        self.scale_label = QLabel()
        self.scale_spin = QSpinBox()
        self.scale_spin.setRange(50, 600)
        self.scale_spin.setSingleStep(25)
        self.scale_spin.setValue(200)
        self.scale_spin.setSuffix(" %")
        self.scale_row.addWidget(self.scale_label)
        self.scale_row.addWidget(self.scale_spin)
        self.scale_row.addStretch(1)
        self.options_card.body.addLayout(self.scale_row)

        self.export_images_cb = QCheckBox()
        self.export_images_cb.setChecked(True)
        self.export_preview_cb = QCheckBox()
        self.export_preview_cb.setChecked(True)
        self.options_card.add(self.export_images_cb)
        self.options_card.add(self.export_preview_cb)
        self.allow_overwrite_cb = QCheckBox()
        self.options_card.add(self.allow_overwrite_cb)
        self.overwrite_hint = QLabel()
        self.overwrite_hint.setObjectName("Hint")
        self.overwrite_hint.setWordWrap(True)
        self.overwrite_hint.setStyleSheet(f"color:{BRAND_PINK_DARK}; font-size:9pt;")
        self.options_card.add(self.overwrite_hint)
        root.addWidget(self.options_card)

        run_row = QHBoxLayout()
        self.start_btn = QPushButton()
        self.start_btn.setObjectName("PrimaryButton")
        self.start_btn.clicked.connect(self.ctrl.start_conversion)
        self.running_label = QLabel()
        self.running_label.setObjectName("Muted")
        run_row.addWidget(self.start_btn)
        run_row.addWidget(self.running_label)
        run_row.addStretch(1)
        root.addLayout(run_row)

        # progress
        self.progress_card = Card()
        self.progress_title = QLabel()
        self.progress_title.setObjectName("SectionTitle")
        self.progress_card.add(self.progress_title)
        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        self.progress_card.add(self.progress)
        self.phase_label = QLabel()
        self.phase_label.setObjectName("Muted")
        self.phase_label.setWordWrap(True)
        self.progress_card.add(self.phase_label)
        self.log_title = QLabel()
        self.log_title.setObjectName("SectionTitle")
        self.progress_card.add(self.log_title)
        self.log_view = QPlainTextEdit()
        self.log_view.setObjectName("LogView")
        self.log_view.setReadOnly(True)
        self.log_view.setMinimumHeight(230)
        self.progress_card.add(self.log_view)
        root.addWidget(self.progress_card)
        root.addStretch(1)

        self.retranslate()

    def apply_defaults(self, cfg: Any) -> None:
        self.scale_spin.setValue(int(getattr(cfg, "image_scale_percent", 200) or 200))
        self.export_images_cb.setChecked(bool(getattr(cfg, "export_images", True)))
        # export_preview / allow_overwrite are per-run choices; keep safe defaults
        self.export_preview_cb.setChecked(True)
        self.allow_overwrite_cb.setChecked(False)

    def options(self) -> dict[str, Any]:
        return {
            "image_scale": int(self.scale_spin.value()),
            "export_images": bool(self.export_images_cb.isChecked()),
            "export_preview": bool(self.export_preview_cb.isChecked()),
            "allow_overwrite": bool(self.allow_overwrite_cb.isChecked()),
        }

    def set_context(self, source: str, dest: str) -> None:
        self._source = source or ""
        self._dest = dest or ""
        self.opt_source_value.setText(self._source or "—")
        self.opt_dest_value.setText(self._dest or "—")

    def reset_for_run(self) -> None:
        self.progress.setValue(0)
        self.log_view.clear()
        self.phase_label.setText(t(self.lang, "waiting"))
        self.running_label.setText(t(self.lang, "running_conversion"))

    def append_log(self, text: str) -> None:
        self.log_view.appendPlainText(text)

    def set_progress(self, phase: str, pct: float, msg: str) -> None:
        self.progress.setValue(int(round(pct)))
        label = phase_label(self.lang, phase)
        self.phase_label.setText(f"{label} — {pct:.0f}%")
        self.append_log(f"[{pct:5.1f}%] {label} — {msg}")

    def set_running(self, running: bool) -> None:
        self._running = running
        self.start_btn.setEnabled(not running and bool(self._source))
        self.running_label.setVisible(running)
        if running:
            self.running_label.setText(t(self.lang, "running_conversion"))
        self.scale_spin.setEnabled(not running)
        for cb in (self.export_images_cb, self.export_preview_cb, self.allow_overwrite_cb):
            cb.setEnabled(not running)
        if not running:
            self.start_btn.setText(t(self.lang, "start_conversion"))

    def retranslate(self) -> None:
        self.title.setText(t(self.lang, "conversion_title"))
        self.subtitle.setText(t(self.lang, "conversion_subtitle"))
        self.options_title.setText(t(self.lang, "options_title"))
        self.opt_source_label.setText(t(self.lang, "opt_source"))
        self.opt_dest_label.setText(t(self.lang, "opt_destination"))
        self.scale_label.setText(t(self.lang, "opt_image_scale"))
        self.export_images_cb.setText(t(self.lang, "opt_export_images"))
        self.export_preview_cb.setText(t(self.lang, "opt_export_preview"))
        self.allow_overwrite_cb.setText(t(self.lang, "opt_allow_overwrite"))
        self.overwrite_hint.setText(t(self.lang, "opt_overwrite_warning"))
        self.start_btn.setText(t(self.lang, "start_conversion"))
        self.running_label.setText(t(self.lang, "running_conversion"))
        self.progress_title.setText(t(self.lang, "progress_title"))
        self.log_title.setText(t(self.lang, "log_title"))
        if not self._running and not self.phase_label.text():
            self.phase_label.setText(t(self.lang, "waiting"))
        self.start_btn.setEnabled(not self._running and bool(self._source))


# ============================================================================
# Results
# ============================================================================
class ResultsPage(QWidget):
    def __init__(self, ctrl: Any, lang: str) -> None:
        super().__init__()
        self.ctrl = ctrl
        self.lang = lang
        self._result: ConversionResult | None = None

        scroll, body, root = make_scroll_page()
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(scroll)

        self.title = QLabel()
        self.subtitle = QLabel()
        root.addLayout(page_header(self.title, self.subtitle))

        self.empty_label = QLabel()
        self.empty_label.setObjectName("Muted")
        self.empty_label.setWordWrap(True)
        root.addWidget(self.empty_label)

        self.results_container = QWidget()
        self.results_layout = QVBoxLayout(self.results_container)
        self.results_layout.setContentsMargins(0, 0, 0, 0)
        self.results_layout.setSpacing(16)
        root.addWidget(self.results_container)
        root.addStretch(1)
        self.retranslate()

    def show_result(self, result: ConversionResult | None) -> None:
        self._result = result
        _clear_layout(self.results_layout)
        if result is None:
            self.empty_label.setVisible(True)
            self.empty_label.setText(t(self.lang, "results_empty"))
            self.results_container.setVisible(False)
            return
        self.empty_label.setVisible(False)
        self.results_container.setVisible(True)
        self._build(result)

    def _open(self, path: str | None, folder: bool = False) -> None:
        if path:
            self.ctrl.open_path(path, folder=folder)

    def _build(self, res: ConversionResult) -> None:
        lang = self.lang
        report = res.report or {}
        out = report.get("output") or {}
        summary = report.get("summary") or {}
        issue_counts = report.get("issueCounts") or {}
        status = res.status
        bg, fg, border = STATUS_COLORS.get(status.upper(), ("#ECEEF1", BRAND_GREY, "#D5D8DE"))

        # ---- status banner
        banner = QFrame()
        banner.setObjectName("Banner")
        banner.setStyleSheet(f"QFrame#Banner {{ background:#FFFFFF; border:1px solid #E4E6EA; border-left:6px solid {border}; border-radius:10px; }}")
        bl = QVBoxLayout(banner)
        bl.setContentsMargins(20, 18, 20, 18)
        bl.setSpacing(10)
        top = QHBoxLayout()
        badge = StatusBadge()
        badge.set_status(status, lang)
        self.status_badge = badge
        top.addWidget(badge)
        top.addStretch(1)
        job_lbl = QLabel(f"#{res.job_id}")
        job_lbl.setObjectName("Hint")
        top.addWidget(job_lbl)
        bl.addLayout(top)
        expl = QLabel(t(lang, status_expl_key(status)))
        expl.setObjectName("BannerText")
        expl.setWordWrap(True)
        bl.addWidget(expl)
        if res.output_path:
            pub_note = QLabel(t(lang, "published_note", path=res.output_path) if res.published else t(lang, "output_missing"))
            pub_note.setObjectName("Mono")
            pub_note.setWordWrap(True)
            pub_note.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            bl.addWidget(pub_note)
        if res.workspace_dir:
            ws_note = QLabel(t(lang, "workspace_note", path=res.workspace_dir))
            ws_note.setObjectName("Hint")
            ws_note.setWordWrap(True)
            ws_note.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            bl.addWidget(ws_note)
        self.results_layout.addWidget(banner)

        # ---- summary tiles
        card = Card(t(lang, "res_summary_title"))
        grid = QGridLayout()
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(12)
        planned_f = int(summary.get("textFramesPlanned", 0) or 0)
        verified_f = int(summary.get("textFramesVerified", 0) or 0)
        planned_c = int(summary.get("charactersPlanned", 0) or 0)
        verified_c = int(summary.get("charactersVerified", 0) or 0)
        matched_c = int(summary.get("charactersMatched", 0) or 0)
        exact = bool(summary.get("allTextExact")) and bool(summary.get("allFormattingExact"))
        exact_text = t(lang, "res_exact_yes") if exact else (
            t(lang, "res_exact_partial", matched=matched_c, planned=planned_c) if summary.get("allTextExact") else t(lang, "res_exact_no")
        )
        err_count = int(issue_counts.get("errors", len(res.errors)) or 0)
        warn_count = int(issue_counts.get("warnings", len(res.warnings)) or 0)
        tiles = [
            (t(lang, "res_frames_value", verified=verified_f, planned=planned_f), t(lang, "res_frames")),
            (t(lang, "res_chars_value", verified=verified_c, planned=planned_c), t(lang, "res_chars")),
            (t(lang, "res_exact_yes") if exact else t(lang, "res_exact_no"), t(lang, "res_exact")),
            (t(lang, "res_baseline_value", value=float(summary.get("maxBaselineDriftPt", 0) or 0)), t(lang, "res_baseline")),
            (t(lang, "res_links_value", verified=int(summary.get("linksVerified", 0) or 0), planned=int(summary.get("imagesPlanned", 0) or 0)), t(lang, "res_links")),
            (str(err_count), t(lang, "res_errors")),
            (str(warn_count), t(lang, "res_warnings")),
        ]
        for i, (val, cap) in enumerate(tiles):
            tile = StatTile(val, cap)
            if i in (5, 6) and val != "0":
                _, color, _ = STATUS_COLORS["FAILED" if i == 5 else "SUCCESS WITH WARNINGS"]
                tile.value_label.setStyleSheet(f"font-size:18pt;font-weight:700;color:{color};")
            grid.addWidget(tile, i // 4, i % 4)
        for c in range(4):
            grid.setColumnStretch(c, 1)
        card.body.addLayout(grid)
        card.body.addWidget(QLabel(f"{t(lang, 'res_exact')}: {exact_text}"))
        self.results_layout.addWidget(card)

        # ---- issues
        card = Card(t(lang, "res_issues_title"))
        issues = report.get("issues")
        if not isinstance(issues, list):
            issues = res.issues
        table = IssueTable()
        table.populate(issues, lang, empty_text=t(lang, "no_issues"))
        self.issue_table = table
        if issues:
            table.setMinimumHeight(min(380, 50 + 42 * len(issues)))
        else:
            table.setMinimumHeight(70)
        card.add(table)
        self.results_layout.addWidget(card)

        # ---- preview
        card = Card(t(lang, "res_preview_title"))
        preview_path = out.get("previewPath") or out.get("workspacePreviewPath")
        pix = QPixmap(str(preview_path)) if preview_path else QPixmap()
        if preview_path and not pix.isNull():
            img_label = QLabel()
            img_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            max_w = 860
            scaled = pix.scaledToWidth(max_w, Qt.TransformationMode.SmoothTransformation) if pix.width() > max_w else pix
            img_label.setPixmap(scaled)
            card.add(img_label)
            cap = QLabel(str(preview_path))
            cap.setObjectName("Hint")
            cap.setWordWrap(True)
            cap.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            card.add(cap)
        else:
            lbl = QLabel(t(lang, "no_preview"))
            lbl.setObjectName("Muted")
            card.add(lbl)
        self.results_layout.addWidget(card)

        # ---- delivered files
        card = Card(t(lang, "res_outputs_title"))
        note = QLabel(t(lang, "published_note", path=str(Path(res.output_path).parent)) if res.published and res.output_path else t(lang, "not_published_note"))
        note.setWordWrap(True)
        card.add(note)
        row = QHBoxLayout()
        row.setSpacing(8)
        indd_btn = QPushButton(t(lang, "open_indd"))
        indd_btn.setObjectName("PrimaryButton")
        indd_btn.setEnabled(bool(res.output_path and Path(res.output_path).is_file()))
        indd_btn.clicked.connect(lambda: self._open(res.output_path))
        folder_btn = QPushButton(t(lang, "open_folder"))
        folder_btn.setObjectName("SecondaryButton")
        out_parent = str(Path(res.output_path).parent) if (res.published and res.output_path) else res.workspace_dir
        folder_btn.setEnabled(bool(out_parent and Path(out_parent).is_dir()))
        folder_btn.clicked.connect(lambda: self._open(out_parent, folder=True))
        json_btn = QPushButton(t(lang, "open_json"))
        json_btn.setObjectName("SecondaryButton")
        json_btn.setEnabled(bool(res.report_json and Path(res.report_json).is_file()))
        json_btn.clicked.connect(lambda: self._open(res.report_json))
        md_btn = QPushButton(t(lang, "open_md"))
        md_btn.setObjectName("SecondaryButton")
        md_btn.setEnabled(bool(res.report_markdown and Path(res.report_markdown).is_file()))
        md_btn.clicked.connect(lambda: self._open(res.report_markdown))
        for b in (indd_btn, folder_btn, json_btn, md_btn):
            row.addWidget(b)
        row.addStretch(1)
        card.body.addLayout(row)
        assets = out.get("assets") or []
        if assets:
            assets_lbl = QLabel(", ".join(str(a.get("relativePath", "")) for a in assets))
            assets_lbl.setObjectName("Mono")
            assets_lbl.setWordWrap(True)
            assets_lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            card.add(assets_lbl)
        self.results_layout.addWidget(card)

    def retranslate(self) -> None:
        self.title.setText(t(self.lang, "results_title"))
        self.subtitle.setText(t(self.lang, "results_subtitle"))
        if self._result is not None:
            self.show_result(self._result)
        else:
            self.empty_label.setText(t(self.lang, "results_empty"))
            self.empty_label.setVisible(True)
            self.results_container.setVisible(False)


# ============================================================================
# Settings
# ============================================================================
class SettingsPage(QWidget):
    def __init__(self, ctrl: Any, lang: str) -> None:
        super().__init__()
        self.ctrl = ctrl
        self.lang = lang

        scroll, body, root = make_scroll_page()
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(scroll)

        self.title = QLabel()
        self.subtitle = QLabel()
        root.addLayout(page_header(self.title, self.subtitle))

        self.form_card = Card()
        grid = QGridLayout()
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(12)
        grid.setColumnStretch(1, 1)
        self.form_card.body.addLayout(grid)

        self.labels: dict[str, QLabel] = {}
        self.browse_btns: dict[str, QPushButton] = {}

        def add_row(key: str, row: int, widget: QWidget, browse: bool = False) -> None:
            lbl = QLabel()
            lbl.setObjectName("Muted")
            lbl.setWordWrap(True)
            self.labels[key] = lbl
            grid.addWidget(lbl, row, 0)
            grid.addWidget(widget, row, 1)
            if browse:
                btn = QPushButton()
                btn.setObjectName("SecondaryButton")
                btn.clicked.connect(lambda _=False, w=widget: self._browse_dir(w))
                self.browse_btns[key] = btn
                grid.addWidget(btn, row, 2)

        self.language_combo = QComboBox()
        self.language_combo.addItem(LANGUAGE_LABELS["en"], "en")
        self.language_combo.addItem(LANGUAGE_LABELS["ar"], "ar")
        add_row("set_language", 0, self.language_combo)

        self.workspace_edit = QLineEdit()
        add_row("set_workspace", 1, self.workspace_edit, browse=True)
        self.output_edit = QLineEdit()
        add_row("set_output", 2, self.output_edit, browse=True)
        self.illustrator_edit = QLineEdit()
        add_row("set_illustrator", 3, self.illustrator_edit, browse=True)
        self.indesign_edit = QLineEdit()
        add_row("set_indesign", 4, self.indesign_edit, browse=True)

        self.log_level_combo = QComboBox()
        for lv in LOG_LEVELS:
            self.log_level_combo.addItem(lv, lv)
        add_row("set_log_level", 5, self.log_level_combo)

        self.scale_spin = QSpinBox()
        self.scale_spin.setRange(50, 600)
        self.scale_spin.setSingleStep(25)
        self.scale_spin.setSuffix(" %")
        add_row("set_image_scale", 6, self.scale_spin)

        self.export_images_cb = QCheckBox()
        grid.addWidget(self.export_images_cb, 7, 1)
        self.export_preview_cb = QCheckBox()
        grid.addWidget(self.export_preview_cb, 8, 1)
        self.auto_open_cb = QCheckBox()
        grid.addWidget(self.auto_open_cb, 9, 1)
        root.addWidget(self.form_card)

        row = QHBoxLayout()
        self.save_btn = QPushButton()
        self.save_btn.setObjectName("PrimaryButton")
        self.save_btn.clicked.connect(self._save_clicked)
        self.status_label = QLabel()
        self.status_label.setObjectName("Muted")
        row.addWidget(self.save_btn)
        row.addWidget(self.status_label, 1)
        root.addLayout(row)
        root.addStretch(1)

        # browse exe buttons for illustrator/indesign rows
        for key, edit, row_idx in (("set_illustrator", self.illustrator_edit, 3), ("set_indesign", self.indesign_edit, 4)):
            btn = self.browse_btns[key]
            btn.clicked.disconnect()
            btn.clicked.connect(lambda _=False, e=edit: self._browse_exe(e))

        self.retranslate()

    def load_config(self, cfg: Any) -> None:
        idx = self.language_combo.findData(getattr(cfg, "language", "en"))
        self.language_combo.setCurrentIndex(idx if idx >= 0 else 0)
        self.workspace_edit.setText(str(getattr(cfg, "workspace_dir", "") or ""))
        self.output_edit.setText(str(getattr(cfg, "default_output_dir", "") or ""))
        self.illustrator_edit.setText(str(getattr(cfg, "illustrator_exe", "") or ""))
        self.indesign_edit.setText(str(getattr(cfg, "indesign_exe", "") or ""))
        idx = self.log_level_combo.findData(getattr(cfg, "log_level", "INFO"))
        self.log_level_combo.setCurrentIndex(idx if idx >= 0 else 1)
        self.scale_spin.setValue(int(getattr(cfg, "image_scale_percent", 200) or 200))
        self.export_images_cb.setChecked(bool(getattr(cfg, "export_images", True)))
        self.export_preview_cb.setChecked(bool(getattr(cfg, "export_preview", True)))
        self.auto_open_cb.setChecked(bool(getattr(cfg, "auto_open_result", False)))
        self.status_label.setText("")

    def collect(self) -> dict[str, Any]:
        return {
            "language": self.language_combo.currentData() or "en",
            "workspace_dir": self.workspace_edit.text().strip(),
            "default_output_dir": self.output_edit.text().strip(),
            "illustrator_exe": self.illustrator_edit.text().strip(),
            "indesign_exe": self.indesign_edit.text().strip(),
            "log_level": self.log_level_combo.currentData() or "INFO",
            "image_scale_percent": int(self.scale_spin.value()),
            "export_images": bool(self.export_images_cb.isChecked()),
            "export_preview": bool(self.export_preview_cb.isChecked()),
            "auto_open_result": bool(self.auto_open_cb.isChecked()),
        }

    def _browse_dir(self, edit: QLineEdit) -> None:
        start = edit.text().strip() or str(Path.home())
        chosen = QFileDialog.getExistingDirectory(self, t(self.lang, "choose_folder"), start)
        if chosen:
            edit.setText(chosen)

    def _browse_exe(self, edit: QLineEdit) -> None:
        start = edit.text().strip() or str(Path.home())
        chosen, _ = QFileDialog.getOpenFileName(self, t(self.lang, "choose_folder"), start, t(self.lang, "exe_filter"))
        if chosen:
            edit.setText(chosen)

    def _save_clicked(self) -> None:
        self.ctrl.save_settings(self.collect())

    def show_saved(self, message: str) -> None:
        self.status_label.setText(message)

    def retranslate(self) -> None:
        self.title.setText(t(self.lang, "settings_title"))
        self.subtitle.setText(t(self.lang, "settings_subtitle"))
        for key, lbl in self.labels.items():
            lbl.setText(t(self.lang, key))
        for btn in self.browse_btns.values():
            btn.setText(t(self.lang, "choose_folder"))
        self.export_images_cb.setText(t(self.lang, "set_export_images"))
        self.export_preview_cb.setText(t(self.lang, "set_export_preview"))
        self.auto_open_cb.setText(t(self.lang, "set_auto_open"))
        self.save_btn.setText(t(self.lang, "save_settings"))
        # keep language names native in their own script
        self.language_combo.setItemText(0, LANGUAGE_LABELS["en"])
        self.language_combo.setItemText(1, LANGUAGE_LABELS["ar"])
