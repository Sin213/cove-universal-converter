import json
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QCoreApplication, QEvent, QSettings
from PySide6.QtWidgets import QApplication, QMessageBox, QPushButton

from cove_converter import settings
from cove_converter.ui.outputs_dialog import OutputsDialog


@pytest.fixture
def dialog_settings(tmp_path, monkeypatch):
    path = str(tmp_path / "settings.ini")
    qs = QSettings(path, QSettings.Format.IniFormat)
    monkeypatch.setattr(settings, "QSettings", lambda *args: QSettings(path, QSettings.Format.IniFormat))
    return qs


@pytest.fixture
def open_dialog():
    app = QApplication.instance() or QApplication([])
    dialogs = []

    def create():
        dialog = OutputsDialog((".jpg", ".webp"), (".jpg",), settings.ConversionSettings())
        dialogs.append(dialog)
        return dialog

    yield create
    for dialog in dialogs:
        dialog.close()
        dialog.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    app.processEvents()


def test_output_selection_and_empty_selection_guard(open_dialog):
    dialog = open_dialog()
    assert dialog.selected_targets() == (".jpg",)
    dialog.checks[".webp"].setChecked(True)
    assert dialog.selected_targets() == (".jpg", ".webp")
    for check in dialog.checks.values():
        check.setChecked(False)
    assert not dialog.apply_button.isEnabled()


def test_builtin_is_first_and_protected_with_disclosure(open_dialog, dialog_settings, monkeypatch):
    store = settings.PresetStore()
    store.save("Web images", (".webp",), settings.ConversionSettings())
    saved_data = dialog_settings.value("presets/data")
    dialog = open_dialog()
    dialog.show()

    assert [dialog.names.itemText(i) for i in range(dialog.names.count())] == [
        settings.COMPRESS_MP4_PRESET_NAME, "Web images",
    ]
    assert dialog.preset_disclosure.isVisible()
    disclosure = dialog.preset_disclosure.text()
    for phrase in ("H.264 with AAC audio at 128 kbps", "Software encoding uses CRF 28",
                   "GPU encoder uses its equivalent quality target",
                   "Results and file sizes can differ by encoder", "Lossy compression reduces quality",
                   "Savings vary by file", "already-compressed files may shrink little",
                   "original stays unchanged", "beside it by default"):
        assert phrase in disclosure
    assert dialog.names.toolTip() == dialog.preset_disclosure.toolTip() == disclosure
    assert not dialog.delete_preset.isEnabled()
    dialog._delete()
    assert dialog_settings.value("presets/data") == saved_data

    warnings = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *args: warnings.append(args[1:]))
    dialog.name.setText(settings.COMPRESS_MP4_PRESET_NAME)
    next(button for button in dialog.findChildren(QPushButton) if button.text() == "Save selection").click()
    assert warnings == [("Cannot save preset", "This name is reserved for a built-in preset")]
    assert dialog_settings.value("presets/data") == saved_data

    dialog.names.setCurrentIndex(1)
    assert not dialog.preset_disclosure.isVisible()
    assert not dialog.names.toolTip()
    assert dialog.delete_preset.isEnabled()
    dialog.delete_preset.click()
    assert store.load() == {}
    assert dialog.names.count() == 1
    assert not dialog.delete_preset.isEnabled()


def test_legacy_preset_with_reserved_name_can_still_be_selected_and_deleted(open_dialog, dialog_settings):
    name = settings.COMPRESS_MP4_PRESET_NAME
    dialog_settings.setValue("presets/data", json.dumps({"version": 1, "presets": [
        {"name": name, "targets": [".jpg"], "quality": {}},
    ]}))
    dialog = open_dialog()
    assert dialog.names.itemText(0) == name
    assert dialog.names.itemText(1) == f"{name} (saved)"
    dialog.names.setCurrentIndex(1)
    dialog._apply_preset()
    assert dialog.preset.targets == (".jpg",)
    dialog.delete_preset.click()
    assert dialog.store.load() == {}
    assert dialog.names.currentText() == name


def test_colliding_preset_labels_apply_and_delete_the_intended_preset(open_dialog, dialog_settings):
    name = settings.COMPRESS_MP4_PRESET_NAME
    saved_label = f"{name} (saved)"
    numbered_label = f"{saved_label} [2]"
    legacy_label = f"{saved_label} [3]"
    dialog_settings.setValue("presets/data", json.dumps({"version": 1, "presets": [
        {"name": name, "targets": [".jpg"], "quality": {}},
        {"name": saved_label, "targets": [".webp"], "quality": {}},
        {"name": numbered_label, "targets": [".png"], "quality": {}},
    ]}))
    dialog = open_dialog()
    assert [dialog.names.itemText(i) for i in range(dialog.names.count())] == [
        name, legacy_label, saved_label, numbered_label,
    ]

    for label, real_name, target in ((legacy_label, name, ".jpg"), (saved_label, saved_label, ".webp")):
        dialog.names.setCurrentText(label)
        assert dialog.names.currentData() == real_name
        dialog._apply_preset()
        assert dialog.preset.targets == (target,)

    dialog.names.setCurrentText(legacy_label)
    dialog.delete_preset.click()
    assert list(dialog.store.load()) == [saved_label, numbered_label]
    dialog.names.setCurrentText(saved_label)
    dialog.delete_preset.click()
    assert list(dialog.store.load()) == [numbered_label]
