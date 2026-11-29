"""Window options: pointer-leave collapse and the translucent panel."""

from __future__ import annotations

import os
import tempfile
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QEvent  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from app import theme  # noqa: E402
from app.options import normalise_options  # noqa: E402
from app.widget import UsageWidget  # noqa: E402

APP = QApplication.instance() or QApplication([])


def window_config(**options) -> dict:
    merged = normalise_options({})
    merged.update({"auto_refresh": False, **options})
    return {
        "providers": [],
        "refresh_minutes": 5,
        "options": merged,
    }


def dispose(widget: UsageWidget) -> None:
    """Tear down without shutdown(), which would save window geometry."""
    application = QApplication.instance()
    if application is not None:
        application.removeEventFilter(widget)
    widget.hide()
    widget._timer.stop()
    widget._age_timer.stop()
    widget._fit_timer.stop()
    widget._collapse_timer.stop()
    widget.deleteLater()
    APP.processEvents()


class WindowOptionDefaultsTests(unittest.TestCase):
    def test_defaults_are_off(self):
        options = normalise_options({})
        self.assertFalse(options["collapse_on_leave"])
        self.assertFalse(options["transparent"])

    def test_string_bools_are_read(self):
        options = normalise_options({"collapse_on_leave": "true", "transparent": "on"})
        self.assertTrue(options["collapse_on_leave"])
        self.assertTrue(options["transparent"])


class TranslucentStyleTests(unittest.TestCase):
    def test_style_uses_rgba_for_the_panel_and_cards(self):
        style = theme.translucent_stylesheet()
        self.assertIn("QFrame#panel", style)
        self.assertIn("QFrame#card", style)
        self.assertIn("rgba(", style)
        # The default look stays opaque.
        self.assertIn("rgba(13, 17, 23, 247)", theme.stylesheet())


class AutoCollapseTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.widget = UsageWidget(
            window_config(collapse_on_leave=True),
            config_file=os.path.join(self.directory.name, "providers.json"),
            fit_screen=False,
            use_cache=False,
        )
        self.widget._auto_collapsed = False
        self.widget._set_collapsed(False, save=False)
        self.widget.show()
        APP.processEvents()

    def tearDown(self):
        dispose(self.widget)
        self.directory.cleanup()

    def test_leave_collapses_and_enter_expands(self):
        with mock.patch("app.widget.cursor_inside", return_value=False):
            self.widget.eventFilter(self.widget.panel, QEvent(QEvent.Type.Leave))
        self.assertTrue(self.widget._collapse_timer.isActive())
        self.widget._collapse_timer.stop()

        with mock.patch("app.widget.cursor_inside", return_value=False):
            self.widget._auto_collapse()
        self.assertFalse(self.widget.scroll.isVisible())
        self.assertTrue(self.widget._auto_collapsed)

        with mock.patch("app.widget.cursor_inside", return_value=True):
            self.widget.eventFilter(self.widget.panel, QEvent(QEvent.Type.Enter))
        self.assertTrue(self.widget.scroll.isVisible())
        self.assertFalse(self.widget._auto_collapsed)

    def test_disabling_the_option_restores_the_open_widget(self):
        with mock.patch("app.widget.cursor_inside", return_value=False):
            self.widget._auto_collapse()
        self.assertFalse(self.widget.scroll.isVisible())

        self.widget.options["collapse_on_leave"] = False
        self.widget._apply_collapse_setting()
        self.assertTrue(self.widget.scroll.isVisible())


class TransparencyTests(unittest.TestCase):
    def test_translucent_option_sets_a_scoped_stylesheet(self):
        with tempfile.TemporaryDirectory() as directory:
            widget = UsageWidget(
                window_config(transparent=True),
                config_file=os.path.join(directory, "providers.json"),
                fit_screen=False,
                use_cache=False,
            )
            try:
                style = widget.styleSheet()
                self.assertIn("QFrame#panel", style)
                self.assertIn("QFrame#card", style)
                self.assertIn("rgba(", style)
            finally:
                dispose(widget)

    def test_disabling_transparency_restores_the_app_stylesheet(self):
        with tempfile.TemporaryDirectory() as directory:
            widget = UsageWidget(
                window_config(transparent=False),
                config_file=os.path.join(directory, "providers.json"),
                fit_screen=False,
                use_cache=False,
            )
            try:
                self.assertEqual(widget.styleSheet(), "")
            finally:
                dispose(widget)


if __name__ == "__main__":
    unittest.main()
