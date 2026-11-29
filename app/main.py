"""Entry point: the widget, a terminal check, or an offscreen render."""

from __future__ import annotations

import argparse
import json
import sys

from .config import ConfigError, config_path, load_config
from .demo import demo_usages
from .diagnostics import diagnose_config, format_diagnostics
from .model import format_reset, window_value
from .providers import fetch_provider


def run_diagnose(config: dict, as_json: bool = False) -> int:
    diagnostics = diagnose_config(config)
    if as_json:
        print(json.dumps([item.as_dict() for item in diagnostics], indent=2))
    else:
        print(format_diagnostics(diagnostics))
    return 0


def run_check(config: dict) -> int:
    for spec in config.get("providers") or []:
        usage = fetch_provider(spec)
        line = usage.label
        if usage.plan:
            line += f"  ·  {usage.plan}"
        print(line)
        if usage.error:
            print(f"  ! {usage.error}" + (f"  ({usage.hint})" if usage.hint else ""))
        for window in usage.windows:
            percent = window.used_percent()
            percent_text = f"{percent:.0f}%" if percent is not None else ("unlimited" if window.unlimited else "")
            row = f"  {window.label:<18} {window_value(window):<26} {percent_text:>9}"
            print(f"{row}  {format_reset(window.resets_at)}".rstrip())
        print()
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="codemode",
        description="A desktop widget for AI provider usage and allowances.",
    )
    parser.add_argument("--config", help="path to providers.json")
    parser.add_argument("--check", action="store_true", help="print each provider's usage and exit")
    parser.add_argument(
        "--diagnose",
        action="store_true",
        help="check local credentials without contacting providers and exit",
    )
    parser.add_argument("--json", action="store_true", help="machine-readable --diagnose output")
    parser.add_argument("--render", metavar="PNG", help="render the widget with sample data and exit")
    parser.add_argument("--hidden", action="store_true", help="start in the tray without showing the window")
    args = parser.parse_args(argv)

    if args.check or args.diagnose:
        try:
            config = load_config(args.config)
        except ConfigError as exc:
            print(f"Config error: {exc}", file=sys.stderr)
            return 2
        if args.diagnose:
            return run_diagnose(config, as_json=args.json)
        return run_check(config)

    from PySide6.QtWidgets import QApplication, QMessageBox

    from . import theme
    from .widget import UsageWidget, make_icon, render_widget

    app = QApplication(sys.argv[:1])
    app.setApplicationName("CodeMode")
    app.setApplicationDisplayName("CodeMode")
    app.setWindowIcon(make_icon(64))
    app.setStyleSheet(theme.stylesheet())
    app.setQuitOnLastWindowClosed(False)

    path = config_path(args.config)
    try:
        config = load_config(args.config)
    except ConfigError as exc:
        QMessageBox.critical(None, "CodeMode", f"providers.json could not be read:\n\n{exc}")
        return 2

    widget = UsageWidget(config, path, fit_screen=not args.render, use_cache=not args.render)
    if args.render:
        widget.show()
        widget.apply_usages(demo_usages())
        for _ in range(3):
            app.processEvents()
        render_widget(widget, args.render)
        print(f"wrote {args.render}")
        return 0

    app.aboutToQuit.connect(widget.shutdown)
    widget.setup_tray()
    if not args.hidden:
        widget.show()
    widget.start()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
