"""The Connect screen and the widget's connected-provider filtering."""

from __future__ import annotations

import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication  # noqa: E402

from app.connect_dialog import ConnectDialog  # noqa: E402
from app.diagnostics import ProviderDiagnostic, hidden_provider_ids  # noqa: E402
from app.widget import UsageWidget  # noqa: E402

APP = QApplication.instance() or QApplication([])


def report(provider_id: str, status: str) -> ProviderDiagnostic:
    return ProviderDiagnostic(
        provider_id,
        provider_id.title(),
        "claude" if provider_id == "claude" else "codex",
        status,
        "OS keychain",
        "Not signed in." if status == "missing" else "Token found",
        "Run the CLI once." if status == "missing" else "",
    )


class VisibilityTests(unittest.TestCase):
    def test_missing_providers_stay_off_the_widget(self):
        config = {"providers": [{"type": "claude"}, {"type": "codex"}]}
        specs, by_id = UsageWidget._prepare_specs(config, {"codex"})
        self.assertEqual([spec["id"] for spec in specs], ["claude"])
        # The hidden entry is still known for menus and the connect screen.
        self.assertEqual(set(by_id), {"claude", "codex"})

    def test_errors_and_connected_providers_stay_visible(self):
        diagnostics = [
            report("claude", "ready"),
            report("codex", "missing"),
            report("cursor", "error"),
        ]
        self.assertEqual(hidden_provider_ids(diagnostics), {"codex"})
        config = {
            "providers": [
                {"type": "claude"},
                {"type": "codex"},
                {"type": "cursor"},
            ]
        }
        specs, _ = UsageWidget._prepare_specs(
            config, hidden_provider_ids(diagnostics)
        )
        self.assertEqual([spec["id"] for spec in specs], ["claude", "cursor"])

    def test_disabled_entries_are_skipped_even_with_credentials(self):
        config = {
            "providers": [
                {"type": "claude", "enabled": False},
                {"type": "codex"},
            ]
        }
        specs, _ = UsageWidget._prepare_specs(config)
        self.assertEqual([spec["id"] for spec in specs], ["codex"])


class ConnectDialogTests(unittest.TestCase):
    def test_lists_every_provider_and_rechecks(self):
        items = [report("claude", "ready"), report("codex", "missing")]
        dialog = ConnectDialog(items, lambda: [report("claude", "ready"), report("codex", "ready")])
        try:
            self.assertEqual(dialog.summary.text(), "1 of 2 connected")
            self.assertIn("Connect your providers", dialog.windowTitle())
            rows = {row.provider_id: row for row in dialog._rows}
            self.assertEqual(rows["codex"].status.text(), "Not connected")
            self.assertEqual(rows["claude"].status.text(), "Connected")

            dialog._recheck()
            self.assertEqual(dialog.summary.text(), "2 of 2 connected")
            rows = {row.provider_id: row for row in dialog._rows}
            self.assertEqual(rows["codex"].status.text(), "Connected")
        finally:
            dialog.deleteLater()

    def test_disabled_providers_do_not_count_as_connected(self):
        items = [report("claude", "ready"), report("codex", "disabled")]
        dialog = ConnectDialog(items)
        try:
            self.assertEqual(dialog.summary.text(), "1 of 2 connected")
            rows = {row.provider_id: row for row in dialog._rows}
            self.assertEqual(rows["codex"].status.text(), "Off")
        finally:
            dialog.deleteLater()

    def test_empty_configuration_is_explained(self):
        dialog = ConnectDialog([])
        try:
            self.assertEqual(dialog.summary.text(), "0 of 0 connected")
            self.assertFalse(dialog.recheck_button.isEnabled())
        finally:
            dialog.deleteLater()


if __name__ == "__main__":
    unittest.main()
