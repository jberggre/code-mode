"""The "Connect your providers" screen.

The widget only carries providers whose credentials CodeMode can already read.
This dialog is the home for the rest: every configured provider, the local
sign-in it needs, and a Recheck button that looks again without contacting a
provider. Nothing in here prints or copies a token.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from .diagnostics import ProviderDiagnostic

STATUS_LABELS = {
    "ready": "Connected",
    "not-applicable": "Connected",
    "missing": "Not connected",
    "error": "Needs attention",
    "disabled": "Off",
}

STATUS_COLORS = {
    "ready": "#3fb950",
    "not-applicable": "#3fb950",
    "missing": "#7d8794",
    "error": "#f85149",
    "disabled": "#5d6672",
}


class ProviderRow(QFrame):
    """One provider: what it is, whether it is connected, and what to run."""

    def __init__(self, item: ProviderDiagnostic, parent: QWidget | None = None):
        super().__init__(parent)
        self.provider_id = item.provider_id
        self.setObjectName("providerRow")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(11, 9, 11, 9)
        layout.setSpacing(3)

        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        header.setSpacing(8)
        name = QLabel(item.label)
        name.setObjectName("providerName")
        self.status = QLabel(STATUS_LABELS.get(item.status, item.status.title()))
        self.status.setObjectName("providerStatus")
        self.status.setStyleSheet(f"color: {STATUS_COLORS.get(item.status, '#7d8794')};")
        self.status.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        header.addWidget(name)
        header.addStretch(1)
        header.addWidget(self.status)
        layout.addLayout(header)

        if item.source:
            source = QLabel(item.source)
            source.setObjectName("hintText")
            source.setWordWrap(True)
            layout.addWidget(source)
        if item.detail:
            detail = QLabel(item.detail)
            detail.setObjectName("providerDetail")
            detail.setWordWrap(True)
            layout.addWidget(detail)
        if item.hint:
            hint = QLabel(item.hint)
            hint.setObjectName("hintText")
            hint.setWordWrap(True)
            layout.addWidget(hint)


class ConnectDialog(QDialog):
    def __init__(
        self,
        diagnostics: list[ProviderDiagnostic],
        on_recheck=None,
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self._on_recheck = on_recheck
        self._rows: list[ProviderRow] = []

        self.setWindowTitle("Connect your providers")
        self.setModal(True)
        self.resize(462, 560)
        self.setMinimumWidth(430)

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 12)
        root.setSpacing(9)

        title = QLabel("Connect your providers")
        title.setObjectName("appTitle")
        blurb = QLabel(
            "CodeMode reads the sign-in each tool already saved; there is no "
            "token to paste. Providers that aren't connected stay off the widget. "
            "Sign in with the tool below, then Recheck."
        )
        blurb.setObjectName("hintText")
        blurb.setWordWrap(True)
        root.addWidget(title)
        root.addWidget(blurb)

        self.summary = QLabel()
        self.summary.setObjectName("muted")
        root.addWidget(self.summary)

        host = QWidget()
        self._list = QVBoxLayout(host)
        self._list.setContentsMargins(0, 0, 4, 0)
        self._list.setSpacing(6)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setWidget(host)
        root.addWidget(scroll, 1)

        buttons = QDialogButtonBox(self)
        self.recheck_button = buttons.addButton("Recheck", QDialogButtonBox.ButtonRole.ActionRole)
        self.recheck_button.setObjectName("secondaryButton")
        self.recheck_button.setEnabled(on_recheck is not None)
        self.recheck_button.clicked.connect(self._recheck)
        done = buttons.addButton("Done", QDialogButtonBox.ButtonRole.AcceptRole)
        done.setObjectName("primaryButton")
        done.clicked.connect(self.accept)
        root.addWidget(buttons)

        self.set_diagnostics(diagnostics)

    # -- content --------------------------------------------------------

    def set_diagnostics(self, diagnostics: list[ProviderDiagnostic]) -> None:
        self._diagnostics = list(diagnostics)
        while self._list.count():
            item = self._list.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.hide()
                widget.setParent(None)
                widget.deleteLater()
        self._rows = []
        if not self._diagnostics:
            empty = QLabel("No providers are configured yet. Add one to providers.json.")
            empty.setObjectName("muted")
            empty.setWordWrap(True)
            self._list.addWidget(empty)
        for item in self._diagnostics:
            row = ProviderRow(item)
            self._list.addWidget(row)
            self._rows.append(row)
        self._list.addStretch(1)

        connected = sum(
            1 for item in self._diagnostics if item.status in ("ready", "not-applicable", "error")
        )
        total = len(self._diagnostics)
        self.summary.setText(f"{connected} of {total} connected")

    # -- actions --------------------------------------------------------

    def _recheck(self, checked: bool = False) -> None:
        if self._on_recheck is None:
            return
        try:
            diagnostics = self._on_recheck()
        except Exception as exc:  # a recheck must never close the dialog
            QMessageBox.critical(
                self,
                "Connect your providers",
                f"Could not check credentials: {exc}",
            )
            return
        self.set_diagnostics(diagnostics)
