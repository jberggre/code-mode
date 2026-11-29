"""Small settings dialog for the starter options."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from . import winplatform
from .config import ConfigError
from .options import MASCOT_LABELS, MASCOT_STYLES, normalise_options


class SettingsDialog(QDialog):
    def __init__(
        self,
        options: dict,
        refresh_minutes: int,
        always_on_top: bool,
        on_save,
        parent=None,
        on_diagnose=None,
        on_connect=None,
    ):
        super().__init__(parent)
        self._options = normalise_options(options)
        self._on_save = on_save
        self._on_diagnose = on_diagnose
        self._on_connect = on_connect
        self.checks: dict[str, QCheckBox] = {}

        self.setWindowTitle("CodeMode settings")
        self.setModal(True)
        self.resize(438, 620)
        self.setMinimumWidth(410)

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 12)
        root.setSpacing(10)

        title = QLabel("Settings")
        title.setObjectName("appTitle")
        hint = QLabel("Saved to providers.json. A provider can override the display options in its own \"options\" block.")
        hint.setObjectName("hintText")
        hint.setWordWrap(True)
        root.addWidget(title)
        root.addWidget(hint)

        content = QWidget()
        form = QVBoxLayout(content)
        form.setContentsMargins(0, 0, 4, 0)
        form.setSpacing(5)

        self._section(form, "WINDOW")
        self.always_on_top = self._checkbox(
            form,
            "Always on top",
            always_on_top,
            "Keep the widget above other windows.",
        )
        self._add_check(
            form,
            "compact",
            "Compact cards",
            "Show only each provider's tightest quota window.",
        )
        self._add_check(
            form,
            "expand_on_hover",
            "Expand on hover",
            "In compact mode, show every quota window while the pointer is over the widget.",
        )
        self._add_check(
            form,
            "collapse_on_leave",
            "Collapse when the pointer leaves",
            "Shrink to the title bar while the pointer is away; hover the title bar to open it again.",
        )
        self._add_check(
            form,
            "transparent",
            "Transparent background",
            "Let the desktop and windows behind the widget show through the panel and cards.",
        )
        self._add_check(
            form,
            "show_remaining",
            "Show remaining",
            "Read allowances as what is left instead of what is used.",
        )
        self._add_check(
            form,
            "hide_unlimited",
            "Hide unlimited rows",
            "Drop Chat/Completions-style rows that have no limit.",
        )
        self._add_check(
            form,
            "runway",
            "Quota runway",
            "Forecast from recent readings when a quota window is likely to run out before it resets.",
        )
        self._add_check(
            form,
            "cache",
            "Remember last readings",
            "Show the previous values immediately on launch instead of an empty widget.",
        )

        self._section(form, "MASCOTS")
        mascot_row = QHBoxLayout()
        mascot_row.setContentsMargins(0, 2, 0, 2)
        mascot_label = QLabel("Show")
        self.mascots = QComboBox()
        for style in MASCOT_STYLES:
            self.mascots.addItem(MASCOT_LABELS[style], style)
        index = self.mascots.findData(self._options.get("mascots", "cli"))
        if index < 0:
            index = 1
        self.mascots.setCurrentIndex(index)
        mascot_row.addWidget(mascot_label)
        mascot_row.addStretch(1)
        mascot_row.addWidget(self.mascots)
        form.addLayout(mascot_row)
        mascot_hint = QLabel("They sleep between pings and wake up to adjust the bars.")
        mascot_hint.setObjectName("hintText")
        mascot_hint.setWordWrap(True)
        form.addWidget(mascot_hint)

        self._section(form, "REFRESH")
        self.auto_refresh = self._add_check(
            form,
            "auto_refresh",
            "Refresh automatically",
            "Poll providers on the interval below. Turn this off to fetch only when you press Ping.",
        )
        refresh_row = QHBoxLayout()
        refresh_row.setContentsMargins(0, 2, 0, 2)
        refresh_label = QLabel("Refresh every")
        self.interval = QComboBox()
        for minutes, label in (
            (1, "1 minute"),
            (5, "5 minutes"),
            (15, "15 minutes"),
            (30, "30 minutes"),
            (60, "1 hour"),
        ):
            self.interval.addItem(label, minutes)
        index = self.interval.findData(int(refresh_minutes))
        if index < 0:
            self.interval.addItem(f"{refresh_minutes} minutes", int(refresh_minutes))
            index = self.interval.count() - 1
        self.interval.setCurrentIndex(index)
        self.interval.setEnabled(self.auto_refresh.isChecked())
        self.auto_refresh.toggled.connect(self.interval.setEnabled)
        refresh_row.addWidget(refresh_label)
        refresh_row.addStretch(1)
        refresh_row.addWidget(self.interval)
        form.addLayout(refresh_row)

        self._section(form, "ALERTS")
        self._add_check(
            form,
            "alerts",
            "Threshold alerts",
            "Desktop notification when a quota window crosses 90% or 100%.",
        )
        self._add_check(
            form,
            "tray_badge",
            "Tray icon shows usage",
            "Draw the worst percentage as a coloured ring on the tray icon.",
        )
        self._add_check(
            form,
            "tray_tooltip",
            "Tray tooltip breakdown",
            "List each provider's worst percentage when hovering the tray icon.",
        )

        self._section(form, "SYSTEM")
        self._fullscreen_check = self._add_check(
            form,
            "hide_on_fullscreen",
            "Hide over fullscreen apps",
            "Get out of the way while a game or fullscreen video is focused.",
            enabled=winplatform.WINDOWS,
        )
        self.autostart = self._add_check(
            form,
            "start_with_windows",
            "Start with Windows",
            "Launch hidden in the tray when you sign in.",
            checked=winplatform.autostart_enabled() or bool(self._options.get("start_with_windows")),
            enabled=winplatform.autostart_supported(),
        )
        self.hotkey = self._add_check(
            form,
            "hotkey",
            f"Global hotkey ({winplatform.HOTKEY_SEQUENCE})",
            "Show or hide the widget from anywhere.",
            enabled=winplatform.WINDOWS,
        )
        self.local_api = self._add_check(
            form,
            "local_api",
            "Local usage endpoint",
            "Serve read-only JSON on 127.0.0.1 for scripts, Stream Deck or Rainmeter.",
        )
        port_row = QHBoxLayout()
        port_row.setContentsMargins(22, 0, 0, 4)
        port_label = QLabel("Port")
        port_label.setObjectName("muted")
        self.port = QSpinBox()
        self.port.setRange(1024, 65535)
        self.port.setValue(int(self._options.get("local_api_port") or 8787))
        self.port.setFixedWidth(92)
        self.port.setEnabled(self.local_api.isChecked())
        self.local_api.toggled.connect(self.port.setEnabled)
        port_row.addWidget(port_label)
        port_row.addStretch(1)
        port_row.addWidget(self.port)
        form.addLayout(port_row)

        if not winplatform.WINDOWS:
            for widget in (self.autostart, self.hotkey, self._fullscreen_check):
                widget.setToolTip("Windows only")

        self._section(form, "DIAGNOSTICS")
        diagnose_hint = QLabel(
            "Check which credential files and CLIs CodeMode can see. This does not contact a provider or use quota."
        )
        diagnose_hint.setObjectName("hintText")
        diagnose_hint.setWordWrap(True)
        form.addWidget(diagnose_hint)
        self.diagnose_button = QPushButton("Check local credentials")
        self.diagnose_button.setObjectName("secondaryButton")
        self.diagnose_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.diagnose_button.setEnabled(self._on_diagnose is not None)
        self.diagnose_button.clicked.connect(self._diagnose)
        form.addWidget(self.diagnose_button)
        self.connect_button = QPushButton("Connect your providers…")
        self.connect_button.setObjectName("secondaryButton")
        self.connect_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.connect_button.setEnabled(self._on_connect is not None)
        self.connect_button.clicked.connect(self._connect)
        form.addWidget(self.connect_button)

        form.addStretch(1)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setWidget(content)
        root.addWidget(scroll, 1)

        buttons = QDialogButtonBox(self)
        save = buttons.addButton("Save", QDialogButtonBox.ButtonRole.AcceptRole)
        save.setObjectName("primaryButton")
        save.setStyleSheet(
            "background-color: #f0a020; color: #12161c; font-weight: 600;"
            " border: none; border-radius: 6px; padding: 5px 14px;"
        )
        cancel = buttons.addButton("Cancel", QDialogButtonBox.ButtonRole.RejectRole)
        cancel.setObjectName("secondaryButton")
        buttons.rejected.connect(self.reject)
        save.clicked.connect(self._save)
        root.addWidget(buttons)

    # -- helpers --------------------------------------------------------

    @staticmethod
    def _section(layout: QVBoxLayout, text: str) -> None:
        label = QLabel(text)
        label.setObjectName("sectionTitle")
        layout.addSpacing(7)
        layout.addWidget(label)

    @staticmethod
    def _checkbox(layout: QVBoxLayout, text: str, checked: bool, tooltip: str, enabled: bool = True) -> QCheckBox:
        box = QCheckBox(text)
        box.setChecked(bool(checked))
        box.setToolTip(tooltip)
        box.setEnabled(enabled)
        layout.addWidget(box)
        return box

    def _add_check(
        self,
        layout: QVBoxLayout,
        key: str,
        text: str,
        tooltip: str,
        *,
        checked: bool | None = None,
        enabled: bool = True,
    ) -> QCheckBox:
        box = self._checkbox(
            layout,
            text,
            self._options.get(key, False) if checked is None else checked,
            tooltip,
            enabled,
        )
        self.checks[key] = box
        return box

    def _values(self) -> dict:
        options = dict(self._options)
        for key, box in self.checks.items():
            options[key] = box.isChecked()
        options["local_api_port"] = int(self.port.value())
        options["mascots"] = self.mascots.currentData()
        options = normalise_options(options)
        return {
            "options": options,
            "refresh_minutes": int(self.interval.currentData()),
            "always_on_top": self.always_on_top.isChecked(),
        }

    def _diagnose(self) -> None:
        if self._on_diagnose is None:
            return
        try:
            report = self._on_diagnose()
        except Exception as exc:
            QMessageBox.critical(self, "CodeMode diagnostics", f"Could not check credentials: {exc}")
            return
        box = QMessageBox(self)
        box.setWindowTitle("CodeMode diagnostics")
        box.setIcon(QMessageBox.Icon.Information)
        box.setText("Local credentials")
        box.setInformativeText(report or "No providers are configured.")
        box.setStandardButtons(QMessageBox.StandardButton.Ok)
        box.exec()

    def _connect(self) -> None:
        if self._on_connect is not None:
            self._on_connect(self)

    def _save(self) -> None:
        values = self._values()
        try:
            warning = self._on_save(values)
        except ConfigError as exc:
            QMessageBox.critical(self, "CodeMode settings", str(exc))
            return
        except OSError as exc:
            QMessageBox.critical(self, "CodeMode settings", f"Could not save settings: {exc}")
            return
        if warning:
            QMessageBox.warning(self, "CodeMode settings", warning)
        self.accept()
