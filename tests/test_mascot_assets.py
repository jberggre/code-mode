"""Checks for the bundled official mascot sprite sheet."""

from __future__ import annotations

import unittest
from pathlib import Path

from PySide6.QtGui import QImage

from app.mascots import CLI_PAINTED_SHAPES, CLI_SHAPE_BY_PROVIDER

ROOT = Path(__file__).resolve().parent.parent
SHEET = ROOT / "assets" / "mascots" / "clawd" / "clawd-sheet.png"
FRAME_WIDTH = 24
FRAME_HEIGHT = 16


class MascotAssetTests(unittest.TestCase):
    def test_all_six_cli_mascots_are_mapped_to_a_painter(self):
        self.assertEqual(
            set(CLI_SHAPE_BY_PROVIDER),
            {"freebuff", "copilot", "claude", "antigravity", "codex", "cursor"},
        )
        self.assertEqual(
            CLI_PAINTED_SHAPES,
            {"buffy", "rocket", "clawd", "astronaut", "terminal", "pointer"},
        )

    def test_clawd_sheet_has_six_aligned_frames(self):
        image = QImage(str(SHEET))
        self.assertFalse(image.isNull(), f"missing mascot sheet: {SHEET}")
        self.assertEqual(image.height(), FRAME_HEIGHT)
        self.assertEqual(image.width(), FRAME_WIDTH * 6)

    def test_clawd_sheet_is_transparent_pixel_art(self):
        image = QImage(str(SHEET))
        self.assertFalse(image.isNull())
        alphas = {
            image.pixelColor(x, y).alpha()
            for y in range(image.height())
            for x in range(image.width())
        }
        self.assertIn(0, alphas)
        self.assertTrue(any(alpha > 0 for alpha in alphas))


if __name__ == "__main__":
    unittest.main()
