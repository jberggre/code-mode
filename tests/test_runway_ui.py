"""Headless check that the provider card shows the runway forecast."""

from __future__ import annotations

import os
import unittest
from datetime import datetime, timedelta, timezone

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QLabel  # noqa: E402

from app.model import ProviderUsage, UsageWindow  # noqa: E402
from app.runway import HistoryPoint, project  # noqa: E402
from app.widget import ProviderCard  # noqa: E402

APP = QApplication.instance() or QApplication([])
NOW = datetime.now(timezone.utc)


class RunwayCardTests(unittest.TestCase):
    def card(self, show_runway: bool) -> ProviderCard:
        return ProviderCard(
            "claude",
            "Claude",
            {"runway": show_runway, "show_remaining": False, "hide_unlimited": False},
            mascot_style="off",
        )

    @staticmethod
    def labels(card: ProviderCard) -> list[str]:
        return [
            label.text()
            for label in card.findChildren(QLabel)
            if label.objectName() == "runwayWarn"
        ]

    def test_warning_is_rendered(self):
        window = UsageWindow(
            "Week",
            percent=80,
            resets_at=NOW + timedelta(hours=3),
        )
        forecast = project(
            window,
            [
                HistoryPoint(NOW - timedelta(hours=1), 70),
                HistoryPoint(NOW, 80),
            ],
            now=NOW,
        )
        self.assertIsNotNone(forecast)
        assert forecast is not None
        card = self.card(True)
        card.set_usage(
            ProviderUsage("claude", "Claude", windows=[window]),
            {"Week": forecast},
        )
        self.assertEqual(self.labels(card), ["Runway 2h · before reset"])
        label = next(
            label for label in card.findChildren(QLabel) if label.objectName() == "runwayWarn"
        )
        self.assertIn("safe pace", label.toolTip())

    def test_option_off_hides_the_forecast(self):
        window = UsageWindow("Week", percent=80, resets_at=NOW + timedelta(hours=3))
        forecast = project(
            window,
            [
                HistoryPoint(NOW - timedelta(hours=1), 70),
                HistoryPoint(NOW, 80),
            ],
            now=NOW,
        )
        assert forecast is not None
        card = self.card(False)
        card.set_usage(
            ProviderUsage("claude", "Claude", windows=[window]),
            {"Week": forecast},
        )
        self.assertEqual(self.labels(card), [])


if __name__ == "__main__":
    unittest.main()
