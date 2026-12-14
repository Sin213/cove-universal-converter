from __future__ import annotations

import threading
from dataclasses import replace
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import (
    QEasingCurve,
    QEvent,
    QPoint,
    QPropertyAnimation,
    QSignalBlocker,
    QSize,
    Qt,
    QTimer,
    Signal,
)
from PySide6.QtGui import (
    QAction,
    QDragEnterEvent,
    QDragLeaveEvent,
    QDragMoveEvent,
    QDropEvent,
    QFont,
    QIcon,
    QKeySequence,
    QMouseEvent,
    QPainter,
    QPixmap,
    QShortcut,
)
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QGraphicsOpacityEffect,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QSizeGrip,
    QSizePolicy,
    QTableWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from cove_converter import __version__, updater
from cove_converter.binaries import resource_path
from cove_converter.system_open import open_local
from cove_converter.engines import worker_for
from cove_converter.routing import (
    SUPPORTED_FORMATS,
    common_targets,
    effective_suffix,
    engine_for,
    info_for,
    targets_for,
)
from cove_converter.settings import ConversionSettings, load_settings
from cove_converter.ui.drop_zone import DropZone
from cove_converter.ui.file_row import ConversionJob, FileRow, path_key, unique_path
from cove_converter.ui.formats_dialog import FormatsDialog
from cove_converter.ui.quality_dialog import QualityDialog
from cove_converter.ui.theme import (
    category_for,
    current_theme,
    register_theme_listener,
    theme_color,
    toggle_theme,
)


_COL_FILE, _COL_TARGET, _COL_PROGRESS, _COL_STATUS = range(4)
_MAX_LOG_ENTRIES = 200
_SUBTITLE_STYLE_WARNING = (
    "Warning: converting ASS/SSA to SRT removes styling, karaoke, and positioning."
)


def _target_tooltip(source_ext: str, target_ext: str) -> str:
    if source_ext in {".ass", ".ssa"} and target_ext == ".srt":
        return _SUBTITLE_STYLE_WARNING
    return "Choose the output format"


# ---------------------------------------------------------------------------
# Inline SVG icons (so the bundle doesn't need separate icon assets)
# ---------------------------------------------------------------------------

_SVG_MIN = b"""<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 12 12' fill='none'
 stroke='currentColor' stroke-width='1.4' stroke-linecap='round'><path d='M2 6h8'/></svg>"""

_SVG_MAX = b"""<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 12 12' fill='none'
 stroke='currentColor' stroke-width='1.2'><rect x='2.5' y='2.5' width='7' height='7' rx='0.5'/></svg>"""

_SVG_CLOSE = b"""<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 12 12' fill='none'
 stroke='currentColor' stroke-width='1.4' stroke-linecap='round'><path d='M3 3l6 6M9 3l-6 6'/></svg>"""

_SVG_ARROW = b"""<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none'
 stroke='currentColor' stroke-width='2.2' stroke-linecap='round' stroke-linejoin='round'>
 <path d='M5 12h14'/><path d='m13 6 6 6-6 6'/></svg>"""

_SVG_GEAR = b"""<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none'
 stroke='currentColor' stroke-width='1.7' stroke-linecap='round' stroke-linejoin='round'>
 <circle cx='12' cy='12' r='3'/>
 <path d='M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 1 1-4 0v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 1 1 0-4h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06a1.65 1.65 0 0 0 1.82.33H9a1.65 1.65 0 0 0 1-1.51V3a2 2 0 1 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82V9a1.65 1.65 0 0 0 1.51 1H21a2 2 0 1 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1Z'/>
</svg>"""

_SVG_FOLDER = b"""<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none'
 stroke='currentColor' stroke-width='1.8' stroke-linecap='round' stroke-linejoin='round'>
 <path d='M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V7Z'/></svg>"""

_SVG_FOLDER_OPEN = b"""<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none'
 stroke='currentColor' stroke-width='1.8' stroke-linecap='round' stroke-linejoin='round'>
 <path d='M6 14 4 19a1 1 0 0 0 .94 1.34h13.45a1 1 0 0 0 .95-.69l1.93-5.85A1 1 0 0 0 20.32 12H8.06a1 1 0 0 0-.95.69L6 14Z'/>
 <path d='M3 17V6a2 2 0 0 1 2-2h3l2 2h6a2 2 0 0 1 2 2v3'/></svg>"""

_SVG_FILE_OPEN = b"""<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none'
 stroke='currentColor' stroke-width='1.8' stroke-linecap='round' stroke-linejoin='round'>
 <path d='M14 3v4a1 1 0 0 0 1 1h4'/>
 <path d='M19 9v10a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h7'/>
 <path d='m15 14 4-4M19 14v-4h-4'/></svg>"""

_SVG_X_SMALL = b"""<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 10 10' fill='none'
 stroke='currentColor' stroke-width='1.6' stroke-linecap='round'><path d='M2 2l6 6M8 2l-6 6'/></svg>"""

_SVG_FILE = b"""<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none'
 stroke='currentColor' stroke-width='1.6' stroke-linecap='round' stroke-linejoin='round'>
 <path d='M14 3v4a1 1 0 0 0 1 1h4'/>
 <path d='M17 21H7a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h7l5 5v11a2 2 0 0 1-2 2Z'/></svg>"""

_SVG_SUN = b"""<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none'
 stroke='currentColor' stroke-width='1.75' stroke-linecap='round' stroke-linejoin='round'>
 <circle cx='12' cy='12' r='4'/>
 <path d='M12 2v2'/><path d='M12 20v2'/>
 <path d='M4.93 4.93l1.41 1.41'/><path d='M17.66 17.66l1.41 1.41'/>
 <path d='M2 12h2'/><path d='M20 12h2'/>
 <path d='M4.93 19.07l1.41-1.41'/><path d='M17.66 6.34l1.41-1.41'/></svg>"""

_SVG_MOON = b"""<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none'
 stroke='currentColor' stroke-width='1.75' stroke-linecap='round' stroke-linejoin='round'>
 <path d='M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79Z'/></svg>"""


_PIXMAP_CACHE: dict[tuple[int, int, str | None, float], QPixmap] = {}


def _screen_dpr() -> float:
    from PySide6.QtGui import QGuiApplication
    screen = QGuiApplication.primaryScreen()
    return float(screen.devicePixelRatio()) if screen is not None else 1.0


def _icon_pixmap(svg_bytes: bytes, size: int, color: str | None = None) -> QPixmap:
    """Render an inline SVG into a transparent, HiDPI-aware QPixmap.

    Cached by ``(svg_id, size, color)`` so the same icon isn't re-rasterized
    every time it's used."""
    dpr = _screen_dpr()
    # DPR is part of the key: on mixed-DPI multi-monitor setups a pixmap
    # rasterised for one screen must not be reused on another.
    key = (id(svg_bytes), size, color, dpr)
    cached = _PIXMAP_CACHE.get(key)
    if cached is not None:
        return cached

    src = svg_bytes
    if color and b"currentColor" in src:
        src = src.replace(b"currentColor", color.encode())
    px = max(1, int(round(size * dpr)))
    renderer = QSvgRenderer(src)
    pm = QPixmap(px, px)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    renderer.render(p)
    p.end()
    pm.setDevicePixelRatio(dpr)
    _PIXMAP_CACHE[key] = pm
    return pm


def _hidpi_pixmap(path: Path, size: int) -> QPixmap:
    """Load a raster icon and scale to ``size`` logical pixels with crisp
    HiDPI handling — render at ``size * devicePixelRatio`` physical pixels
    and tag the pixmap so Qt draws it at the right logical size."""
    src = QPixmap(str(path))
    if src.isNull():
        return src
    dpr = _screen_dpr()
    px = max(1, int(round(size * dpr)))
    pm = src.scaled(
        px, px,
        Qt.AspectRatioMode.KeepAspectRatio,
        Qt.TransformationMode.SmoothTransformation,
    )
    pm.setDevicePixelRatio(dpr)
    return pm


def _make_icon_button(svg: bytes, size: int = 14, *, object_name: str = "tbBtn",
                      tooltip: str = "", color: str = "#ececf1",
                      parent=None) -> QToolButton:
    btn = QToolButton(parent)
    btn.setObjectName(object_name)
    btn.setIcon(QIcon(_icon_pixmap(svg, size, color=color)))
    btn.setIconSize(QSize(size, size))
    btn.setCursor(Qt.CursorShape.PointingHandCursor)
    if tooltip:
        btn.setToolTip(tooltip)
    return btn


# ---------------------------------------------------------------------------
# Title bar
# ---------------------------------------------------------------------------


class TitleBar(QFrame):
    """Frameless-window title bar: icon + centered title/version + theme/min/max/close.

    Drag anywhere on the bar (outside the buttons) to move the window using
    the platform's native window-move (so it works across X11/Wayland)."""

    minimize_clicked = Signal()
    maximize_clicked = Signal()
    close_clicked = Signal()
    theme_toggle_clicked = Signal()

    HEIGHT = 44

    def __init__(self, version: str, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("titleBar")
        self.setFixedHeight(self.HEIGHT)
        self.setMouseTracking(True)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 0, 6, 0)
        layout.setSpacing(12)

        # ---- Icon (no surrounding box; icon stands on its own) ----
        icon_label = QLabel(self)
        icon_label.setObjectName("tbIcon")
        icon_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        icon_label.setFixedSize(28, 28)
        icon_path = resource_path("cove_icon.png")
        if icon_path.is_file():
            icon_label.setPixmap(_hidpi_pixmap(icon_path, 26))
        layout.addWidget(icon_label)

        layout.addStretch(1)

        # ---- Centered title (overlaid so the spacers stay flexible) ----
        center_wrap = QWidget(self)
        center_wrap.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        center_lay = QHBoxLayout(center_wrap)
        center_lay.setContentsMargins(0, 0, 0, 0)
        center_lay.setSpacing(10)
        center_lay.setAlignment(Qt.AlignmentFlag.AlignCenter)

        title = QLabel("Cove Universal Converter", center_wrap)
        title.setObjectName("tbTitle")
        center_lay.addWidget(title)

        version_chip = QLabel(f"v{version}", center_wrap)
        version_chip.setObjectName("tbVersion")
        center_lay.addWidget(version_chip)

        self._center_wrap = center_wrap
        center_wrap.setParent(self)
        center_wrap.show()

        # ---- Window controls ----
        controls = QWidget(self)
        ctrl_lay = QHBoxLayout(controls)
        ctrl_lay.setContentsMargins(0, 0, 0, 0)
        ctrl_lay.setSpacing(2)

        # Theme toggle (sun in dark mode → click to go light; moon in light
        # mode → click to go dark). Mirrors the upscaler ThemeToggle pattern.
        self._btn_theme = _make_icon_button(
            self._theme_icon_svg(), 14,
            tooltip=self._theme_tooltip(),
            color=theme_color("text"),
            parent=controls,
        )
        self._btn_theme.setFixedSize(36, 30)

        self._btn_min = _make_icon_button(
            _SVG_MIN, 12, tooltip="Minimize",
            color=theme_color("text"), parent=controls,
        )
        self._btn_min.setFixedSize(36, 30)
        self._btn_max = _make_icon_button(
            _SVG_MAX, 12, tooltip="Maximize",
            color=theme_color("text"), parent=controls,
        )
        self._btn_max.setFixedSize(36, 30)
        self._btn_close = _make_icon_button(
            _SVG_CLOSE, 12,
            object_name="tbBtnClose", tooltip="Close",
            color=theme_color("text"), parent=controls,
        )
        self._btn_close.setFixedSize(36, 30)

        self._btn_theme.clicked.connect(self.theme_toggle_clicked.emit)
        self._btn_min.clicked.connect(self.minimize_clicked.emit)
        self._btn_max.clicked.connect(self.maximize_clicked.emit)
        self._btn_close.clicked.connect(self.close_clicked.emit)

        ctrl_lay.addWidget(self._btn_theme)
        ctrl_lay.addWidget(self._btn_min)
        ctrl_lay.addWidget(self._btn_max)
        ctrl_lay.addWidget(self._btn_close)
        layout.addWidget(controls)

    @staticmethod
    def _theme_icon_svg() -> bytes:
        # Sun in dark mode (click → light), moon in light mode (click → dark).
        return _SVG_SUN if current_theme() == "dark" else _SVG_MOON

    @staticmethod
    def _theme_tooltip() -> str:
        return ("Switch to light mode" if current_theme() == "dark"
                else "Switch to dark mode")

    def apply_theme(self, _theme: str) -> None:
        """Re-render every titlebar icon in the current theme's text colour
        and swap the toggle's sun/moon. Called by MainWindow's theme listener."""
        text = theme_color("text")
        self._btn_theme.setIcon(QIcon(_icon_pixmap(self._theme_icon_svg(), 14, color=text)))
        self._btn_theme.setToolTip(self._theme_tooltip())
        self._btn_min.setIcon(QIcon(_icon_pixmap(_SVG_MIN, 12, color=text)))
        self._btn_max.setIcon(QIcon(_icon_pixmap(_SVG_MAX, 12, color=text)))
        self._btn_close.setIcon(QIcon(_icon_pixmap(_SVG_CLOSE, 12, color=text)))

    def resizeEvent(self, event):  # noqa: N802
        super().resizeEvent(event)
        # Center the title overlay across the full bar width.
        self._center_wrap.setGeometry(0, 0, self.width(), self.HEIGHT)

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            handle = self.window().windowHandle()
            if handle is not None:
                handle.startSystemMove()
                event.accept()
                return
        super().mousePressEvent(event)

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self.maximize_clicked.emit()
            event.accept()
            return
        super().mouseDoubleClickEvent(event)


# ---------------------------------------------------------------------------
# Per-row widgets in the queue table
# ---------------------------------------------------------------------------


class _FileCell(QWidget):
    """File column: format-tinted ext badge + name + size, vertically centered."""

    def __init__(self, name: str, size: str, ext: str, parent=None) -> None:
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 6, 8, 6)
        layout.setSpacing(10)
        layout.setAlignment(Qt.AlignmentFlag.AlignVCenter)

        badge = QLabel(ext.replace(".", "").upper(), self)
        badge.setObjectName("fbadge")
        badge.setProperty("cat", category_for(ext))
        badge.setFixedSize(34, 28)
        badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(badge, alignment=Qt.AlignmentFlag.AlignVCenter)

        text_wrap = QWidget(self)
        text_col = QVBoxLayout(text_wrap)
        text_col.setContentsMargins(0, 0, 0, 0)
        text_col.setSpacing(2)
        text_col.setAlignment(Qt.AlignmentFlag.AlignVCenter)

        self._name = QLabel(name, text_wrap)
        self._name.setObjectName("fname")
        self._name.setToolTip(name)
        self._name.setTextInteractionFlags(Qt.TextInteractionFlag.NoTextInteraction)
        # Allow truncation rather than overflowing the cell.
        self._name.setMinimumWidth(0)
        self._name.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        text_col.addWidget(self._name)

        self._size = QLabel(size, text_wrap)
        self._size.setObjectName("fsize")
        text_col.addWidget(self._size)
        layout.addWidget(text_wrap, stretch=1, alignment=Qt.AlignmentFlag.AlignVCenter)


class _TargetCombo(QComboBox):
    def __init__(self, ext: str, current: str, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("qtarget")
        for t in targets_for(ext):
            self.addItem(t)
        self.setCurrentText(current)
        self.setCursor(Qt.CursorShape.PointingHandCursor)


class _ProgressCell(QWidget):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(8, 8, 12, 8)
        layout.setSpacing(10)

        self.bar = QProgressBar(self)
        self.bar.setObjectName("qbar")
        self.bar.setRange(0, 100)
        self.bar.setValue(0)
        self.bar.setTextVisible(False)
        self.bar.setFixedHeight(6)
        layout.addWidget(self.bar, stretch=1)

        self.pct = QLabel("—", self)
        self.pct.setObjectName("qpct")
        self.pct.setMinimumWidth(36)
        self.pct.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        layout.addWidget(self.pct)

    def set_progress(self, pct: int, *, state: str = "") -> None:
        self.bar.setValue(int(pct))
        # Only re-polish when the state actually changes — repolishing on
        # every progress tick is expensive and visually pointless.
        if self.bar.property("state") != state:
            self.bar.setProperty("state", state)
            self.bar.style().unpolish(self.bar)
            self.bar.style().polish(self.bar)
        if state == "done":
            self.pct.setText("100%")
        elif state == "ready":
            self.pct.setText("—")
        else:
            self.pct.setText(f"{int(pct)}%")


class _StatusCell(QWidget):
    _LABELS = {
        "ready":      ("Ready",      ""),
        "queued":     ("Queued",     "queued"),
        "processing": ("Processing", "processing"),
        "done":       ("Done",       "done"),
        "failed":     ("Failed",     "failed"),
        "unsupported": ("Unsupported", "failed"),
        "cancelled":  ("Cancelled",  ""),
    }

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(8, 8, 14, 8)
        layout.setSpacing(8)
        layout.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

        self.convert_btn = QPushButton("Convert", self)
        self.convert_btn.setObjectName("btnRowConvert")
        self.convert_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.convert_btn.setFixedHeight(24)
        self.convert_btn.setMinimumWidth(74)
        layout.addWidget(self.convert_btn)

        self.chip = QLabel("Ready", self)
        self.chip.setObjectName("statChip")
        self.chip.setProperty("state", "")
        layout.addWidget(self.chip)

    def set_state(self, state: str, label: str | None = None) -> None:
        cfg = self._LABELS.get(state, ("Ready", ""))
        self.chip.setText(label or cfg[0])
        if self.chip.property("state") != cfg[1]:
            self.chip.setProperty("state", cfg[1])
            self.chip.style().unpolish(self.chip)
            self.chip.style().polish(self.chip)

        # Convert button visibility/enabled follows status:
        #   Done            → hidden (open-file affordance takes over)
        #   Queued/Processing → visible but disabled
        #   anything else   → visible and enabled (Ready / Failed / etc.)
        if state == "done":
            self.convert_btn.setVisible(False)
        else:
            self.convert_btn.setVisible(True)
            self.convert_btn.setEnabled(state not in ("queued", "processing"))


# ---------------------------------------------------------------------------
# Toast
# ---------------------------------------------------------------------------


class _Toast(QFrame):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("toast")
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(14, 9, 16, 9)
        layout.setSpacing(10)

        self._pip = QLabel(self)
        self._pip.setObjectName("toastPip")
        self._pip.setFixedSize(7, 7)
        layout.addWidget(self._pip)

        self._label = QLabel("", self)
        self._label.setObjectName("toastText")
        layout.addWidget(self._label)

        effect = QGraphicsOpacityEffect(self)
        effect.setOpacity(0.0)
        self.setGraphicsEffect(effect)
        self._effect = effect

        self._anim = QPropertyAnimation(effect, b"opacity", self)
        self._anim.setDuration(180)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._fading_out = False
        self._anim.finished.connect(self._on_anim_finished)

        self._hide_timer = QTimer(self)
        self._hide_timer.setSingleShot(True)
        self._hide_timer.timeout.connect(self._fade_out)
        self.hide()

    def show_message(self, text: str, kind: str = "good") -> None:
        self._label.setText(text)
        color = {"good": "#3ddc97", "warn": "#ffb454", "bad": "#ff6b6b"}.get(kind, "#3ddc97")
        self._pip.setStyleSheet(f"background: {color}; border-radius: 3px;")
        # Anchored just below the title bar so it never overlaps the action
        # row at the bottom (which now hosts the "Show output folder" button).
        parent = self.parentWidget()
        if parent is not None:
            self.adjustSize()
            pw = parent.width()
            self.move((pw - self.width()) // 2, 56)
        self.show()
        self.raise_()
        self._anim.stop()
        self._fading_out = False
        self._anim.setStartValue(self._effect.opacity())
        self._anim.setEndValue(1.0)
        self._anim.start()
        self._hide_timer.start(2400)

    def _fade_out(self) -> None:
        self._anim.stop()
        self._fading_out = True
        self._anim.setStartValue(self._effect.opacity())
        self._anim.setEndValue(0.0)
        self._anim.start()

    def _on_anim_finished(self) -> None:
        if self._fading_out and self._effect.opacity() < 0.05:
            self.hide()
            self._fading_out = False


# ---------------------------------------------------------------------------
# Main window
# ---------------------------------------------------------------------------


# Width of resize-grip border around the frameless window.
_RESIZE_MARGIN = 8


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle(f"Cove Universal Converter v{__version__}")
        self.resize(1000, 700)
        self.setMinimumSize(820, 560)

        # Frameless + transparent so the rounded chrome shows.
        self.setWindowFlags(self.windowFlags() | Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        # Visible SE-corner resize grip so the user has a discoverable
        # affordance. startSystemResize() at the edge still works.
        self._size_grip = QSizeGrip(self)
        self._size_grip.setFixedSize(16, 16)
        self._size_grip.raise_()
        self.setMouseTracking(True)

        icon_file = resource_path("cove_icon.png")
        if icon_file.is_file():
            self.setWindowIcon(QIcon(str(icon_file)))

        self.setAcceptDrops(True)

        self._rows: list[FileRow] = []
        self._row_widgets: list[dict] = []  # parallel list of cell widgets
        self._output_dir: Path | None = None
        self._settings: ConversionSettings = load_settings()

        # Prime the GPU-encoder probes off the UI thread so the quality
        # dialog (opened lazily and modally) reads cached verdicts instantly.
        threading.Thread(target=self._warm_hwaccel, daemon=True).start()

        # Tracked by row identity (not index) so Clear Failed during an
        # in-flight conversion can't shift indices out from under live
        # worker callbacks.
        self._pending_rows: list[FileRow] = []
        self._active_rows: set[FileRow] = set()
        self._batch_done = 0
        self._batch_failed = 0
        self._batch_skipped = 0
        self._batch_total = 0
        self._batch_partial = 0
        self._batch_cancelled = 0
        # Cancelled workers whose rows were removed. Held until their
        # QThread finishes - dropping the last reference to a live QThread
        # destroys it mid-run and crashes.
        self._dead_workers: list = []
        # Workers a refused closeEvent is waiting out (see closeEvent).
        self._close_pending_workers: list = []
        self._log_entries: list[tuple[str, str, str, str | None]] = []
        self._log_collapsed = False

        # Tracks every widget whose icon was painted with a theme-token colour
        # so the theme listener can re-render them all on dark/light swap.
        # Each entry: (widget, svg, size, token_name, kind) where kind is
        # "btn" (QToolButton/QPushButton.setIcon) or "label" (QLabel.setPixmap).
        self._themed_icons: list[tuple] = []

        # ---- Frameless chrome ----
        outer = QWidget(self)
        outer.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        outer_layout = QVBoxLayout(outer)
        outer_layout.setContentsMargins(_RESIZE_MARGIN, _RESIZE_MARGIN, _RESIZE_MARGIN, _RESIZE_MARGIN)
        outer_layout.setSpacing(0)

        chrome = QFrame(outer)
        chrome.setObjectName("chromeRoot")
        chrome.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        # eventFilter(self) on chrome catches Enter events so we can clear
        # the resize cursor when the mouse leaves the margin into the content.
        chrome.installEventFilter(self)
        self._chrome = chrome
        outer_layout.addWidget(chrome, stretch=1)

        chrome_layout = QVBoxLayout(chrome)
        chrome_layout.setContentsMargins(0, 0, 0, 0)
        chrome_layout.setSpacing(0)

        self.title_bar = TitleBar(__version__, chrome)
        self.title_bar.minimize_clicked.connect(self.showMinimized)
        self.title_bar.maximize_clicked.connect(self._toggle_max)
        self.title_bar.close_clicked.connect(self.close)
        self.title_bar.theme_toggle_clicked.connect(self._on_theme_toggle)
        chrome_layout.addWidget(self.title_bar)

        # ---- Main content ----
        content = QWidget(chrome)
        content.setObjectName("chromeContent")
        chrome_layout.addWidget(content, stretch=1)
        layout = QVBoxLayout(content)
        layout.setContentsMargins(20, 18, 20, 16)
        layout.setSpacing(14)

        self.drop_zone = DropZone()
        self.drop_zone.clicked.connect(self._browse_files)
        self.drop_zone.info_requested.connect(self._show_formats_dialog)
        layout.addWidget(self.drop_zone)

        layout.addWidget(self._build_queue(), stretch=1)
        layout.addWidget(self._build_log_panel())
        layout.addLayout(self._build_save_row())
        layout.addLayout(self._build_action_row())

        # Initialise the batch-format dropdown to its empty-queue state.
        self._refresh_batch_format_combo()

        self.setCentralWidget(outer)

        # Tab order requirement: gear → batch dropdown → Batch Convert All.
        # Must run after setCentralWidget so all widgets share the same window.
        QWidget.setTabOrder(self.gear_btn, self.batch_format_combo)
        QWidget.setTabOrder(self.batch_format_combo, self.convert_btn)

        # ---- Toast (overlay) ----
        self._toast = _Toast(self)

        # ---- Shortcuts: delete to remove rows, Esc to clear-all? Just delete. ----
        # WidgetWithChildrenShortcut: the default WindowShortcut context
        # would fire these while focus sits in the log view or a combo and
        # silently remove the selected rows.
        del_sc = QShortcut(QKeySequence(Qt.Key.Key_Delete), self.table)
        del_sc.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        del_sc.activated.connect(self._remove_selected_rows)
        bs_sc = QShortcut(QKeySequence(Qt.Key.Key_Backspace), self.table)
        bs_sc.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        bs_sc.activated.connect(self._remove_selected_rows)

        # ---- Updater ----
        self._updater = updater.UpdateController(
            parent=self,
            current_version=__version__,
            repo="Sin213/cove-universal-converter",
            app_display_name="Cove Universal Converter",
            cache_subdir="cove-universal-converter",
        )
        QTimer.singleShot(4000, self._updater.check)

        # ---- Theme: register listener so a runtime swap repaints icons ----
        register_theme_listener(self._on_theme_changed)

    # =========================================================
    # Theme integration
    # =========================================================

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        # Reposition the SE-corner QSizeGrip on every resize so it stays
        # pinned to the bottom-right of the window.
        s = self._size_grip.sizeHint()
        self._size_grip.move(self.width() - s.width(), self.height() - s.height())
        # Keep the toast pinned just below the title bar.
        if hasattr(self, "_toast") and self._toast.isVisible():
            self._toast.adjustSize()
            self._toast.move((self.width() - self._toast.width()) // 2, 56)

    def closeEvent(self, event) -> None:  # noqa: N802
        # Closing mid-conversion would otherwise destroy running QThreads
        # ("QThread: Destroyed while thread is still running" + undefined
        # behaviour). Cancel everything, then give each worker a bounded
        # wait; the cancel flag terminates ffmpeg/pandoc children promptly.
        workers = [r.worker for r in self._rows if r.worker is not None]
        workers.extend(self._dead_workers)
        for worker in workers:
            if worker.isRunning():
                worker.cancel()
        for worker in workers:
            if worker.isRunning():
                worker.wait(5000)
        still_running = [w for w in workers if w.isRunning()]
        if still_running:
            # A worker survived the bounded wait (e.g. a blocking library
            # call that can't observe the cancel flag yet). Refuse this
            # close and finish it as soon as the stragglers stop - never
            # let teardown destroy a live QThread.
            self._close_pending_workers = still_running
            for w in still_running:
                w.finished.connect(self._finish_deferred_close)
            event.ignore()
            return
        super().closeEvent(event)

    def _finish_deferred_close(self) -> None:
        self._close_pending_workers = [
            w for w in self._close_pending_workers if w.isRunning()
        ]
        if not self._close_pending_workers:
            self.close()

    def _set_btn_icon(self, btn, svg: bytes, size: int, token: str) -> None:
        """Set ``btn``'s icon from ``svg`` painted with ``theme_color(token)``
        and remember it so the theme listener can re-render on dark/light swap."""
        btn.setIcon(QIcon(_icon_pixmap(svg, size, color=theme_color(token))))
        self._themed_icons.append((btn, svg, size, token, "btn"))

    def _set_label_icon(self, label, svg: bytes, size: int, token: str) -> None:
        label.setPixmap(_icon_pixmap(svg, size, color=theme_color(token)))
        self._themed_icons.append((label, svg, size, token, "label"))

    def _on_theme_toggle(self) -> None:
        app = QApplication.instance()
        if isinstance(app, QApplication):
            toggle_theme(app)

    def _on_theme_changed(self, theme: str) -> None:
        # Re-render every themed icon with the new palette's colour.
        for widget, svg, size, token, kind in self._themed_icons:
            colour = theme_color(token)
            if kind == "btn":
                widget.setIcon(QIcon(_icon_pixmap(svg, size, color=colour)))
            else:
                widget.setPixmap(_icon_pixmap(svg, size, color=colour))
        # Title bar manages its own buttons (and the toggle's sun/moon).
        self.title_bar.apply_theme(theme)

    # =========================================================
    # Layout builders
    # =========================================================

    def _build_queue(self) -> QFrame:
        wrap = QFrame()
        wrap.setObjectName("queue")
        wrap.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        wrap_lay = QVBoxLayout(wrap)
        wrap_lay.setContentsMargins(0, 0, 0, 0)
        wrap_lay.setSpacing(0)

        output_tools = QHBoxLayout()
        self.outputs_summary = QLabel("Use + to select several outputs per file")
        output_tools.addWidget(self.outputs_summary)
        output_tools.addStretch(1)
        presets_button = QPushButton("Outputs / Presets")
        presets_button.setObjectName("btnGhost")
        presets_button.clicked.connect(lambda: self._show_outputs_dialog())
        output_tools.addWidget(presets_button)
        wrap_lay.addLayout(output_tools)

        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["File", "Convert to", "Progress", "Status"])
        self.table.verticalHeader().setVisible(False)
        self.table.setShowGrid(False)
        self.table.setFrameShape(QFrame.Shape.NoFrame)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QTableWidget.SelectionMode.ExtendedSelection)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._show_context_menu)
        self.table.verticalHeader().setDefaultSectionSize(56)
        self.table.setStyleSheet("QTableWidget { background: transparent; }")

        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(_COL_FILE, QHeaderView.ResizeMode.Stretch)
        hh.setSectionResizeMode(_COL_TARGET, QHeaderView.ResizeMode.Fixed)
        hh.setSectionResizeMode(_COL_PROGRESS, QHeaderView.ResizeMode.Stretch)
        hh.setSectionResizeMode(_COL_STATUS, QHeaderView.ResizeMode.Fixed)
        self.table.setColumnWidth(_COL_TARGET, 200)
        self.table.setColumnWidth(_COL_STATUS, 210)

        wrap_lay.addWidget(self.table)

        # Empty-state overlay (shown when there are no rows)
        self._empty_state = QWidget(wrap)
        empty_lay = QVBoxLayout(self._empty_state)
        empty_lay.setContentsMargins(20, 30, 20, 30)
        empty_lay.setSpacing(10)
        empty_lay.setAlignment(Qt.AlignmentFlag.AlignCenter)

        # Bigger, clearly-tinted file icon framed in a soft surface tile so
        # it reads at a glance instead of disappearing into the background.
        ico_tile = QFrame(self._empty_state)
        ico_tile.setObjectName("emptyTile")
        ico_tile.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        ico_tile.setFixedSize(56, 56)
        tile_lay = QVBoxLayout(ico_tile)
        tile_lay.setContentsMargins(0, 0, 0, 0)
        tile_lay.setAlignment(Qt.AlignmentFlag.AlignCenter)
        ico = QLabel(ico_tile)
        ico.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._empty_icon_label = ico
        self._set_label_icon(ico, _SVG_FILE, 28, "text_dim")
        tile_lay.addWidget(ico)
        empty_lay.addWidget(ico_tile, alignment=Qt.AlignmentFlag.AlignCenter)

        et = QLabel("No files in the queue", self._empty_state)
        et.setObjectName("emptyT")
        et.setAlignment(Qt.AlignmentFlag.AlignCenter)
        empty_lay.addWidget(et)

        es = QLabel("drop above or click the zone to add files", self._empty_state)
        es.setObjectName("emptyS")
        es.setAlignment(Qt.AlignmentFlag.AlignCenter)
        empty_lay.addWidget(es)

        wrap_lay.addWidget(self._empty_state, stretch=1)
        self._update_empty_state()
        return wrap

    def _build_save_row(self) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(8)

        save_label = QLabel("Save to:")
        save_label.setObjectName("saveLabel")
        row.addWidget(save_label)

        self._save_input = QFrame()
        self._save_input.setObjectName("saveInput")
        self._save_input.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self._save_input.setFixedHeight(34)
        si_lay = QHBoxLayout(self._save_input)
        si_lay.setContentsMargins(12, 0, 8, 0)
        si_lay.setSpacing(6)

        self.dest_edit = QLineEdit(self._save_input)
        self.dest_edit.setObjectName("destEdit")
        self.dest_edit.setReadOnly(True)
        self.dest_edit.setPlaceholderText("Next to each source file")
        self.dest_edit.installEventFilter(self)
        si_lay.addWidget(self.dest_edit, stretch=1)

        self.dest_clear_btn = QToolButton(self._save_input)
        self.dest_clear_btn.setObjectName("clearInput")
        self._set_btn_icon(self.dest_clear_btn, _SVG_X_SMALL, 16, "text_faint")
        self.dest_clear_btn.setIconSize(QSize(8, 8))
        self.dest_clear_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.dest_clear_btn.setToolTip("Reset — save next to each source file")
        self.dest_clear_btn.setVisible(False)
        self.dest_clear_btn.clicked.connect(self._clear_output_dir)
        si_lay.addWidget(self.dest_clear_btn)
        row.addWidget(self._save_input, stretch=1)

        self.dest_browse_btn = QPushButton(" Browse…")
        self.dest_browse_btn.setObjectName("btnGhost")
        self._set_btn_icon(self.dest_browse_btn, _SVG_FOLDER, 26, "text_dim")
        self.dest_browse_btn.setIconSize(QSize(13, 13))
        self.dest_browse_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.dest_browse_btn.clicked.connect(self._browse_output_dir)
        row.addWidget(self.dest_browse_btn)

        return row

    def _build_log_panel(self) -> QFrame:
        panel = QFrame()
        panel.setObjectName("logPanel")
        panel.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        panel_lay = QVBoxLayout(panel)
        panel_lay.setContentsMargins(0, 0, 0, 0)
        panel_lay.setSpacing(0)

        head = QWidget(panel)
        head.setObjectName("logHeader")
        head_lay = QHBoxLayout(head)
        head_lay.setContentsMargins(10, 0, 10, 0)
        head_lay.setSpacing(8)

        self.log_toggle_btn = QToolButton(head)
        self.log_toggle_btn.setObjectName("logToggle")
        self.log_toggle_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.log_toggle_btn.clicked.connect(self._toggle_log_panel)
        head_lay.addWidget(self.log_toggle_btn)
        head_lay.addStretch(1)

        self.log_clear_btn = QPushButton("Clear", head)
        self.log_clear_btn.setObjectName("logClear")
        self.log_clear_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.log_clear_btn.clicked.connect(self._clear_log_panel)
        head_lay.addWidget(self.log_clear_btn)
        panel_lay.addWidget(head)

        self.log_view = QPlainTextEdit(panel)
        self.log_view.setObjectName("logView")
        self.log_view.setReadOnly(True)
        self.log_view.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth)
        self.log_view.setPlaceholderText("No entries yet.")
        self.log_view.setMaximumHeight(140)
        font = QFont("monospace")
        font.setStyleHint(QFont.StyleHint.TypeWriter)
        self.log_view.setFont(font)
        panel_lay.addWidget(self.log_view)

        self._refresh_log_panel()
        return panel

    def _build_action_row(self) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(4)

        self.gear_btn = QToolButton()
        self.gear_btn.setObjectName("iconBtn")
        self._set_btn_icon(self.gear_btn, _SVG_GEAR, 28, "text_dim")
        self.gear_btn.setIconSize(QSize(14, 14))
        self.gear_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.gear_btn.setToolTip("Quality settings")
        self.gear_btn.clicked.connect(self._show_quality_dialog)
        row.addWidget(self.gear_btn)

        self.status_msg = QLabel("")
        self.status_msg.setObjectName("statusMsg")
        # Give the controls their full widths before allocating the status text.
        self.status_msg.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        row.addWidget(self.status_msg, stretch=1)

        # Revealed once a batch finishes with at least one successful output.
        self.open_file_btn = QPushButton(" Open file")
        self.open_file_btn.setObjectName("btnGhost")
        self._set_btn_icon(self.open_file_btn, _SVG_FILE_OPEN, 26, "text_dim")
        self.open_file_btn.setIconSize(QSize(13, 13))
        self.open_file_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.open_file_btn.setToolTip("Open the most recent converted file")
        self.open_file_btn.setVisible(False)
        self.open_file_btn.clicked.connect(self._open_last_file)
        row.addWidget(self.open_file_btn)

        self.show_folder_btn = QPushButton(" Show output folder")
        self.show_folder_btn.setObjectName("btnGhost")
        self._set_btn_icon(self.show_folder_btn, _SVG_FOLDER_OPEN, 26, "text_dim")
        self.show_folder_btn.setIconSize(QSize(13, 13))
        self.show_folder_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.show_folder_btn.setVisible(False)
        self.show_folder_btn.clicked.connect(self._show_output_folder)
        row.addWidget(self.show_folder_btn)

        self.clear_failed_btn = QPushButton("Clear Failed")
        self.clear_failed_btn.setObjectName("btnGhost")
        self.clear_failed_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.clear_failed_btn.setToolTip("Remove every Failed / Unsupported / Cancelled row")
        self.clear_failed_btn.setEnabled(False)
        self.clear_failed_btn.clicked.connect(self._clear_failed_rows)
        row.addWidget(self.clear_failed_btn)

        self.clear_btn = QPushButton("Clear")
        self.clear_btn.setObjectName("btnGhost")
        self.clear_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.clear_btn.clicked.connect(self._clear)
        row.addWidget(self.clear_btn)

        self.batch_format_combo = QComboBox()
        self.batch_format_combo.setObjectName("qtarget")
        self.batch_format_combo.setCursor(Qt.CursorShape.PointingHandCursor)
        self.batch_format_combo.setToolTip("Apply format to all queued files")
        # Placeholder is the resting label — shown whenever ``currentIndex``
        # is -1, which is also the state we reset to after each apply so
        # the dropdown menu only ever lists the actual format choices (no
        # redundant "Apply format to all…" entry).
        self.batch_format_combo.setPlaceholderText("Apply format to all")
        # ``textActivated`` (vs. ``currentTextChanged``) fires on every user
        # selection — including reselecting the same value after a per-row
        # override — which is required by the "apply to all" workflow.
        self.batch_format_combo.textActivated.connect(self._on_batch_format_changed)
        # Suppress the synthetic currentTextChanged that fires while we
        # repopulate the combo from _refresh_batch_format_combo.
        self._batch_combo_repopulating = False
        row.addWidget(self.batch_format_combo)

        self.convert_btn = QPushButton(" Batch Convert All")
        self.convert_btn.setObjectName("btnPrimary")
        self.convert_btn.setIcon(QIcon(_icon_pixmap(_SVG_ARROW, 24, color="#06121a")))
        self.convert_btn.setIconSize(QSize(13, 13))
        self.convert_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.convert_btn.clicked.connect(self._convert_all)
        row.addWidget(self.convert_btn)
        for button in (
            self.open_file_btn, self.show_folder_btn, self.clear_failed_btn,
            self.clear_btn, self.convert_btn,
        ):
            button.setProperty("actionRow", True)
        return row

    def _set_status_message(self, text: str, *, tooltip: str = "") -> None:
        self.status_msg.setText(text)
        self.status_msg.setToolTip(tooltip)

    # =========================================================
    # Drag / drop / browse
    # =========================================================

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
            self.drop_zone.set_drag_active(True)
        else:
            event.ignore()

    def dragMoveEvent(self, event: QDragMoveEvent) -> None:
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragLeaveEvent(self, event: QDragLeaveEvent) -> None:
        self.drop_zone.set_drag_active(False)
        event.accept()

    def dropEvent(self, event: QDropEvent) -> None:
        self.drop_zone.set_drag_active(False)
        paths: list[Path] = []
        for url in event.mimeData().urls():
            if not url.isLocalFile():
                continue
            p = Path(url.toLocalFile())
            if p.is_dir():
                paths.extend(self._walk_folder(p))
            elif p.is_file():
                paths.append(p)
        if paths:
            self._add_files(paths)
            event.acceptProposedAction()

    def _walk_folder(self, folder: Path) -> list[Path]:
        collected: list[Path] = []
        supported = set(SUPPORTED_FORMATS.keys())
        for p in folder.rglob("*"):
            if p.is_file() and effective_suffix(p) in supported:
                collected.append(p)
        return sorted(collected)

    def _browse_files(self) -> None:
        exts = sorted(SUPPORTED_FORMATS.keys())
        pattern = " ".join(f"*{e}" for e in exts)
        paths, _ = QFileDialog.getOpenFileNames(
            self,
            "Select files to convert",
            str(Path.home()),
            f"Supported files ({pattern});;All files (*.*)",
        )
        if paths:
            self._add_files([Path(p) for p in paths])

    def _show_formats_dialog(self) -> None:
        dialog = FormatsDialog(self)
        dialog.exec()
        # Parented dialogs survive as hidden children of the window until
        # it dies; long sessions would accumulate one per open.
        dialog.deleteLater()

    @staticmethod
    def _warm_hwaccel() -> None:
        # Best-effort: any probe failure is cached as unavailable and must
        # never crash the startup thread.
        try:
            from cove_converter.engines import hwaccel
            hwaccel.warm_cache()
        except Exception:
            pass

    def _show_quality_dialog(self) -> None:
        # Enhance-PDF moved to a per-row inline checkbox (visible whenever a
        # row's target is .pdf), so the dialog itself no longer carries any
        # PDF-specific section.
        dialog = QualityDialog(self._settings, self)
        if dialog.exec():
            self._settings = dialog.result_settings()
            self._settings.save()
            self._toast.show_message("Quality settings saved")
        dialog.deleteLater()

    def _browse_output_dir(self) -> None:
        start = str(self._output_dir) if self._output_dir else str(Path.home())
        folder = QFileDialog.getExistingDirectory(self, "Choose output folder", start)
        if folder:
            self._output_dir = Path(folder)
            self.dest_edit.setText(str(self._output_dir))
            self.dest_clear_btn.setVisible(True)

    def _clear_output_dir(self) -> None:
        self._output_dir = None
        self.dest_edit.clear()
        self.dest_clear_btn.setVisible(False)

    # =========================================================
    # Bottom log panel
    # =========================================================

    def _append_log(self, level: str, text: str, detail: str | None = None) -> None:
        timestamp = datetime.now().strftime("%H:%M:%S")
        clean_text = " ".join((text or "").split())
        clean_detail = " ".join(detail.split()) if detail else None
        self._log_entries.append((timestamp, level, clean_text, clean_detail))
        if len(self._log_entries) > _MAX_LOG_ENTRIES:
            self._log_entries = self._log_entries[-_MAX_LOG_ENTRIES:]
        self._refresh_log_panel()

    def _refresh_log_panel(self) -> None:
        if not hasattr(self, "log_toggle_btn"):
            return
        count = len(self._log_entries)
        label = "entry" if count == 1 else "entries"
        chevron = ">" if self._log_collapsed else "v"
        self.log_toggle_btn.setText(f"{chevron}  LOG · {count} {label}")
        self.log_view.setVisible(not self._log_collapsed)
        lines = []
        for timestamp, level, text, detail in self._log_entries:
            suffix = f" - {detail}" if detail else ""
            lines.append(f"{timestamp}  {level.upper():5}  {text}{suffix}")
        self.log_view.setPlainText("\n".join(lines))
        scroll = self.log_view.verticalScrollBar()
        scroll.setValue(scroll.maximum())

    def _toggle_log_panel(self) -> None:
        self._log_collapsed = not self._log_collapsed
        self._refresh_log_panel()

    def _clear_log_panel(self) -> None:
        self._log_entries.clear()
        self._refresh_log_panel()

    # =========================================================
    # Row management
    # =========================================================

    def _add_files(self, paths: list[Path]) -> None:
        accepted = 0
        accepted_names: list[str] = []
        # Skip already-queued sources: duplicate rows resolve to the same
        # output path, and two workers racing os.replace onto one
        # destination silently lose one result.
        queued = {r.path for r in self._rows}
        for path in paths:
            if path in queued:
                continue
            info = info_for(effective_suffix(path))
            if info is None:
                continue
            queued.add(path)
            row = FileRow(path=path, target_ext=info.targets[0])
            self._rows.append(row)
            self._append_table_row(row)
            accepted += 1
            accepted_names.append(path.name)

        if accepted:
            self._toast.show_message(f"Added {accepted} file{'s' if accepted != 1 else ''}")
            if accepted == 1:
                self._append_log("info", "Added file", accepted_names[0])
            else:
                self._append_log("info", f"Added {accepted} files")
        elif paths:
            self._toast.show_message("No supported files", "warn")
            self._append_log("warn", "No supported files", f"{len(paths)} item(s) ignored")
        self._update_empty_state()
        self._refresh_batch_format_combo()

    def _append_table_row(self, row: FileRow) -> None:
        r = self.table.rowCount()
        self.table.insertRow(r)

        size_text = self._human_size(row.path)
        ext = effective_suffix(row.path)
        file_cell = _FileCell(row.path.name, size_text, ext)
        self.table.setCellWidget(r, _COL_FILE, file_cell)

        target_combo = _TargetCombo(ext, row.target_ext, parent=self.table)
        target_combo.setMinimumWidth(86)
        target_combo.setToolTip(_target_tooltip(ext, row.target_ext))
        target_combo.currentTextChanged.connect(
            lambda new_ext, rr=row: self._on_target_changed(rr, new_ext),
        )
        enhance_check = QCheckBox("Enhance", self.table)
        enhance_check.setObjectName("enhancePdfCheck")
        enhance_check.setToolTip(
            "Enhance scanned PDF — brightens pages and boosts contrast. "
            "Applied only on PDF → PDF conversions."
        )
        enhance_check.setChecked(row.enhance_pdf)
        enhance_check.setVisible(row.target_ext == ".pdf")
        enhance_check.toggled.connect(
            lambda checked, rr=row: setattr(rr, "enhance_pdf", checked),
        )
        wrap = QWidget(self.table)
        wlay = QHBoxLayout(wrap)
        wlay.setContentsMargins(8, 8, 8, 8)
        wlay.setSpacing(8)
        wlay.addWidget(target_combo)
        outputs_button = QPushButton("+")
        outputs_button.setObjectName("btnGhost")
        outputs_button.setFixedWidth(34)
        outputs_button.setStyleSheet("padding: 0px;")
        outputs_button.setToolTip("Choose multiple output formats or a preset")
        outputs_button.clicked.connect(lambda _=False, rr=row: self._show_outputs_dialog(rr))
        wlay.addWidget(outputs_button)
        wlay.addWidget(enhance_check, stretch=1)
        self.table.setCellWidget(r, _COL_TARGET, wrap)

        prog = _ProgressCell(self.table)
        self.table.setCellWidget(r, _COL_PROGRESS, prog)

        status = _StatusCell(self.table)
        status.convert_btn.clicked.connect(
            lambda _=False, rr=row: self._convert_one(rr),
        )
        self.table.setCellWidget(r, _COL_STATUS, status)

        self._row_widgets.append(
            {
                "file": file_cell,
                "target": target_combo,
                "outputs": outputs_button,
                "enhance_pdf": enhance_check,
                "progress": prog,
                "status": status,
            },
        )

    def _human_size(self, path: Path) -> str:
        try:
            n = path.stat().st_size
        except OSError:
            return ""
        if n < 1024:
            return f"{n} B"
        if n < 1024 * 1024:
            return f"{n / 1024:.1f} KB"
        if n < 1024 * 1024 * 1024:
            return f"{n / (1024 * 1024):.1f} MB"
        return f"{n / (1024 * 1024 * 1024):.2f} GB"

    def _retire_worker(self, worker) -> None:
        """Cancel a worker whose row is going away, keeping a strong
        reference alive until its QThread actually finishes."""
        if worker is None or not worker.isRunning():
            return
        worker.cancel()
        self._dead_workers.append(worker)
        worker.finished.connect(lambda w=worker: self._reap_dead_worker(w))

    def _reap_dead_worker(self, worker) -> None:
        try:
            self._dead_workers.remove(worker)
        except ValueError:
            pass

    def _clear(self) -> None:
        for row in self._rows:
            self._retire_worker(row.worker)
        self._rows.clear()
        self._row_widgets.clear()
        self.table.setRowCount(0)
        self._pending_rows.clear()
        self._active_rows.clear()
        # Reset batch accounting - otherwise the cancelled workers' eventual
        # drain announces a stale "0 of N done" toast for a cleared queue,
        # and a new batch started before the drain merges into dead counters.
        self._batch_done = 0
        self._batch_failed = 0
        self._batch_skipped = 0
        self._batch_total = 0
        self._set_status_message("")
        self._batch_partial = self._batch_cancelled = 0
        self.outputs_summary.setText("Use + to select several outputs per file")
        self.convert_btn.setEnabled(True)
        self.open_file_btn.setVisible(False)
        self.show_folder_btn.setVisible(False)
        self._update_empty_state()
        self._refresh_batch_format_combo()
        self._refresh_clear_failed_state()

    def _update_empty_state(self) -> None:
        empty = self.table.rowCount() == 0
        self._empty_state.setVisible(empty)
        self.table.setVisible(not empty)

    # =========================================================
    # Batch format dropdown
    # =========================================================

    def _refresh_batch_format_combo(self) -> None:
        combo = self.batch_format_combo
        self._batch_combo_repopulating = True
        try:
            with QSignalBlocker(combo):
                combo.clear()
                if not self._rows:
                    combo.addItem("—")
                    combo.setEnabled(False)
                    return
                exts = [effective_suffix(r.path) for r in self._rows]
                shared = common_targets(exts)
                if not shared:
                    combo.addItem("No common format")
                    combo.setEnabled(False)
                    return
                # Only the actual format choices live in the dropdown; the
                # placeholder ("Apply format to all") is rendered by Qt
                # whenever ``currentIndex`` is -1, which is the resting
                # state we keep the combo in.
                for ext in shared:
                    combo.addItem(ext)
                combo.setCurrentIndex(-1)
                combo.setEnabled(True)
        finally:
            self._batch_combo_repopulating = False

    def _on_batch_format_changed(self, text: str) -> None:
        if self._batch_combo_repopulating:
            return
        if not text or text in ("—", "No common format"):
            return
        self._apply_batch_format(text)
        # Snap back to the placeholder so the next selection — even of the
        # same format — fires ``textActivated`` again, matching the
        # pre-existing "apply to all" reselect behaviour.
        with QSignalBlocker(self.batch_format_combo):
            self.batch_format_combo.setCurrentIndex(-1)

    def _apply_batch_format(self, ext: str) -> None:
        for i, row in enumerate(self._rows):
            cells = self._row_widgets[i] if i < len(self._row_widgets) else None
            target_combo = cells.get("target") if cells else None
            if target_combo is not None and target_combo.findText(ext) >= 0:
                with QSignalBlocker(target_combo):
                    target_combo.setCurrentText(ext)
                # Inside the guard: a row whose combo doesn't offer this
                # ext must not get a target_ext it can't display (routing
                # would fall through to the wrong engine).
                self._on_target_changed(row, ext)

    def _set_row_targets(self, row: FileRow, targets: tuple[str, ...]) -> None:
        if not targets or row in self._pending_rows or row in self._active_rows:
            return
        supported = targets_for(effective_suffix(row.path))
        if any(target not in supported for target in targets):
            raise ValueError("Unsupported output selection")
        targets = tuple(dict.fromkeys(targets))
        changed = row.selected_targets != targets
        self._on_target_changed(row, targets[0])
        row.extra_targets = targets[1:]
        row.preset_settings = None
        index = self._rows.index(row)
        cells = self._row_widgets[index]
        with QSignalBlocker(cells["target"]):
            cells["target"].setCurrentText(targets[0])
        if changed:
            row.completed_output = None
            row.completed_outputs.clear()
            row.override_output = None
            row.error_log = None
            self._set_status(index, "Pending")
            self._set_progress(index, 0)
        if "outputs" in cells:
            cells["outputs"].setText(f"+{len(targets) - 1}" if len(targets) > 1 else "+")
            cells["outputs"].setToolTip("Outputs: " + ", ".join(targets))

    def _apply_preset(self, preset, rows=None, *, formats_only=False) -> None:
        label = "Formats" if formats_only else "Preset"
        applied = skipped = busy = 0
        for row in self._rows if rows is None else rows:
            if row in self._pending_rows or row in self._active_rows:
                busy += 1
                continue
            compatible, unsupported = preset.compatible_targets(effective_suffix(row.path))
            skipped += len(unsupported)
            if unsupported:
                self._append_log("warn", f"{label} targets skipped: {row.path.name}", ", ".join(unsupported))
            if compatible:
                self._set_row_targets(row, compatible)
                if not formats_only:
                    row.preset_settings = replace(preset.settings)
                row.completed_output = None
                row.completed_outputs.clear()
                row.error_log = None
                index = self._rows.index(row)
                self._set_status(index, "Pending")
                self._set_progress(index, 0)
                applied += 1
        message = f"{label} applied to {applied} files; {skipped} unsupported targets skipped; {busy} busy files skipped"
        self._set_status_message(message)
        self._toast.show_message(message, "warn" if skipped or busy else "good")

    def _show_outputs_dialog(self, row=None) -> None:
        from cove_converter.ui.outputs_dialog import OutputsDialog
        shared = targets_for(effective_suffix(row.path)) if row else common_targets(
            effective_suffix(r.path) for r in self._rows
        )
        selected = row.selected_targets if row else shared[:1]
        quality = (row.preset_settings or self._settings) if row else self._settings
        dialog = OutputsDialog(shared, selected, quality, self)
        if dialog.exec():
            rows = self._rows if dialog.apply_all.isChecked() or row is None else [row]
            if dialog.preset is not None:
                self._apply_preset(dialog.preset, rows)
            else:
                from cove_converter.settings import ConversionPreset
                self._apply_preset(
                    ConversionPreset(dialog.selected_targets(), replace(dialog.quality)),
                    rows, formats_only=True,
                )
        dialog.deleteLater()

    def _on_target_changed(self, row: FileRow, ext: str) -> None:
        """Hook fired whenever a row's target_ext changes (per-row combo or
        batch dropdown). Updates per-row state and toggles the Enhance-PDF
        checkbox visibility (only meaningful when target is .pdf)."""
        try:
            index = self._rows.index(row)
        except ValueError:
            return
        cells = self._row_widgets[index]
        if row.status in ("Queued", "Processing"):
            # The in-flight worker was built with the old output path;
            # accepting the change would desync UI state from the file the
            # worker actually writes. Snap the combo back.
            target_combo = cells.get("target")
            if target_combo is not None:
                with QSignalBlocker(target_combo):
                    target_combo.setCurrentText(row.target_ext)
            return
        if (ext != row.target_ext or row.extra_targets) and row.status not in ("Pending", "Ready"):
            # Terminal-state row (Done / Failed / Cancelled / Unsupported):
            # retargeting starts a fresh lifecycle, otherwise a Done row
            # can never be reconverted and its open/show actions keep
            # pointing at the old output.
            row.completed_output = None
            row.completed_outputs.clear()
            row.override_output = None
            row.error_log = None
            self._set_status(index, "Pending")
            self._set_progress(index, 0)
        row.target_ext = ext
        row.extra_targets = ()
        row.preset_settings = None
        if "outputs" in cells:
            cells["outputs"].setText("+")
            cells["outputs"].setToolTip("Choose multiple output formats or a preset")
        target_combo = cells.get("target")
        if target_combo is not None:
            target_combo.setToolTip(_target_tooltip(effective_suffix(row.path), ext))
        check = cells.get("enhance_pdf")
        if check is not None:
            check.setVisible(ext == ".pdf")

    def _show_context_menu(self, pos: QPoint) -> None:
        index = self.table.indexAt(pos)
        if not index.isValid():
            return
        if not self.table.selectionModel().isSelected(index):
            self.table.clearSelection()
            self.table.selectRow(index.row())

        menu = QMenu(self)
        selected_rows = sorted({i.row() for i in self.table.selectionModel().selectedRows()})
        count = len(selected_rows)

        # Open / Show in folder are only meaningful on a single Done row.
        if count == 1:
            row_idx = selected_rows[0]
            row = self._rows[row_idx] if 0 <= row_idx < len(self._rows) else None
            if row is not None and row.status in ("Done", "Partial"):
                open_action = QAction("Open file", menu)
                open_action.triggered.connect(lambda _=False, i=row_idx: self._open_row_file(i))
                menu.addAction(open_action)

                show_action = QAction("Show in folder", menu)
                show_action.triggered.connect(lambda _=False, i=row_idx: self._show_row_in_folder(i))
                menu.addAction(show_action)

                if len(row.completed_outputs) > 1:
                    outputs_menu = menu.addMenu("Open output")
                    for path in row.completed_outputs:
                        action = outputs_menu.addAction(path.name)
                        action.triggered.connect(lambda _=False, p=path: open_local(str(p)))

                menu.addSeparator()
            if row is not None and (row.status.startswith("Failed") or row.status in ("Unsupported", "Partial")):
                view_log = QAction("View log", menu)
                view_log.setEnabled(bool(row.error_log))
                view_log.triggered.connect(lambda _=False, i=row_idx: self._view_row_log(i))
                menu.addAction(view_log)
                copy_err = QAction("Copy error details", menu)
                copy_err.triggered.connect(lambda _=False, i=row_idx: self._copy_row_error(i))
                menu.addAction(copy_err)
                menu.addSeparator()

        label = "Remove" if count <= 1 else f"Remove {count} items"
        remove_action = QAction(label, menu)
        remove_action.triggered.connect(self._remove_selected_rows)
        menu.addAction(remove_action)
        menu.exec(self.table.viewport().mapToGlobal(pos))

    def _remove_selected_rows(self) -> None:
        rows = sorted({idx.row() for idx in self.table.selectionModel().selectedRows()}, reverse=True)
        for r in rows:
            if 0 <= r < len(self._rows):
                row = self._rows[r]
                self._retire_worker(row.worker)
                self._rows.pop(r)
                self._row_widgets.pop(r)
                self.table.removeRow(r)
        self._update_empty_state()
        self._refresh_batch_format_combo()
        self._refresh_clear_failed_state()

    @staticmethod
    def _is_failed_terminal(status: str) -> bool:
        # Targets exactly the non-success terminal states the handoff
        # locked in (Failed, Unsupported, Cancelled). Never includes Done
        # or any in-flight state.
        return status.startswith("Failed") or status in ("Unsupported", "Cancelled")

    def _refresh_clear_failed_state(self) -> None:
        has_failed = any(self._is_failed_terminal(r.status) for r in self._rows)
        self.clear_failed_btn.setEnabled(has_failed)

    def _clear_failed_rows(self) -> None:
        indices = [
            i for i, r in enumerate(self._rows)
            if self._is_failed_terminal(r.status)
        ]
        if not indices:
            return
        for r in reversed(indices):
            row = self._rows[r]
            # Failed-terminal rows have no live worker, but defensive cancel
            # in case the predicate is broadened later.
            if row.worker is not None and row.worker.isRunning():
                row.worker.cancel()
            self._rows.pop(r)
            self._row_widgets.pop(r)
            self.table.removeRow(r)
        self._update_empty_state()
        self._refresh_batch_format_combo()
        self._refresh_clear_failed_state()

    # =========================================================
    # Conversion / queue
    # =========================================================

    def _prepare_jobs(
        self, resolved: list[tuple[FileRow, Path]]
    ) -> list[FileRow] | None:
        """Reserve destinations before asking about existing files.

        Jobs never share a destination or replace another queued input, even
        when the user elects to overwrite existing outputs. Renaming also
        avoids natural destinations belonging to later rows in this batch.
        """
        expanded = []
        for row, out in resolved:
            for target in row.selected_targets:
                destination = out if target == row.target_ext else replace(
                    row, target_ext=target, override_output=None
                ).resolve_output(self._output_dir)
                expanded.append((row, destination, target))
        reserved = {r.path.resolve() for r in self._rows}
        if self._batch_total:
            reserved.update(p.resolve() for r in self._rows for p in r.completed_outputs)
        for r in (*self._pending_rows, *self._active_rows):
            if r.job is not None:
                reserved.add(r.job.output_path.resolve())
            reserved.update(job.output_path.resolve() for job in r.jobs)
        for worker in self._dead_workers:
            reserved.add(worker.input_path.resolve())
            reserved.add(worker._final_output_path.resolve())
        natural = {out.resolve() for _, out, _ in expanded}
        planned = []
        failed_rows = set()
        for row, out, target in expanded:
            try:
                if path_key(out) in {path_key(p) for p in reserved}:
                    out = unique_path(out, reserved | natural)
                elif out.parent.exists() and any(
                    p.name != out.name and p.name.casefold() == out.name.casefold()
                    for p in out.parent.iterdir()
                ):
                    out = unique_path(out, reserved | natural)
            except OSError as exc:
                self._record_preflight_failure(
                    self._rows.index(row), "Failed: cannot inspect destination",
                    f"Could not inspect output destination {out.parent}: {exc}",
                )
                failed_rows.add(row)
                continue
            except RuntimeError as exc:
                self._record_preflight_failure(
                    self._rows.index(row), "Failed: no free output name", str(exc)
                )
                failed_rows.add(row)
                continue
            reserved.add(out.resolve())
            planned.append((row, out, target))

        conflicts = [(row, out) for row, out, _ in planned
                     if out.exists() or out.is_symlink()]
        choice = self._ask_overwrite(conflicts) if conflicts else "overwrite"
        if choice == "cancel":
            return None

        ready: list[FileRow] = []
        jobs = {}
        for row, out, target in planned:
            if row in failed_rows:
                continue
            if choice == "rename" and (out.exists() or out.is_symlink()):
                try:
                    out = unique_path(out, reserved | natural)
                except OSError as exc:
                    self._record_preflight_failure(
                        self._rows.index(row), "Failed: cannot inspect destination",
                        f"Could not inspect output destination {out.parent}: {exc}",
                    )
                    failed_rows.add(row)
                    continue
                except RuntimeError as exc:
                    self._record_preflight_failure(
                        self._rows.index(row), "Failed: no free output name", str(exc)
                    )
                    failed_rows.add(row)
                    continue
                reserved.add(out.resolve())
            engine = engine_for(effective_suffix(row.path), target)
            assert engine is not None  # callers validated the route
            # Resolve only the parent directory of each path so a later-
            # retargeted parent symlink can't move where the worker reads or
            # writes (the original collision-safety gap), while the leaf
            # filename stays literal so an existing leaf symlink's suffix and
            # overwrite semantics are preserved for the worker - matching
            # unique_path()'s convention of comparing resolved paths but
            # returning/using literal ones.
            frozen_input = row.path.parent.resolve() / row.path.name
            frozen_output = out.parent.resolve() / out.name
            jobs.setdefault(row, []).append(ConversionJob(
                frozen_input, frozen_output, target, engine,
                replace(row.preset_settings or self._settings, enhance_scanned_pdf=row.enhance_pdf),
            ))
        for row, row_jobs in jobs.items():
            if row in failed_rows:
                continue
            row.jobs = tuple(row_jobs)
            row.job_index = 0
            row.job = row.jobs[0]
            row.override_output = row.job.output_path
            row.completed_outputs.clear()
            row.target_errors.clear()
            ready.append(row)
        return ready

    def _convert_all(self) -> None:
        eligible: list[FileRow] = []
        resolved: list[tuple[FileRow, Path]] = []
        pre_skipped = 0
        pre_failed = 0
        for i, row in enumerate(self._rows):
            # Skip rows that are already running, queued, or finished.
            # Excluding "Queued" prevents re-enqueueing a row that was just
            # added by a per-row Convert click.
            if row.status in ("Done", "Processing", "Queued"):
                continue
            # Defensive dedup against the live queue state in case the row's
            # status string lags a fraction behind its presence in pending/active.
            if row in self._pending_rows or row in self._active_rows:
                continue
            # Drop any previous worker traceback before this attempt's
            # outcome is decided — otherwise a preflight failure here
            # would still surface the prior run's log via "View log".
            row.error_log = None
            # A fresh attempt recomputes its natural output; a stale rename
            # override from an earlier run would silently retarget the old
            # "(1)" path even after the collision is gone.
            row.override_output = None
            if any(engine_for(effective_suffix(row.path), t) is None for t in row.selected_targets):
                self._record_preflight_failure(
                    i,
                    "Unsupported",
                    f"Unsupported: no engine available to convert "
                    f"{effective_suffix(row.path)} → {', '.join(row.selected_targets)}",
                )
                pre_skipped += 1
                continue
            out = row.resolve_output(self._output_dir)
            if out.resolve() == row.path.resolve():
                self._record_preflight_failure(
                    i,
                    "Failed: output would overwrite source",
                    "Failed: output would overwrite source — "
                    "the resolved output path matches the input path.",
                )
                pre_failed += 1
                continue
            eligible.append(row)
            resolved.append((row, out))

        if not eligible:
            self._set_status_message("Nothing to convert.")
            self._toast.show_message("Nothing to convert")
            return

        prepared = self._prepare_jobs(resolved)
        if prepared is None:
            return
        pre_failed += len(eligible) - len(prepared)
        eligible = prepared
        if not eligible:
            return

        self.convert_btn.setEnabled(False)
        self.open_file_btn.setVisible(False)
        self.show_folder_btn.setVisible(False)
        # If a per-row Convert is already in flight, merge with its existing
        # counters instead of resetting — otherwise its eventual completion
        # would land on a freshly-zeroed _batch_done and skew the totals.
        if self._batch_total == 0:
            self._batch_done = 0
            self._batch_failed = pre_failed
            self._batch_skipped = pre_skipped
            self._batch_partial = self._batch_cancelled = 0
        else:
            self._batch_failed += pre_failed
            self._batch_skipped += pre_skipped
        self._batch_total += len(eligible)
        self._pending_rows.extend(eligible)
        # Mark all eligible rows as queued visually.
        for r in eligible:
            try:
                self._set_status(self._rows.index(r), "Queued")
            except ValueError:
                continue
        self._set_status_message(f"Converting {self._batch_total}…")
        self._pump_queue()

    def _convert_one(self, row: FileRow) -> None:
        """Single-row variant of _convert_all — enqueues exactly one row
        through the existing _pump_queue (so the concurrency cap is honoured
        and a single-file convert can run in parallel with a Batch run)."""
        try:
            index = self._rows.index(row)
        except ValueError:
            return
        if row.status in ("Queued", "Processing", "Done"):
            return
        if row in self._pending_rows or row in self._active_rows:
            return

        # A retry/start hits this path; drop any prior worker traceback
        # *before* preflight so a stale log can't survive a new attempt.
        row.error_log = None
        # Fresh attempt: recompute the natural output (see _convert_all).
        row.override_output = None

        if any(engine_for(effective_suffix(row.path), t) is None for t in row.selected_targets):
            self._record_preflight_failure(
                index,
                "Unsupported",
                f"Unsupported: no engine available to convert "
                f"{effective_suffix(row.path)} → {', '.join(row.selected_targets)}",
            )
            return

        out = row.resolve_output(self._output_dir)
        if out.resolve() == row.path.resolve():
            self._record_preflight_failure(
                index,
                "Failed: output would overwrite source",
                "Failed: output would overwrite source — "
                "the resolved output path matches the input path.",
            )
            return

        if not self._prepare_jobs([(row, out)]):
            return

        self._pending_rows.append(row)
        # Bump the running batch counters so _announce_batch_done lands when
        # this single conversion finishes (or merges into an in-flight batch).
        if self._batch_total == 0:
            self._batch_done = 0
            self._batch_failed = 0
            self._batch_skipped = 0
            self._batch_partial = self._batch_cancelled = 0
        self._batch_total += 1
        self._set_status(index, "Queued")
        self._set_status_message("Converting…")
        self._pump_queue()

    def _ask_overwrite(self, conflicts: list[tuple[FileRow, Path]]) -> str:
        preview = "\n".join(f"• {p.name}" for _, p in conflicts[:8])
        if len(conflicts) > 8:
            preview += f"\n… and {len(conflicts) - 8} more"
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Warning)
        box.setWindowTitle("Files already exist")
        box.setText(f"{len(conflicts)} output file(s) already exist:")
        box.setInformativeText(preview)
        overwrite_btn = box.addButton("Overwrite", QMessageBox.ButtonRole.DestructiveRole)
        rename_btn    = box.addButton("Rename duplicates", QMessageBox.ButtonRole.ActionRole)
        box.addButton(QMessageBox.StandardButton.Cancel)
        box.setDefaultButton(rename_btn)
        box.exec()
        clicked = box.clickedButton()
        if clicked is overwrite_btn:
            return "overwrite"
        if clicked is rename_btn:
            return "rename"
        return "cancel"

    def _pump_queue(self) -> None:
        while (
            self._pending_rows
            and len(self._active_rows) < max(1, self._settings.max_concurrent)
        ):
            row = self._pending_rows.pop(0)
            self._start_row(row)

        if not self._pending_rows and not self._active_rows and self._batch_total > 0:
            self._announce_batch_done()

    def _start_row(self, row: FileRow) -> None:
        try:
            index = self._rows.index(row)
        except ValueError:
            return
        # Drop any prior failure log unconditionally before this attempt's
        # outcome is decided — covers both the engine-missing branch below
        # and the worker-creation path that follows.
        if row.job_index == 0:
            row.error_log = None
            row.completed_output = None
        row.target_status = "Processing"
        job = row.job
        if job is None:
            self._record_preflight_failure(
                index,
                "Unsupported",
                "Unsupported: conversion job was not prepared",
            )
            # This row never reaches _on_worker_finished (no worker was
            # created), so its outcome must be folded into the batch
            # counters here or the summary silently undercounts the total.
            self._batch_skipped += 1
            return

        self._append_log(
            "info",
            f"Started {row.path.name}",
            f"{effective_suffix(job.input_path)} -> {job.target_ext}",
        )

        worker_cls = worker_for(job.engine)
        worker = worker_cls(job.input_path, job.output_path, replace(job.settings))
        worker.setParent(self)
        row.worker = worker

        # Capture the row, not its index — Clear Failed during an in-flight
        # conversion can shift indices but the row identity stays stable.
        worker.progress.connect(lambda pct, rr=row: self._on_worker_progress(rr, pct))
        worker.status.connect(lambda text, rr=row: self._on_worker_status(rr, text))
        # Record the path the worker *actually* wrote - recomputing it at
        # finish time would go stale if the target or output dir changed
        # while the conversion ran.
        worker.finished_ok.connect(
            lambda p, rr=row: self._record_output(rr, Path(p))
        )
        worker.failed.connect(
            lambda msg, tb, rr=row: self._on_worker_failed(rr, msg, tb)
        )
        worker.finished.connect(lambda rr=row: self._on_worker_finished(rr))
        self._active_rows.add(row)
        worker.start()

    def _record_output(self, row: FileRow, path: Path) -> None:
        row.completed_output = path
        row.completed_outputs.append(path)
        if row in self._rows:
            names = "\n".join(str(p) for p in row.completed_outputs)
            self._row_widgets[self._rows.index(row)]["status"].chip.setToolTip(names)

    def _on_worker_progress(self, row: FileRow, pct: int) -> None:
        try:
            index = self._rows.index(row)
        except ValueError:
            return
        count = max(1, len(row.jobs))
        self._set_progress(index, (row.job_index * 100 + pct) // count)

    def _on_worker_status(self, row: FileRow, text: str) -> None:
        try:
            index = self._rows.index(row)
        except ValueError:
            return
        row.target_status = text
        self._set_status(index, "Processing" if len(row.jobs) > 1 else text)

    def _on_worker_failed(self, row: FileRow, message: str, tb: str) -> None:
        # Persist the worker's exception message + traceback on the row
        # so the user-facing "View log" action has something real to
        # show. Status text itself is left to the existing ``status``
        # signal — this handler only stores the detail.
        msg = (message or "").strip() or "conversion failed"
        tb_text = (tb or "").strip()
        if tb_text:
            row.error_log = f"{msg}\n\n{tb_text}\n"
        else:
            row.error_log = f"{msg}\n"
        if len(row.jobs) > 1:
            row.target_errors.append(f"{row.job.target_ext}: {row.error_log}")
            row.error_log = "\n".join(row.target_errors)
        self._append_log("error", f"Failed {row.path.name}", msg)

    def _record_preflight_failure(
        self, index: int, status_text: str, detail: str
    ) -> None:
        # Preflight rejections (unsupported target, would-overwrite-source,
        # etc.) happen before any worker exists, so the worker's
        # ``failed`` signal never fires for them. Without this, "View log"
        # on a re-attempt would still show the prior worker traceback.
        # Replace ``error_log`` with the *current* preflight reason so the
        # log accurately reflects this attempt.
        if not (0 <= index < len(self._rows)):
            return
        self._rows[index].error_log = (detail or status_text).strip() + "\n"
        self._set_status(index, status_text)
        level = "warn" if status_text == "Unsupported" else "error"
        self._append_log(level, f"{status_text}: {self._rows[index].path.name}", detail)

    def _on_worker_finished(self, row: FileRow) -> None:
        self._active_rows.discard(row)
        if row in self._rows and len(row.jobs) > 1:
            cancelled = row.target_status == "Cancelled" or row.worker._cancel
            if not cancelled and row.job_index + 1 < len(row.jobs):
                previous = row.worker
                previous.wait()
                row.job_index += 1
                row.job = row.jobs[row.job_index]
                self._start_row(row)
                previous.deleteLater()
                return
            if row.completed_outputs:
                status = "Partial" if cancelled or row.target_errors else "Done"
            else:
                status = "Cancelled" if cancelled else row.target_status
            if cancelled and row.completed_outputs:
                row.target_errors.append("Remaining outputs cancelled")
            row.error_log = "\n".join(row.target_errors) or None
            self._set_status(self._rows.index(row), status)
        # Row may have been removed (e.g. via Clear All) before the worker
        # finished emitting; in that case skip the per-row accounting but
        # still pump the queue so the next conversion can start.
        if row in self._rows:
            status = row.status
            if status == "Done":
                self._batch_done += 1
                if row.completed_output is None:
                    # Fallback only - finished_ok normally recorded the
                    # real path already.
                    row.completed_output = (
                        row.job.output_path if row.job else row.resolve_output(self._output_dir)
                    )
                # A successful conversion supersedes any prior failure;
                # don't let a stale log linger on a now-Done row.
                row.error_log = None
                self._append_log(
                    "good",
                    f"Finished {row.path.name}",
                    row.completed_output.name,
                )
            elif status.startswith("Failed"):
                self._batch_failed += 1
            elif status == "Partial":
                self._batch_partial += 1
            elif status == "Cancelled":
                self._batch_cancelled += 1
        self._pump_queue()

    def _announce_batch_done(self) -> None:
        total = self._batch_total
        done = self._batch_done
        failed = self._batch_failed
        skipped = self._batch_skipped
        partial = self._batch_partial
        cancelled = self._batch_cancelled
        if failed or skipped or partial or cancelled:
            parts = [f"✓ {done} of {total} done"]
            toast_parts = [f"{done} done"]
            if failed:
                parts.append(f"✗ {failed} failed")
                toast_parts.append(f"{failed} failed")
            if skipped:
                parts.append(f"⤼ {skipped} skipped")
                toast_parts.append(f"{skipped} skipped")
            if partial:
                parts.append(f"{partial} partial")
                toast_parts.append(f"{partial} partial")
            if cancelled:
                parts.append(f"{cancelled} cancelled")
                toast_parts.append(f"{cancelled} cancelled")
            msg = " · ".join(parts)
            self._toast.show_message(" · ".join(toast_parts), "warn")
        else:
            msg = f"✓ All {total} conversions complete"
            self._toast.show_message(msg)
        self._set_status_message(msg, tooltip=msg)
        output_count = sum(len(r.completed_outputs) for r in self._rows
                           if r.status in ("Done", "Partial"))
        self.outputs_summary.setText(f"{msg} · {output_count} outputs available")
        # Only clear if the message is still ours - batch A's timer must
        # not wipe batch B's newer summary.
        QTimer.singleShot(
            8000,
            self,
            lambda m=msg: (
                self._set_status_message("")
                if self.status_msg.text() == m else None
            ),
        )
        self.convert_btn.setEnabled(True)
        self._batch_total = 0
        self._batch_skipped = 0
        # Reveal the open-file / show-folder buttons if at least one
        # conversion succeeded.
        if (done > 0 or partial > 0) and self._last_output_file() is not None:
            self.open_file_btn.setVisible(True)
            self.show_folder_btn.setVisible(True)

    def _last_output_file(self) -> Path | None:
        """Path of the most recently completed conversion's output, or None."""
        for row in reversed(self._rows):
            if row.status in ("Done", "Partial"):
                return row.completed_output or row.resolve_output(self._output_dir)
        return None

    def _last_output_folder(self) -> Path | None:
        """Best-effort: a folder a user could open to find the output."""
        if self._output_dir is not None:
            return self._output_dir
        last = self._last_output_file()
        return last.parent if last is not None else None

    def _show_output_folder(self) -> None:
        folder = self._last_output_folder()
        if folder is None:
            self._toast.show_message("No output folder yet", "warn")
            return
        open_local(str(folder))

    def _open_last_file(self) -> None:
        last = self._last_output_file()
        if last is None or not last.exists():
            self._toast.show_message("Converted file not found", "warn")
            return
        open_local(str(last))

    def _open_row_file(self, index: int) -> None:
        if not (0 <= index < len(self._rows)):
            return
        row = self._rows[index]
        out = row.completed_output or row.resolve_output(self._output_dir)
        if not out.exists():
            self._toast.show_message("Converted file not found", "warn")
            return
        open_local(str(out))

    def _show_row_in_folder(self, index: int) -> None:
        if not (0 <= index < len(self._rows)):
            return
        row = self._rows[index]
        out = row.completed_output or row.resolve_output(self._output_dir)
        open_local(str(out.parent))

    def _copy_row_error(self, index: int) -> None:
        if not (0 <= index < len(self._rows)):
            return
        row = self._rows[index]
        text = row.error_log or row.status
        QApplication.clipboard().setText(text)
        self._toast.show_message("Error details copied")

    def _view_row_log(self, index: int) -> None:
        if not (0 <= index < len(self._rows)):
            return
        row = self._rows[index]
        log_text = row.error_log or row.status or "No log captured."
        self._show_log_dialog(row.path.name, log_text)

    def _show_log_dialog(self, title: str, log_text: str) -> None:
        dlg = QDialog(self)
        dlg.setWindowTitle(f"Conversion log — {title}")
        dlg.resize(720, 420)
        layout = QVBoxLayout(dlg)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(8)
        view = QPlainTextEdit(dlg)
        view.setReadOnly(True)
        view.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        font = QFont("monospace")
        font.setStyleHint(QFont.StyleHint.TypeWriter)
        view.setFont(font)
        view.setPlainText(log_text)
        layout.addWidget(view, 1)
        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        copy_btn = QPushButton("Copy", dlg)

        def copy_log() -> None:
            QApplication.clipboard().setText(log_text)
            self._toast.show_message("Log copied")

        copy_btn.clicked.connect(copy_log)
        close_btn = QPushButton("Close", dlg)
        close_btn.clicked.connect(dlg.accept)
        btn_row.addWidget(copy_btn)
        btn_row.addWidget(close_btn)
        layout.addLayout(btn_row)
        dlg.exec()
        dlg.deleteLater()

    # =========================================================
    # Row status / tinting
    # =========================================================

    def _set_progress(self, index: int, pct: int) -> None:
        if 0 <= index < len(self._row_widgets):
            self._row_widgets[index]["progress"].set_progress(pct)
        if 0 <= index < len(self._rows):
            self._rows[index].progress = pct

    def _set_status(self, index: int, text: str) -> None:
        if not (0 <= index < len(self._row_widgets)):
            return
        cells = self._row_widgets[index]
        for name in ("target", "enhance_pdf", "outputs"):
            widget = cells.get(name)
            if widget is not None:
                widget.setEnabled(text not in ("Queued", "Processing"))
        if text == "Done":
            cells["status"].set_state("done")
            cells["progress"].set_progress(100, state="done")
        elif text == "Processing":
            cells["status"].set_state("processing")
        elif text == "Queued":
            cells["status"].set_state("queued")
        elif text == "Partial":
            cells["status"].set_state("failed", label="Partial")
            cells["progress"].set_progress(self._rows[index].progress, state="failed")
        elif text.startswith("Failed") or text == "Unsupported":
            cells["status"].set_state("failed", label="Failed" if text.startswith("Failed") else "Unsupported")
            cells["progress"].set_progress(self._rows[index].progress, state="failed")
        elif text == "Cancelled":
            cells["status"].set_state("cancelled", label="Cancelled")
        else:
            cells["status"].set_state("ready")

        if 0 <= index < len(self._rows):
            self._rows[index].status = text
        self._refresh_clear_failed_state()

    # =========================================================
    # Frameless window helpers
    # =========================================================

    def _toggle_max(self) -> None:
        if self.isMaximized():
            self.showNormal()
        else:
            self.showMaximized()

    def eventFilter(self, obj, event):  # noqa: N802
        # The filter can fire during widget construction, before the
        # attributes it references exist — guard with getattr.
        dest_edit = getattr(self, "dest_edit", None)
        chrome = getattr(self, "_chrome", None)
        save_input = getattr(self, "_save_input", None)

        if dest_edit is not None and obj is dest_edit and save_input is not None:
            if event.type() == QEvent.Type.FocusIn:
                save_input.setProperty("focused", True)
                save_input.style().unpolish(save_input)
                save_input.style().polish(save_input)
            elif event.type() == QEvent.Type.FocusOut:
                save_input.setProperty("focused", False)
                save_input.style().unpolish(save_input)
                save_input.style().polish(save_input)
        # When the mouse re-enters the chrome (leaving the resize margin),
        # clear any resize cursor we set so it doesn't stick on top of
        # children that don't have their own cursor.
        elif chrome is not None and obj is chrome and event.type() == QEvent.Type.Enter:
            if self.cursor().shape() != Qt.CursorShape.ArrowCursor:
                self.unsetCursor()
        return super().eventFilter(obj, event)

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        # Edge-resize via native window manager (Qt 5.15+).
        if event.button() == Qt.MouseButton.LeftButton and not self.isMaximized():
            edge = self._edge_at(event.position().toPoint())
            if edge:
                handle = self.windowHandle()
                if handle is not None:
                    handle.startSystemResize(edge)
                    event.accept()
                    return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        # mouseMoveEvent on the main window only fires while the mouse is over
        # its bare pixels (the 6 px resize margin). Inside the chrome widget,
        # this handler never sees the move — eventFilter() resets the cursor
        # on chrome's enterEvent so it doesn't stick.
        if not self.isMaximized():
            edge = self._edge_at(event.position().toPoint())
            if edge is not None:
                shape = self._cursor_for(edge)
                if self.cursor().shape() != shape:
                    self.setCursor(shape)
            elif self.cursor().shape() != Qt.CursorShape.ArrowCursor:
                self.unsetCursor()
        super().mouseMoveEvent(event)

    def _edge_at(self, pos: QPoint) -> Qt.Edge | None:
        m = _RESIZE_MARGIN
        w, h = self.width(), self.height()
        x, y = pos.x(), pos.y()
        left, right, top, bottom = x <= m, x >= w - m, y <= m, y >= h - m
        if top and left:
            return Qt.Edge.TopEdge | Qt.Edge.LeftEdge
        if top and right:
            return Qt.Edge.TopEdge | Qt.Edge.RightEdge
        if bottom and left:
            return Qt.Edge.BottomEdge | Qt.Edge.LeftEdge
        if bottom and right:
            return Qt.Edge.BottomEdge | Qt.Edge.RightEdge
        if left:
            return Qt.Edge.LeftEdge
        if right:
            return Qt.Edge.RightEdge
        if top:
            return Qt.Edge.TopEdge
        if bottom:
            return Qt.Edge.BottomEdge
        return None

    @staticmethod
    def _cursor_for(edge) -> Qt.CursorShape:
        if edge is None:
            return Qt.CursorShape.ArrowCursor
        if edge == (Qt.Edge.TopEdge | Qt.Edge.LeftEdge) or edge == (Qt.Edge.BottomEdge | Qt.Edge.RightEdge):
            return Qt.CursorShape.SizeFDiagCursor
        if edge == (Qt.Edge.TopEdge | Qt.Edge.RightEdge) or edge == (Qt.Edge.BottomEdge | Qt.Edge.LeftEdge):
            return Qt.CursorShape.SizeBDiagCursor
        if edge in (Qt.Edge.LeftEdge, Qt.Edge.RightEdge):
            return Qt.CursorShape.SizeHorCursor
        if edge in (Qt.Edge.TopEdge, Qt.Edge.BottomEdge):
            return Qt.CursorShape.SizeVerCursor
        return Qt.CursorShape.ArrowCursor
