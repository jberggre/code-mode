"""Tests for the pure quota-runway forecast and local history."""

from __future__ import annotations

import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from app.history import UsageHistory
from app.model import ProviderUsage, UsageWindow
from app.runway import HistoryPoint, format_duration, project

NOW = datetime(2026, 11, 29, 12, 0, tzinfo=timezone.utc)


def window(percent: float, reset_hours: float | None = 10, label: str = "Week") -> UsageWindow:
    reset = NOW + timedelta(hours=reset_hours) if reset_hours is not None else None
    return UsageWindow(label=label, percent=percent, resets_at=reset)


class RunwayTests(unittest.TestCase):
    def test_projects_a_positive_burn_and_lasts_to_reset(self):
        forecast = project(
            window(50, reset_hours=3),
            [
                HistoryPoint(NOW - timedelta(hours=2), 30),
                HistoryPoint(NOW - timedelta(hours=1), 40),
                HistoryPoint(NOW, 50),
            ],
            now=NOW,
        )
        self.assertIsNotNone(forecast)
        assert forecast is not None
        self.assertAlmostEqual(forecast.burn_per_hour or 0, 10.0, places=1)
        self.assertAlmostEqual((forecast.eta_seconds or 0) / 3600, 5.0, places=1)
        self.assertFalse(forecast.before_reset)
        self.assertIn("lasts to reset", forecast.summary())
        self.assertIn("10.0%/hour", forecast.tooltip())

    def test_flags_a_window_that_will_run_out_before_reset(self):
        forecast = project(
            window(80, reset_hours=3),
            [
                HistoryPoint(NOW - timedelta(hours=1), 70),
                HistoryPoint(NOW, 80),
            ],
            now=NOW,
        )
        self.assertIsNotNone(forecast)
        assert forecast is not None
        self.assertTrue(forecast.before_reset)
        self.assertIn("before reset", forecast.summary())
        self.assertAlmostEqual(forecast.safe_per_hour or 0, 6.67, places=1)

    def test_ignores_short_or_flat_histories(self):
        short = project(
            window(50),
            [
                HistoryPoint(NOW - timedelta(minutes=5), 45),
                HistoryPoint(NOW, 50),
            ],
            now=NOW,
        )
        self.assertIsNone(short)
        flat = project(
            window(50),
            [
                HistoryPoint(NOW - timedelta(hours=2), 50),
                HistoryPoint(NOW, 50),
            ],
            now=NOW,
        )
        self.assertIsNone(flat)

    def test_ignores_points_from_a_different_reset_cycle(self):
        old_reset = NOW + timedelta(hours=1)
        forecast = project(
            window(20, reset_hours=10),
            [
                HistoryPoint(NOW - timedelta(hours=2), 5, old_reset),
                HistoryPoint(NOW - timedelta(hours=1), 10, old_reset),
                HistoryPoint(NOW, 20),
            ],
            now=NOW,
        )
        self.assertIsNone(forecast)

    def test_exhausted_window_is_reported(self):
        forecast = project(
            window(100, reset_hours=3),
            [
                HistoryPoint(NOW - timedelta(hours=1), 90),
                HistoryPoint(NOW, 100),
            ],
            now=NOW,
        )
        self.assertIsNotNone(forecast)
        assert forecast is not None
        self.assertEqual(forecast.summary(), "Quota exhausted")

    def test_duration_format(self):
        self.assertEqual(format_duration(30), "under a minute")
        self.assertEqual(format_duration(90), "1m")
        self.assertEqual(format_duration(3 * 3600 + 20 * 60), "3h 20m")
        self.assertEqual(format_duration(26 * 3600), "1d 2h")


class HistoryTests(unittest.TestCase):
    def usage(self, percent: float, label: str = "Week", reset_hours: float = 10) -> ProviderUsage:
        return ProviderUsage(
            "claude",
            "Claude",
            windows=[window(percent, reset_hours=reset_hours, label=label)],
        )

    def test_record_project_and_persist(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "history.json"
            history = UsageHistory(path)
            history.record(self.usage(30), at=NOW - timedelta(hours=2))
            history.record(self.usage(40), at=NOW - timedelta(hours=1))
            forecasts = history.record(self.usage(50), at=NOW)
            self.assertIn("Week", forecasts)
            self.assertTrue(history.save())
            reloaded = UsageHistory(path)
            again = reloaded.project(self.usage(50), now=NOW)
            self.assertIn("Week", again)
            self.assertEqual(again["Week"].sample_count, 3)

    def test_reset_or_drop_starts_a_new_history(self):
        with tempfile.TemporaryDirectory() as directory:
            history = UsageHistory(Path(directory) / "history.json")
            history.record(self.usage(80, reset_hours=1), at=NOW - timedelta(hours=2))
            history.record(self.usage(10, reset_hours=10), at=NOW - timedelta(hours=1))
            self.assertNotIn("Week", history.project(self.usage(10, reset_hours=10), now=NOW))
            forecasts = history.record(self.usage(20, reset_hours=10), at=NOW)
            self.assertIn("Week", forecasts)
            self.assertEqual(forecasts["Week"].sample_count, 2)

    def test_errors_and_unlimited_windows_are_not_recorded(self):
        with tempfile.TemporaryDirectory() as directory:
            history = UsageHistory(Path(directory) / "history.json")
            failed = ProviderUsage("claude", "Claude", error="boom")
            self.assertEqual(history.record(failed, at=NOW), {})
            unlimited = ProviderUsage(
                "claude",
                "Claude",
                windows=[UsageWindow("Chat", unlimited=True)],
            )
            self.assertEqual(history.record(unlimited, at=NOW), {})


if __name__ == "__main__":
    unittest.main()
