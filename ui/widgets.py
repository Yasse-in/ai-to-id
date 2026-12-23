"""Reusable widgets for the AI2ID Studio desktop UI."""
from __future__ import annotations

from typing import Any, Iterable

from PySide6.QtCore import Qt
from PySide6.QtGui import QBrush, QColor, QFont
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QScrollArea,
    QSizePolicy,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from .i18n import t
from .theme import BRAND_DARK, BRAND_GREY, BRAND_PINK, STATUS_COLORS


class Card(QFrame):
    """White rounded card with an optional section title and body layout."""

    def __init__(self, title: str | None = None, parent: QWidget | None = None, *, margins: int = 20) -> None:
        super().__init__(parent)
        self.setObjectName("Card")
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(margins, margins - 2, margins, margins)
        self._layout.setSpacing(12)
        self.title_label: QLabel | None = None
        if title is not None:
            self.set_title(title)

    def set_title(self, text: str) -> None:
        if self.title_label is None:
            self.title_label = QLabel(text)
            self.title_label.setObjectName("SectionTitle")
            self._layout.addWidget(self.title_label)
        else:
            self.title_label.setText(text)

    @property
    def body(self) -> QVBoxLayout:
        return self._layout

    def add(self, widget: QWidget, stretch: int = 0) -> None:
        self._layout.addWidget(widget, stretch)


class StatTile(QFrame):
    def __init__(self, value: str = "—", caption: str = "", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("StatTile")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 12, 14, 12)
        lay.setSpacing(3)
        self.value_label = QLabel(value)
        self.value_label.setObjectName("StatValue")
        self.caption_label = QLabel(caption)
        self.caption_label.setObjectName("StatLabel")
        self.caption_label.setWordWrap(True)
        lay.addWidget(self.value_label)
        lay.addWidget(self.caption_label)

    def set_value(self, value: str) -> None:
        self.value_label.setText(value)

    def set_caption(self, caption: str) -> None:
        self.caption_label.setText(caption)


class StatusBadge(QLabel):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("StatusBadge")
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        self._status = ""
        self._lang = "en"
        self.set_status("", "en")

    def set_status(self, status: str | None, lang: str) -> None:
        self._status = (status or "").upper()
        self._lang = lang
        self.set_status_text()

    def set_language(self, lang: str) -> None:
        self._lang = lang
        self.set_status_text()

    def set_status_text(self) -> None:
        from .i18n import display_status

        if not self._status:
            self.setText("—")
            self.setStyleSheet("background:#ECEEF1;color:#6B6E75;border-radius:14px;padding:7px 18px;font-size:11pt;font-weight:800;")
            return
        bg, fg, border = STATUS_COLORS.get(self._status, ("#ECEEF1", BRAND_GREY, "#D5D8DE"))
        self.setText(display_status(self._lang, self._status))
        self.setStyleSheet(
            f"background:{bg};color:{fg};border:1px solid {border};border-radius:14px;"
            "padding:7px 18px;font-size:11pt;font-weight:800;"
        )


class IssueTable(QTableWidget):
    """Read-only issues table accepting Issue objects or report issue dicts."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(0, 5, parent)
        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.setAlternatingRowColors(True)
        self.verticalHeader().setVisible(False)
        self.setShowGrid(False)
        self.setWordWrap(True)
        self.setMinimumHeight(140)
        hh = self.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        hh.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        hh.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        hh.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        hh.setSectionResizeMode(4, QHeaderView.ResizeMode.Stretch)

    def populate(self, issues: Iterable[Any], lang: str, empty_text: str | None = None) -> None:
        self.setHorizontalHeaderLabels([
            t(lang, "issues_table_severity"),
            t(lang, "issues_table_phase"),
            t(lang, "issues_table_code"),
            t(lang, "issues_table_item"),
            t(lang, "issues_table_message"),
        ])
        rows = list(issues)
        self.setRowCount(len(rows))
        for r, issue in enumerate(rows):
            if isinstance(issue, dict):
                severity = str(issue.get("severity") or "warning").lower()
                phase = str(issue.get("phase") or "general")
                code = str(issue.get("code") or "")
                item_id = str(issue.get("itemId") or issue.get("item_id") or "—")
                message = str(issue.get("message") or "")
            else:
                severity = str(getattr(issue, "severity", "warning")).lower()
                phase = str(getattr(issue, "phase", "general"))
                code = str(getattr(issue, "code", ""))
                item_id = str(getattr(issue, "item_id", None) or "—")
                message = str(getattr(issue, "message", ""))
            sev_label = t(lang, {"error": "sev_error", "warning": "sev_warning", "info": "sev_info"}.get(severity, "sev_info"))
            values = [sev_label, phase, code, item_id, message]
            color = {"error": "#B4232C", "warning": "#8A5300", "info": BRAND_GREY}.get(severity, BRAND_GREY)
            for c, val in enumerate(values):
                cell = QTableWidgetItem(val)
                cell.setToolTip(val)
                if c == 0:
                    f = QFont()
                    f.setBold(True)
                    cell.setFont(f)
                    cell.setForeground(QBrush(QColor(color)))
                if c == 2:
                    f = QFont("Cascadia Mono", 9)
                    cell.setFont(f)
                self.setItem(r, c, cell)
        # Size rows to wrapped content.
        self.resizeRowsToContents()
        if not rows and empty_text:
            self.setRowCount(1)
            cell = QTableWidgetItem(empty_text)
            cell.setForeground(QBrush(QColor("#6B6E75")))
            self.setItem(0, 0, cell)
            self.setSpan(0, 0, 1, 5)


def make_scroll_page() -> tuple[QScrollArea, QWidget, QVBoxLayout]:
    """Create a scrollable page body, returned as (scroll, body, root_layout)."""
    scroll = QScrollArea()
    scroll.setWidgetResizable(True)
    scroll.setFrameShape(QFrame.Shape.NoFrame)
    body = QWidget()
    body.setObjectName("ScrollBody")
    root = QVBoxLayout(body)
    root.setContentsMargins(28, 24, 28, 28)
    root.setSpacing(18)
    scroll.setWidget(body)
    return scroll, body, root


def page_header(title_label: QLabel, subtitle_label: QLabel) -> QVBoxLayout:
    title_label.setObjectName("PageTitle")
    title_label.setWordWrap(True)
    subtitle_label.setObjectName("PageSubtitle")
    subtitle_label.setWordWrap(True)
    lay = QVBoxLayout()
    lay.setSpacing(4)
    lay.addWidget(title_label)
    lay.addWidget(subtitle_label)
    return lay


def label_grid_rows(pairs: list[tuple[str, str]]) -> QWidget:
    """Simple two-column label/value grid built from (label, value) pairs."""
    from PySide6.QtWidgets import QGridLayout

    w = QWidget()
    grid = QGridLayout(w)
    grid.setContentsMargins(0, 0, 0, 0)
    grid.setHorizontalSpacing(18)
    grid.setVerticalSpacing(8)
    grid.setColumnStretch(1, 1)
    for row, (label, value) in enumerate(pairs):
        l = QLabel(label)
        l.setObjectName("Muted")
        l.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeading)
        v = QLabel(value)
        v.setWordWrap(True)
        v.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        grid.addWidget(l, row, 0)
        grid.addWidget(v, row, 1)
    return w
