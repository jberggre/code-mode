"""Headless checks for the runway card and alert coalescing."""

from __future__ import annotations

import os
import unittest
from datetime import datetime, timedelta, timezone

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QLabel  # noqa: E402

from app.model import ProviderUsage, UsageWindow  # noqa: E402
from app.runway import HistoryPoint, QuotaRunway, project  # noqa: E402
from app.widget import ProviderCard, UsageWidget  # noqa: E402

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


class RunwayAlertTests(unittest.TestCase):
    class Sink:
        def __init__(self):
            self.options = {"alerts": True, "runway": True}
            self._alerted: set[str] = set()
            self.notifications: list[tuple[str, str]] = []
            self.persisted = 0

        def _persist_alerts(self):
            self.persisted += 1

        def _notify(self, title: str, body: str):
            self.notifications.append((title, body))

    @staticmethod
    def forecast(percent: float, eta_hours: float, reset_hours: float) -> QuotaRunway:
        return QuotaRunway(
            percent=percent,
            burn_per_hour=5.0,
            eta_seconds=eta_hours * 3600,
            reset_seconds=reset_hours * 3600,
            safe_per_hour=2.0,
            sample_count=4,
            span_seconds=3600,
            before_reset=True,
        )

    def test_multiple_warning_windows_emit_one_alert_for_the_earliest(self):
        reset = NOW + timedelta(hours=4)
        week = UsageWindow("Week", percent=80, resets_at=reset)
        session = UsageWindow("Session · 5h", percent=90, resets_at=reset)
        usage = ProviderUsage("claude", "Claude", windows=[week, session])
        runways = {
            "Week": self.forecast(80, eta_hours=2, reset_hours=4),
            "Session · 5h": self.forecast(90, eta_hours=1, reset_hours=4),
        }
        sink = self.Sink()

        UsageWidget._maybe_runway_alert(sink, usage, runways)
        self.assertEqual(
            sink.notifications,
            [("Claude: Session · 5h", "Runway 1h · before reset")],
        )
        self.assertEqual(sink.persisted, 1)
        self.assertEqual(
            sink._alerted,
            {f"claude|{reset.astimezone(timezone.utc).isoformat()}|runway"},
        )

        # The same provider/reset pair must not alert again on a later refresh.
        UsageWidget._maybe_runway_alert(sink, usage, runways)
        self.assertEqual(len(sink.notifications), 1)
        self.assertEqual(sink.persisted, 1)


if __name__ == "__main__":
    unittest.main()
