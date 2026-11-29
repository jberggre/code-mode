"""Headless checks for the six CLI mascots and their three states."""

from __future__ import annotations

import os
import time
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtGui import QPixmap  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from app.mascots import MascotWidget  # noqa: E402

APP = QApplication.instance() or QApplication([])
PROVIDERS = ("freebuff", "copilot", "claude", "antigravity", "codex", "cursor")


class MascotStateTests(unittest.TestCase):
    @staticmethod
    def render(widget: MascotWidget) -> QPixmap:
        pixmap = QPixmap(30, 20)
        pixmap.fill(Qt.GlobalColor.transparent)
        widget.render(pixmap)
        return pixmap

    @staticmethod
    def opaque_pixels(pixmap: QPixmap) -> int:
        image = pixmap.toImage()
        return sum(
            image.pixelColor(x, y).alpha() > 8
            for y in range(image.height())
            for x in range(image.width())
        )

    @staticmethod
    def signature(pixmap: QPixmap) -> tuple[int, ...]:
        image = pixmap.toImage()
        return tuple(
            image.pixelColor(x, y).rgba()
            for y in range(image.height())
            for x in range(image.width())
        )

    def test_every_provider_renders_sleeping_running_and_adjusting(self):
        for kind in PROVIDERS:
            with self.subTest(kind=kind):
                widget = MascotWidget("cli", kind, kind)
                self.assertEqual(widget.state, "sleeping")
                sleeping = self.render(widget)
                self.assertGreater(self.opaque_pixels(sleeping), 50)
                self.assertEqual(sleeping.toImage().pixelColor(0, 0).alpha(), 0)

                widget.set_busy(True)
                self.assertEqual(widget.state, "running")
                running = self.render(widget)
                self.assertGreater(self.opaque_pixels(running), 50)

                widget.adjust()
                self.assertEqual(widget.state, "adjusting")
                adjusting = self.render(widget)
                self.assertGreater(self.opaque_pixels(adjusting), 50)

                self.assertNotEqual(self.signature(sleeping), self.signature(running))
                self.assertNotEqual(self.signature(running), self.signature(adjusting))
                self.assertNotEqual(self.signature(sleeping), self.signature(adjusting))

    def test_adjusting_returns_to_sleeping_after_its_timeout(self):
        widget = MascotWidget("cli", "freebuff", "freebuff")
        widget.adjust()
        widget._until = time.monotonic() - 1
        widget.tick()
        self.assertEqual(widget.state, "sleeping")


if __name__ == "__main__":
    unittest.main()
