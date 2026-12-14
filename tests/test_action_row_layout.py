"""Keep all bottom action labels readable at the compact window size."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QCoreApplication, QEvent
from PySide6.QtWidgets import QApplication, QStyle, QStyleOptionComboBox

from cove_converter.ui.main_window import MainWindow
from cove_converter.ui.theme import _stylesheet, unregister_theme_listener


def test_action_row_fits_at_minimum_window_size(monkeypatch, tmp_path):
    app = QApplication.instance() or QApplication([])
    previous_stylesheet = app.styleSheet()
    app.setStyleSheet(_stylesheet("dark"))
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
        app.setStyleSheet(previous_stylesheet)
