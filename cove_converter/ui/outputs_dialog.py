"""Compact output selection and named presets, shared by row and batch UI."""
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QGridLayout,
    QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPushButton, QVBoxLayout,
)

from cove_converter.settings import COMPRESS_MP4_PRESET_NAME, PresetStore, compress_mp4_preset


class OutputsDialog(QDialog):
    def __init__(self, formats, selected, quality, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Output formats and presets")
        self.setMinimumWidth(440)
        self.quality = quality
        self.store = PresetStore()
        self.preset = None
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("Select one or more output formats:"))
        grid = QGridLayout()
        self.checks = {}
        for index, target in enumerate(formats):
            check = QCheckBox(target)
            check.setChecked(target in selected)
            self.checks[target] = check
            grid.addWidget(check, index // 6, index % 6)
            check.toggled.connect(self._selection_changed)
        layout.addLayout(grid)
        if not formats:
            layout.addWidget(QLabel("These files share no output format. Apply a compatible preset below."))
        self.apply_all = QCheckBox("Apply to all compatible queued files")
        layout.addWidget(self.apply_all)
        layout.addWidget(QLabel("Presets include formats and quality settings."))
        self.names = QComboBox()
        layout.addWidget(self.names)
        self.preset_disclosure = QLabel(
            "Re-encodes video as H.264 with AAC audio at 128 kbps. Software encoding uses CRF 28. "
            "A detected GPU encoder uses its equivalent quality target. Results and file sizes "
            "can differ by encoder. "
            "Lossy compression reduces quality. Savings vary by file, and already-compressed "
            "files may shrink little. The original stays unchanged. A new file is written "
            "beside it by default."
        )
        self.preset_disclosure.setWordWrap(True)
        self.preset_disclosure.setToolTip(self.preset_disclosure.text())
        layout.addWidget(self.preset_disclosure)
        actions = QHBoxLayout()
        apply_preset = QPushButton("Apply preset")
        apply_preset.clicked.connect(self._apply_preset)
        self.delete_preset = QPushButton("Delete preset")
        self.delete_preset.clicked.connect(self._delete)
        self.names.currentIndexChanged.connect(self._preset_changed)
        actions.addWidget(apply_preset)
        actions.addWidget(self.delete_preset)
        layout.addLayout(actions)
        save_row = QHBoxLayout()
        self.name = QLineEdit()
        self.name.setMaxLength(80)
        self.name.setPlaceholderText("Preset name")
        save = QPushButton("Save selection")
        save.clicked.connect(self._save)
        save_row.addWidget(self.name)
        save_row.addWidget(save)
        layout.addLayout(save_row)
        layout.addWidget(QLabel("Unsupported preset targets are skipped and reported.\nOutputs use the chosen destination; successful outputs are kept if another fails."))
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Apply | QDialogButtonBox.StandardButton.Cancel)
        self.apply_button = buttons.button(QDialogButtonBox.StandardButton.Apply)
        self.apply_button.clicked.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self._reload()
        self._selection_changed()

    def selected_targets(self):
        return tuple(target for target, check in self.checks.items() if check.isChecked())

    def _selection_changed(self):
        if hasattr(self, "apply_button"):
            self.apply_button.setEnabled(bool(self.selected_targets()))

    def _reload(self):
        self.presets = self.store.load()
        self.names.clear()
        self.names.addItem(COMPRESS_MP4_PRESET_NAME)
        for name in self.presets:
            label = name
            if name == COMPRESS_MP4_PRESET_NAME:
                saved_label = f"{name} (saved)"
                label = saved_label
                suffix = 2
                while label in self.presets:
                    label = f"{saved_label} [{suffix}]"
                    suffix += 1
            self.names.addItem(label, name)

    def _preset_changed(self, index):
        self.delete_preset.setEnabled(index > 0)
        self.preset_disclosure.setVisible(index == 0)
        self.names.setToolTip(self.preset_disclosure.text() if index == 0 else "")

    def _save(self):
        try:
            self.store.save(self.name.text(), self.selected_targets(), self.quality)
        except ValueError as exc:
            QMessageBox.warning(self, "Cannot save preset", str(exc))
            return
        self._reload()

    def _delete(self):
        name = self.names.currentData()
        if name is None:
            return
        try:
            self.store.delete(name)
        except ValueError as exc:
            QMessageBox.warning(self, "Cannot delete preset", str(exc))
        self._reload()

    def _apply_preset(self):
        if self.names.currentIndex() == 0:
            self.preset = compress_mp4_preset()
        else:
            self.preset = self.presets.get(self.names.currentData())
        if self.preset is not None:
            self.accept()
