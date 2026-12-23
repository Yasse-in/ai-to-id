"""Offscreen UI smoke tests: bilingual window, pages, settings persistence, results rendering."""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from app import paths as app_paths  # noqa: E402
from app.config import AppConfig, RecentEntry, RecentStore  # noqa: E402
from conversion.pipeline import ConversionResult  # noqa: E402
from core.models import Issue  # noqa: E402
from ui.i18n import t  # noqa: E402
from ui.main_window import MainWindow  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
SAMPLE = ROOT / "tests" / "fixtures" / "sample_mixed.ai"


@pytest.fixture(scope="session")
def qapp():
    app = QApplication.instance() or QApplication(sys.argv[:1])
    return app


@pytest.fixture
def isolated_appdata(tmp_path, monkeypatch):
    appdata = tmp_path / "appdata"
    appdata.mkdir()
    monkeypatch.setenv("APPDATA", str(appdata))
    return appdata


def _config(tmp_path: Path) -> AppConfig:
    return AppConfig(
        workspace_dir=str(tmp_path / "workspace"),
        default_output_dir=str(tmp_path / "out"),
        language="en",
        log_level="INFO",
    )


def _window(tmp_path: Path, qapp, appdata: Path, lang: str = "en") -> MainWindow:
    cfg = _config(tmp_path)
    cfg.language = lang
    recent = RecentStore(path=appdata / "recent.json", limit=8)
    return MainWindow(cfg, recent)


def test_window_builds_all_pages_and_switches_language(tmp_path, qapp, isolated_appdata):
    win = _window(tmp_path, qapp, isolated_appdata)
    win.show()
    try:
        assert set(win.nav_buttons) == {"home", "analysis", "conversion", "results", "settings"}
        assert [win.nav_buttons[k].text() for k in ("home", "analysis", "conversion", "results", "settings")] == [
            "Home", "Analysis", "Conversion", "Results", "Settings",
        ]
        assert win.stack.count() == 5
        for key in ("home", "analysis", "conversion", "results", "settings", "home"):
            win.show_page(key)
            assert win.stack.currentWidget() is win.pages[key]
            assert win.nav_buttons[key].isChecked()
        # select a real source; convert becomes available
        win.set_source(str(SAMPLE))
        assert win.source_path == str(SAMPLE)
        assert win.home_page.convert_btn.isEnabled()
        assert win.home_page.analyze_btn.isEnabled()
        assert SAMPLE.name in win.home_page.source_name_label.text()
        # toggle to Arabic: layout direction flips and texts are translated
        win.toggle_language()
        assert win.lang == "ar"
        assert qapp.layoutDirection() == Qt.LayoutDirection.RightToLeft
        assert win.nav_buttons["home"].text() == "الرئيسية"
        assert win.nav_buttons["settings"].text() == "الإعدادات"
        assert win.brand_tagline.text() == t("ar", "app_tagline")
        assert win.home_page.title.text() == t("ar", "home_title")
        assert win.config.language == "ar"
        # toggle back to English
        win.toggle_language()
        assert win.lang == "en" and qapp.layoutDirection() == Qt.LayoutDirection.LeftToRight
        assert win.nav_buttons["results"].text() == "Results"
    finally:
        win.close()


def test_invalid_source_extension_is_rejected_without_changing_selection(tmp_path, qapp, isolated_appdata, monkeypatch):
    win = _window(tmp_path, qapp, isolated_appdata)
    warnings: list[str] = []
    monkeypatch.setattr("ui.main_window.QMessageBox.warning", lambda *a, **k: warnings.append(str(a)))
    bad = tmp_path / "not_an_ai.pdf"
    bad.write_bytes(b"%PDF")
    win.set_source(str(bad))
    assert win.source_path == ""
    assert warnings and ".ai" in warnings[0]
    assert not win.home_page.convert_btn.isEnabled()
    win.close()


def test_settings_save_persists_config_and_changes_language(tmp_path, qapp, isolated_appdata):
    win = _window(tmp_path, qapp, isolated_appdata)
    try:
        new_ws = tmp_path / "custom_ws"
        new_out = tmp_path / "custom_out"
        data = win.settings_page.collect()
        data.update({
            "language": "ar",
            "workspace_dir": str(new_ws),
            "default_output_dir": str(new_out),
            "log_level": "DEBUG",
            "image_scale_percent": 300,
            "export_images": False,
            "export_preview": False,
            "auto_open_result": True,
        })
        win.save_settings(data)
        cfg_file = isolated_appdata / "ai-to-id" / "config.json"
        assert cfg_file.is_file()
        saved = json.loads(cfg_file.read_text(encoding="utf-8"))
        assert saved["language"] == "ar" and saved["workspace_dir"] == str(new_ws)
        assert saved["default_output_dir"] == str(new_out)
        assert saved["log_level"] == "DEBUG" and saved["image_scale_percent"] == 300
        assert saved["export_images"] is False and saved["auto_open_result"] is True
        assert win.lang == "ar" and win.config.language == "ar"
        assert qapp.layoutDirection() == Qt.LayoutDirection.RightToLeft
        assert win.settings_page.status_label.text() != ""
        # session output adopted the new default
        assert win.output_dir == str(new_out)
        # conversion page defaults follow settings
        assert win.conversion_page.scale_spin.value() == 300
        assert win.conversion_page.export_images_cb.isChecked() is False
        win.set_language("en", persist=False)
        assert win.lang == "en" and win.settings_page.language_combo.currentData() == "en"
    finally:
        win.close()


def test_results_page_renders_success_with_warnings_in_both_languages(tmp_path, qapp, isolated_appdata):
    from PIL import Image

    out_dir = tmp_path / "out"
    out_dir.mkdir()
    indd = out_dir / "doc.indd"
    indd.write_bytes(b"INDD")
    preview = out_dir / "doc_preview.png"
    Image.new("RGB", (320, 200), "#DE3365").save(preview, "PNG")
    report_json = out_dir / "doc_report.json"
    report_md = out_dir / "doc_report.md"
    report = {
        "schemaVersion": "1.0", "status": "SUCCESS WITH WARNINGS", "jobId": "job_ui",
        "output": {"inddPath": str(indd), "published": True, "previewPath": str(preview),
                   "reportJsonPath": str(report_json), "reportMarkdownPath": str(report_md),
                   "assets": [{"relativePath": "Assets/ai2id_x_raster_0001.png", "bytes": 10}]},
        "summary": {"textFramesPlanned": 5, "textFramesVerified": 5, "charactersPlanned": 161, "charactersVerified": 161,
                    "charactersMatched": 161, "allTextExact": True, "allFormattingExact": True,
                    "maxBaselineDriftPt": 0.01, "linksVerified": 1, "imagesPlanned": 1, "overflows": []},
        "issueCounts": {"errors": 0, "warnings": 1, "info": 0},
        "issues": [{"severity": "warning", "phase": "import", "code": "CLIPPING_MASK_APPROXIMATED", "itemId": "G1", "message": "Group G1 is a clipping group."}],
    }
    report_json.write_text(json.dumps(report), encoding="utf-8")
    report_md.write_text("# report", encoding="utf-8")
    result = ConversionResult(
        status="SUCCESS WITH WARNINGS", job_id="job_ui", source_path=str(SAMPLE), output_path=str(indd),
        package_dir=str(tmp_path / "pkg"), workspace_dir=str(tmp_path / "ws"),
        report_json=str(report_json), report_markdown=str(report_md),
        issues=[Issue(code="CLIPPING_MASK_APPROXIMATED", message="Group G1 is a clipping group.", item_id="G1", severity="warning", phase="import")],
        report=report, duration_s=1.0, published=True,
    )
    win = _window(tmp_path, qapp, isolated_appdata)
    try:
        win.results_page.show_result(result)
        win.show_page("results")
        assert win.results_page.status_badge.text() == t("en", "status_warnings")
        assert win.results_page.status_badge.text() == "SUCCESS WITH WARNINGS"
        assert win.results_page.issue_table.rowCount() == 1
        assert win.results_page.issue_table.item(0, 2).text() == "CLIPPING_MASK_APPROXIMATED"
        # preview pixmap was loaded
        from PySide6.QtWidgets import QLabel
        labels = win.results_page.results_container.findChildren(QLabel)
        assert any(l.pixmap() is not None and not l.pixmap().isNull() for l in labels)
        # switch to Arabic: badge, headers and issues retranslate
        win.set_language("ar", persist=False)
        assert win.results_page.status_badge.text() == t("ar", "status_warnings")
        assert win.results_page.issue_table.horizontalHeaderItem(0).text() == t("ar", "issues_table_severity")
        assert win.results_page.issue_table.item(0, 0).text() == t("ar", "sev_warning")
        # empty state in English
        win.set_language("en", persist=False)
        win.results_page.show_result(None)
        assert win.results_page.results_container.isHidden() and not win.results_page.empty_label.isHidden()
        assert win.results_page.empty_label.text() == t("en", "results_empty")
    finally:
        win.close()


def test_home_recent_entries_and_clear(tmp_path, qapp, isolated_appdata):
    appdata = isolated_appdata
    cfg = _config(tmp_path)
    store = RecentStore(path=appdata / "recent.json", limit=8)
    store.record(RecentEntry(source_path=str(SAMPLE), output_path=str(tmp_path / "out" / "sample_mixed.indd"),
                             when="2026-12-22 10:00", status="SUCCESS", frames=5, chars=161))
    win = MainWindow(cfg, store)
    try:
        assert win.home_page.recent_list.count() == 1
        text = win.home_page.recent_list.item(0).text()
        assert "sample_mixed.ai" in text and "SUCCESS" in text
        win.set_language("ar", persist=False)
        assert "ناجح" in win.home_page.recent_list.item(0).text()
        win.clear_recent()
        assert win.home_page.recent_list.count() == 0
        assert win.recent.entries == []
    finally:
        win.close()
