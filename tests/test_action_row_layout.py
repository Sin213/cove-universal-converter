"""Keep all bottom action labels readable at the compact window size."""
import os
from contextlib import ExitStack
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QCoreApplication, QEvent
from PySide6.QtGui import QFontDatabase, QFontInfo
from PySide6.QtWidgets import QApplication, QStyle, QStyleOptionComboBox

from cove_converter.ui.main_window import MainWindow
from cove_converter.ui.theme import MONO_STACK, SANS_STACK, _stylesheet, unregister_theme_listener


@pytest.fixture
def action_row_app():
    app = QApplication.instance() or QApplication([])
    previous_stylesheet = app.styleSheet()
    stylesheet = _stylesheet("dark")
    with ExitStack() as cleanup:
        # Windows offscreen Qt can have no fonts and measure each glyph as a
        # square. Supply system fonts so the test measures readable labels.
        windows_dir = os.environ.get("WINDIR")
        if (
            os.name == "nt"
            and windows_dir
            and app.platformName() == "offscreen"
            and not QFontInfo(app.font()).family()
        ):
            fonts_dir = Path(windows_dir) / "Fonts"
            # Courier New matches the 0.6-em advance of Qt's Windows monospace fallback.
            for filename, stack in (("segoeui.ttf", SANS_STACK), ("cour.ttf", MONO_STACK)):
                declaration = f"font-family: {stack};"
                assert declaration in stylesheet, f"Missing font declaration: {declaration}"
                path = fonts_dir / filename
                font_id = QFontDatabase.addApplicationFont(str(path))
                assert font_id >= 0, f"Could not load action-row test font {path}"
                cleanup.callback(QFontDatabase.removeApplicationFont, font_id)
                family, *_ = QFontDatabase.applicationFontFamilies(font_id)
                stylesheet = stylesheet.replace(declaration, f"font-family: '{family}', {stack};")

        cleanup.callback(app.setStyleSheet, previous_stylesheet)
        app.setStyleSheet(stylesheet)
        yield app


def test_action_row_fits_at_minimum_window_size(action_row_app, monkeypatch, tmp_path):
    app = action_row_app
    monkeypatch.setattr(MainWindow, "_warm_hwaccel", staticmethod(lambda: None))
    monkeypatch.setattr("cove_converter.updater.UpdateController.check", lambda self: None)
    window = MainWindow()
    try:
        window.resize(820, 560)
        window._add_files([tmp_path / "source.png"])
        window._batch_total = 2
        window._batch_done = window._batch_failed = 1
        window._announce_batch_done()
        window.open_file_btn.show()
        window.show_folder_btn.show()
        window.clear_failed_btn.setEnabled(True)
        window.show()
        app.processEvents()

        assert (window.width(), window.height()) == (820, 560)
        for control, label in (
            (window.open_file_btn, "Open file"),
            (window.show_folder_btn, "Show output folder"),
            (window.clear_failed_btn, "Clear Failed"),
            (window.clear_btn, "Clear"),
            (window.batch_format_combo, "Apply format to all"),
            (window.convert_btn, "Batch Convert All"),
            (window.gear_btn, "Quality settings"),
        ):
            assert control.isVisible(), label
            assert control.width() >= control.sizeHint().width(), label

        combo = window.batch_format_combo
        assert combo.currentIndex() == -1
        option = QStyleOptionComboBox()
        combo.initStyleOption(option)
        edit_field = combo.style().subControlRect(
            QStyle.ComplexControl.CC_ComboBox, option,
            QStyle.SubControl.SC_ComboBoxEditField, combo,
        )
        assert edit_field.width() >= combo.fontMetrics().horizontalAdvance(combo.placeholderText())

        assert window.status_msg.toolTip() == "✓ 1 of 2 done · ✗ 1 failed"
        window.clear_btn.click()
        assert window.status_msg.text() == window.status_msg.toolTip() == ""
    finally:
        window.close()
        unregister_theme_listener(window._on_theme_changed)
        window.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
