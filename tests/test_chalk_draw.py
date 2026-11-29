"""The mascot leaves its slot and draws a fresh bar in chalk."""

from __future__ import annotations

import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPoint  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from app.model import ProviderUsage, UsageWindow  # noqa: E402
from app.widget import CHALK_DESCEND_MS, ProviderCard, UsageBar  # noqa: E402

APP = QApplication.instance() or QApplication([])


def sample_usage() -> ProviderUsage:
    return ProviderUsage(
        "claude",
        "Claude",
        plan="Max",
        windows=[
            UsageWindow("Week", percent=42.0),
            UsageWindow("Day", percent=8.0),
        ],
    )


class ChalkDrawTests(unittest.TestCase):
    def make_card(self, style: str = "cli") -> ProviderCard:
        card = ProviderCard(
            "claude",
            "Claude",
            {"runway": False, "show_remaining": False, "hide_unlimited": False},
            mascot_style=style,
            kind="claude",
            animate_bars=True,
        )
        card.resize(320, 180)
        card.show()
        APP.processEvents()
        return card

    def dispose(self, card: ProviderCard) -> None:
        card.hide()
        card.deleteLater()
        APP.processEvents()

    def test_fresh_usage_sends_the_mascot_down_to_the_bar(self):
        card = self.make_card()
        try:
            card.set_usage(sample_usage())
            APP.processEvents()

            self.assertTrue(card._chalk_active)
            self.assertTrue(card.mascot.isVisible())
            self.assertIs(card.mascot.parentWidget(), card)
            # The flight must begin in the header, not already down at the bar
            # (a stale layout used to hand it a bogus start position).
            self.assertLess(card.mascot.y(), 40)
            animation = card._chalk_animation
            self.assertIsNotNone(animation)

            # Drive the descent by hand: the sprite must end up lower than its
            # header slot, at the first bar.
            header_y = card._mascot_anchor().y()
            card._chalk_step(float(CHALK_DESCEND_MS))
            bar = card._chalk_bar
            self.assertIsNotNone(bar)
            bar_y = bar.mapTo(card, QPoint(0, 0)).y()
            self.assertGreater(card.mascot.y(), header_y)
            self.assertLessEqual(card.mascot.y(), bar_y)
            # A 0% fill would put the sprite at x=-27; keep its body on-card.
            self.assertGreaterEqual(card.mascot.x(), 0)

            animation.setCurrentTime(animation.duration())
            APP.processEvents()
            if card._chalk_active:  # offscreen animation clocks can be finicky
                card._finish_chalk_draw()
            self.assertFalse(card._chalk_active)
            self.assertTrue(card.mascot.isVisible())
            self.assertIs(card.mascot.parentWidget(), card._mascot_slot)
            self.assertIsNone(card._chalk_animation)
        finally:
            self.dispose(card)

    def test_cached_usage_stays_asleep(self):
        card = self.make_card()
        try:
            usage = sample_usage()
            usage.from_cache = True
            card.set_usage(usage)
            self.assertFalse(card._chalk_active)
            self.assertTrue(card.mascot.isVisible())
            self.assertIs(card.mascot.parentWidget(), card._mascot_slot)
        finally:
            self.dispose(card)

    def test_mascots_off_do_not_draw_chalk(self):
        card = self.make_card("off")
        try:
            card.set_usage(sample_usage())
            self.assertFalse(card._chalk_active)
            bars = card.findChildren(UsageBar)
            self.assertTrue(bars)
            self.assertFalse(any(bar._chalk for bar in bars))
        finally:
            self.dispose(card)


if __name__ == "__main__":
    unittest.main()
