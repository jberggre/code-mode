"""The CodeMode window: a small always-on-top usage dashboard."""

from __future__ import annotations

import math
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

from PySide6.QtCore import (
    QEasingCurve,
    QEvent,
    QPoint,
    QPointF,
    QRectF,
    QSettings,
    Qt,
    QThread,
    QTimer,
    QUrl,
    QVariantAnimation,
    Signal,
)
from PySide6.QtGui import (
    QCursor,
    QColor,
    QDesktopServices,
    QFont,
    QIcon,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMenu,
    QPushButton,
    QScrollArea,
    QSystemTrayIcon,
    QVBoxLayout,
    QWidget,
)

from . import theme, winplatform
from .config import ConfigError, config_path, load_config, update_config_file
from .diagnostics import ProviderDiagnostic, diagnose_config, hidden_provider_ids
from .history import UsageHistory
from .localapi import UsageServer
from .mascots import MascotWidget
from .model import ProviderUsage, UsageWindow, window_detail, window_value
from .options import highest_threshold, normalise_options, options_for
from .providers import fetch_provider, make_id, provider_label
from .runway import QuotaRunway
from .state import UsageCache, snapshot_payload, usage_text

STYLES = theme.COLORS

DASHBOARD_URLS = {
    "freebuff": "https://freebuff.com/?settings=usage",
    "copilot": "https://github.com/settings/billing",
    "claude": "https://claude.ai/settings/usage",
    "antigravity": "https://antigravity.google/docs/cli/commands/usage",
}


def cursor_inside(window: QWidget) -> bool:
    """Whether the pointer is over the window, used by hover and collapse."""
    return window.frameGeometry().contains(QCursor.pos())


def bar_color(percent: float | None) -> QColor:
    if percent is None:
        return QColor(STYLES["muted"])
    if percent >= 90:
        return QColor(STYLES["bad"])
    if percent >= 70:
        return QColor(STYLES["warn"])
    return QColor(STYLES["ok"])


CHALK_DESCEND_MS = 180
CHALK_DRAW_MS = 650
CHALK_RETURN_MS = 200


def _ease_out(value: float) -> float:
    value = max(0.0, min(1.0, value))
    return 1.0 - (1.0 - value) ** 3


def _ease_in_out(value: float) -> float:
    value = max(0.0, min(1.0, value))
    return value * value * (3.0 - 2.0 * value)


def make_icon(size: int = 64) -> QIcon:
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(STYLES["accent"]))
    painter.drawRoundedRect(QRectF(1, 1, size - 2, size - 2), size * 0.27, size * 0.27)
    painter.setPen(QColor("#0d1117"))
    font = QFont("Segoe UI", int(size * 0.5))
    font.setBold(True)
    painter.setFont(font)
    painter.drawText(pixmap.rect(), Qt.AlignmentFlag.AlignCenter, "C")
    painter.end()
    return QIcon(pixmap)


def make_badge_icon(percent: float | None) -> QIcon:
    """Tray icon with a ring showing the worst quota percentage."""
    size = 64
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(QPen(QColor("#2a323d"), 1))
    painter.setBrush(QColor("#10151c"))
    painter.drawRoundedRect(QRectF(1, 1, size - 2, size - 2), size * 0.27, size * 0.27)

    if percent is None:
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(STYLES["accent"]))
        painter.drawRoundedRect(QRectF(12, 12, 40, 40), 10, 10)
        painter.setPen(QColor("#0d1117"))
        font = QFont("Segoe UI", 19)
        font.setBold(True)
        painter.setFont(font)
        painter.drawText(pixmap.rect(), Qt.AlignmentFlag.AlignCenter, "C")
    else:
        value = max(0.0, min(100.0, percent))
        ring = QRectF(11, 11, 42, 42)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor("#2b333d"), 6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.drawArc(ring, 0, 360 * 16)
        painter.setPen(QPen(bar_color(value), 6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.drawArc(ring, 90 * 16, -int(value * 3.6 * 16))
        painter.setPen(QColor(STYLES["text"]))
        font = QFont("Segoe UI", 16)
        font.setBold(True)
        painter.setFont(font)
        painter.drawText(pixmap.rect(), Qt.AlignmentFlag.AlignCenter, f"{value:.0f}")
    painter.end()
    return QIcon(pixmap)


def worst_percent(usage: ProviderUsage) -> float | None:
    values = [
        window.used_percent()
        for window in usage.windows
        if not window.unlimited and window.used_percent() is not None
    ]
    return max(values) if values else None


def render_widget(widget: QWidget, path: str) -> None:
    pixmap = widget.grab()
    canvas = QPixmap(pixmap.size())
    canvas.fill(QColor("#0b0f14"))
    painter = QPainter(canvas)
    painter.drawPixmap(0, 0, pixmap)
    painter.end()
    destination = Path(path)
    if destination.parent and not destination.parent.exists():
        destination.parent.mkdir(parents=True, exist_ok=True)
    if not canvas.save(str(destination)):
        raise RuntimeError(f"Could not write {destination}")


def icon_button(text: str, tooltip: str, slot) -> QPushButton:
    button = QPushButton(text)
    button.setObjectName("iconButton")
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    button.setToolTip(tooltip)
    button.setFixedSize(22, 22)
    button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
    button.clicked.connect(lambda: slot())
    return button


class UsageBar(QWidget):
    """A thin rounded meter; QSS progress bars are awkward to colour per row."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setFixedHeight(5)
        self._percent = 0.0
        self._color = QColor(STYLES["ok"])
        self._animation: QVariantAnimation | None = None
        self._start_timer: QTimer | None = None
        self._chalk = False

    @property
    def percent(self) -> float:
        return self._percent

    def set_chalk(self, enabled: bool) -> None:
        """Dry, hand-drawn texture for the fill while mascots are enabled."""
        if enabled != self._chalk:
            self._chalk = enabled
            self.update()

    def set_value(
        self,
        percent: float | None,
        color: QColor,
        *,
        start: float | None = None,
        animate: bool = False,
        delay: int = 0,
    ) -> None:
        target = 0.0 if percent is None else max(0.0, min(100.0, float(percent)))
        self._color = color
        if self._start_timer is not None:
            self._start_timer.stop()
            self._start_timer = None
        if self._animation is not None:
            self._animation.stop()
            self._animation = None
        if animate and start is not None and abs(target - float(start)) > 0.4:
            # Sit at the old reading while the mascot walks down to the bar.
            self._percent = max(0.0, min(100.0, float(start)))
            self.update()
            animation = QVariantAnimation(self)
            animation.setStartValue(self._percent)
            animation.setEndValue(target)
            animation.setDuration(600)
            animation.setEasingCurve(QEasingCurve.Type.OutCubic)
            animation.valueChanged.connect(self._animated_value)
            self._animation = animation
            if delay > 0:
                timer = QTimer(self)
                timer.setSingleShot(True)
                timer.setInterval(delay)
                timer.timeout.connect(animation.start)
                self._start_timer = timer
                timer.start()
            else:
                animation.start()
            return
        self._percent = target
        self.update()

    def _animated_value(self, value) -> None:
        self._percent = max(0.0, min(100.0, float(value)))
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802 (Qt API)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        full = QRectF(0, 0, self.width(), self.height())
        painter.setBrush(QColor(STYLES["track"]))
        painter.drawRoundedRect(full, 2.5, 2.5)
        if self._percent > 0:
            width = max(4.0, full.width() * self._percent / 100.0)
            painter.setBrush(self._color)
            painter.drawRoundedRect(QRectF(0, 0, width, full.height()), 2.5, 2.5)
            if self._chalk:
                self._paint_chalk(painter, width, full.height())
        painter.end()

    def _paint_chalk(self, painter: QPainter, width: float, height: float) -> None:
        """Dragged, streaky coverage, a dusty leading edge and stray specks."""
        painter.save()
        clip = QPainterPath()
        clip.addRoundedRect(QRectF(0, 0, width, height), 2.5, 2.5)
        painter.setClipPath(clip)
        # Broken white strokes at a few heights so the fill never reads as
        # solid paint; chalk skips over the grain of the board.
        for row, alpha in ((1.1, 46), (2.7, 38)):
            x = 0.0
            index = 0
            while x < width:
                span = min(6.0 + (index * 5) % 10, width - x)
                painter.fillRect(
                    QRectF(x, row, span, 0.8),
                    QColor(255, 255, 255, alpha + (index * 11) % 26),
                )
                x += span + 2.0 + (index % 4)
                index += 1
        x = 1.0
        index = 0
        while x < width:
            alpha = 34 + (index * 13) % 52
            painter.fillRect(
                QRectF(x, 0.5 + (index % 3) * 1.1, 1.0, 0.8),
                QColor(255, 255, 255, alpha),
            )
            x += 3.0 + (index % 3)
            index += 1
        painter.restore()
        # A dusty leading edge, not a bright caret: the sprite supplies the
        # bright chalk contact while it is there, this stays afterwards.
        painter.fillRect(
            QRectF(max(0.0, width - 1.5), 0.5, 1.5, height - 1.0),
            QColor(255, 255, 255, 130),
        )
        if width < self.width() - 1:
            painter.fillRect(QRectF(width + 2, 1.2, 1, 1), QColor(240, 246, 252, 120))
            painter.fillRect(
                QRectF(width + 4, height - 2.2, 1, 1), QColor(240, 246, 252, 70)
            )


class ProviderCard(QFrame):
    context_requested = Signal(str)

    def __init__(
        self,
        provider_id: str,
        label: str,
        options: dict,
        *,
        mascot_style: str = "off",
        kind: str = "",
        animate_bars: bool = True,
    ):
        super().__init__()
        self.provider_id = provider_id
        self._options = options
        self._usage: ProviderUsage | None = None
        self._runways: dict[str, QuotaRunway] = {}
        self._compact = False
        self._placeholder = "Fetching…"
        self._mascot_style = mascot_style
        self._animate_bars = animate_bars
        self._percent_by_label: dict[str, float | None] = {}
        self._chalk_animation: QVariantAnimation | None = None
        self._chalk_bar: UsageBar | None = None
        self._chalk_start_percent = 0.0
        self._chalk_active = False
        self._fresh_update = False
        self.setObjectName("card")
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(
            lambda position: self.context_requested.emit(self.provider_id)
        )

        outer = QVBoxLayout(self)
        outer.setContentsMargins(11, 8, 11, 10)
        outer.setSpacing(6)

        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        header.setSpacing(6)
        self.name = QLabel()
        self.name.setObjectName("providerName")
        self.name.setText(self.name.fontMetrics().elidedText(label, Qt.TextElideMode.ElideRight, 168))
        self.name.setToolTip(label)
        self.plan = QLabel()
        self.plan.setObjectName("chip")
        self.plan.hide()
        self.dot = QLabel()
        self.dot.setFixedSize(7, 7)
        # A fixed slot keeps the header from reflowing while the mascot is away.
        self._mascot_slot = QWidget()
        self._mascot_slot.setFixedSize(30, 20)
        self._mascot_slot.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.mascot = MascotWidget(
            mascot_style, provider_id, kind or provider_id, self._mascot_slot
        )
        self.mascot.move(0, 0)
        self.mascot.setToolTip(f"{label} mascot")
        self._mascot_slot.setToolTip(f"{label} mascot")
        header.addWidget(self._mascot_slot)
        header.addWidget(self.name)
        header.addWidget(self.plan)
        header.addStretch(1)
        header.addWidget(self.dot)
        outer.addLayout(header)

        self.stale = QLabel()
        self.stale.setObjectName("staleText")
        self.stale.hide()
        outer.addWidget(self.stale)

        self.body = QVBoxLayout()
        self.body.setContentsMargins(0, 0, 0, 0)
        self.body.setSpacing(7)
        outer.addLayout(self.body)
        self._render()

    def set_options(self, options: dict) -> None:
        self._options = options
        self._render()

    def set_compact(self, compact: bool) -> None:
        if compact == self._compact:
            return
        self._compact = compact
        self._render()

    def set_mascot_style(self, style: str) -> None:
        self._mascot_style = style
        self.mascot.set_style(style)
        if style == "off":
            self._stop_chalk_draw()

    def set_busy(self, busy: bool) -> None:
        self.mascot.set_busy(busy)

    def set_loading(self) -> None:
        self._usage = None
        self._placeholder = "Pinging…"
        self._render()

    def set_idle(self) -> None:
        self._usage = None
        self._placeholder = "Not checked yet"
        self.mascot.set_busy(False)
        self._render()

    def set_usage(
        self,
        usage: ProviderUsage,
        runways: dict[str, QuotaRunway] | None = None,
    ) -> None:
        self._usage = usage
        self._runways = dict(runways or {})
        if self._animate_bars and self._mascot_style != "off" and not usage.from_cache:
            self.mascot.adjust()
        self._fresh_update = not usage.from_cache
        self._render()

    def _set_dot(self, color: str) -> None:
        self.dot.setStyleSheet(f"background: {color}; border-radius: 3px;")

    def _clear_body(self) -> None:
        while self.body.count():
            item = self.body.takeAt(0)
            widget = item.widget()
            if widget is not None:
                # Reparent immediately: deleteLater() would leave the old row
                # painted over the new one until the next deferred-delete pass.
                widget.hide()
                widget.setParent(None)
                widget.deleteLater()

    def _render(self) -> None:
        fresh = self._fresh_update
        self._fresh_update = False
        self._stop_chalk_draw()
        usage = self._usage
        previous = dict(self._percent_by_label)
        self._clear_body()

        if usage is None:
            self._set_dot(STYLES["muted"])
            self.plan.hide()
            self.stale.hide()
            message = QLabel(self._placeholder)
            message.setObjectName("muted")
            self.body.addWidget(message)
            return

        self._set_dot(
            STYLES["bad"]
            if usage.error
            else (STYLES["warn"] if usage.from_cache else STYLES["ok"])
        )
        plan = usage.plan.strip()
        self.plan.setText(plan)
        self.plan.setVisible(bool(plan))

        if usage.from_cache and usage.captured_at and not usage.error:
            self.stale.setText(f"cached · {usage.captured_at.astimezone():%H:%M}")
            self.stale.show()
        else:
            self.stale.hide()

        if usage.error:
            error = QLabel(usage.error)
            error.setObjectName("errorText")
            error.setWordWrap(True)
            self.body.addWidget(error)
            if usage.hint:
                hint = QLabel(usage.hint)
                hint.setObjectName("hintText")
                hint.setWordWrap(True)
                self.body.addWidget(hint)
            return

        windows = usage.windows
        if self._options.get("hide_unlimited"):
            windows = [window for window in windows if not window.unlimited]
        if not windows:
            message = QLabel("All windows unlimited" if usage.windows else "No quota reported")
            message.setObjectName("muted")
            self.body.addWidget(message)
            self._percent_by_label = {}
            return

        if self._compact:
            windows = [self._worst_window(windows)]

        remaining = bool(self._options.get("show_remaining"))
        animate = self._animate_bars and self._mascot_style != "off" and not usage.from_cache
        show_runway = bool(self._options.get("runway", True))
        for window in windows:
            self.body.addWidget(
                self._window_row(
                    window,
                    remaining,
                    previous.get(window.label),
                    animate,
                    self._runways.get(window.label) if show_runway else None,
                    delay=CHALK_DESCEND_MS if fresh else 0,
                )
            )
        self._percent_by_label = {
            window.label: window.used_percent()
            for window in windows
            if window.used_percent() is not None
        }
        if fresh and animate:
            # Wait for the new rows to be laid out: mid-_render the bar still
            # reports its 640px default width and the sprite flies from nowhere.
            QTimer.singleShot(0, self, self._start_chalk_draw)

    # -- chalkboard drawing -------------------------------------------

    def _mascot_anchor(self) -> QPointF:
        """The header slot, in card coordinates.

        Deliberately not the mascot's own position: while it is away drawing,
        its position is the moving target, so using it would make the return
        leg stand still and snap back at the end.
        """
        return QPointF(self._mascot_slot.mapTo(self, QPoint(0, 0)))

    def _chalk_anchor(
        self, origin: QPoint, width: int, percent: float
    ) -> QPointF:
        edge = origin.x() + width * max(0.0, min(100.0, percent)) / 100.0
        # The chalk tip is at (29, 12) in the sprite: ride the leading edge,
        # but never let the body leave the card (a 0% fill would put it at -27).
        left = edge - 27.0
        left = max(2.0, min(left, float(self.width() - self.mascot.width() - 2)))
        return QPointF(left, origin.y() - 12.0)

    def _start_chalk_draw(self) -> None:
        """Send the mascot down to the first bar and let it draw the line."""
        if not self.isVisible() or self._chalk_active or self._mascot_style == "off":
            return
        self.layout().activate()
        self.body.activate()
        bars = [bar for bar in self.findChildren(UsageBar) if not bar.isHidden()]
        bar = next((candidate for candidate in bars if candidate.percent is not None), None)
        if bar is None:
            return

        self._chalk_bar = bar
        self._chalk_start_percent = bar.percent
        self._chalk_active = True
        self.mascot.adjust()
        home = self._mascot_anchor().toPoint()
        self.mascot.setParent(self)
        self.mascot.move(home)
        self.mascot.show()
        self.mascot.raise_()

        total = CHALK_DESCEND_MS + CHALK_DRAW_MS + CHALK_RETURN_MS
        animation = QVariantAnimation(self)
        animation.setStartValue(0.0)
        animation.setEndValue(float(total))
        animation.setDuration(total)
        animation.valueChanged.connect(self._chalk_step)
        animation.finished.connect(self._finish_chalk_draw)
        self._chalk_animation = animation
        animation.start()

    def _chalk_step(self, value: float) -> None:
        bar = self._chalk_bar
        if bar is None:
            return
        try:
            origin = bar.mapTo(self, QPoint(0, 0))
            live = bar.percent
        except RuntimeError:  # the row was rebuilt under the animation
            self._finish_chalk_draw()
            return
        elapsed = float(value)
        if elapsed <= CHALK_DESCEND_MS:
            progress = _ease_out(elapsed / CHALK_DESCEND_MS)
            start = self._mascot_anchor()
            target = self._chalk_anchor(origin, bar.width(), self._chalk_start_percent)
            x = start.x() + (target.x() - start.x()) * progress
            y = start.y() + (target.y() - start.y()) * progress
            self.mascot.move(round(x), round(y))
        elif elapsed <= CHALK_DESCEND_MS + CHALK_DRAW_MS:
            wobble = math.sin((elapsed - CHALK_DESCEND_MS) / 55.0) * 0.9
            target = self._chalk_anchor(origin, bar.width(), live)
            self.mascot.move(round(target.x()), round(target.y() + wobble))
        else:
            progress = _ease_in_out(
                (elapsed - CHALK_DESCEND_MS - CHALK_DRAW_MS) / CHALK_RETURN_MS
            )
            start = self._chalk_anchor(origin, bar.width(), live)
            target = self._mascot_anchor()
            x = start.x() + (target.x() - start.x()) * progress
            y = start.y() + (target.y() - start.y()) * progress
            self.mascot.move(round(x), round(y))

    def _restore_mascot(self) -> None:
        if self.mascot.parentWidget() is not self._mascot_slot:
            self.mascot.setParent(self._mascot_slot)
            self.mascot.move(0, 0)
        self.mascot.setVisible(self._mascot_style != "off")

    def _finish_chalk_draw(self) -> None:
        animation = self._chalk_animation
        self._chalk_animation = None
        if animation is not None:
            animation.deleteLater()
        if not self._chalk_active:
            return
        self._chalk_active = False
        self._chalk_bar = None
        self._restore_mascot()

    def _stop_chalk_draw(self) -> None:
        animation = self._chalk_animation
        self._chalk_animation = None
        if animation is not None:
            animation.stop()
            animation.deleteLater()
        if not self._chalk_active:
            return
        self._chalk_active = False
        self._chalk_bar = None
        self._restore_mascot()

    @staticmethod
    def _worst_window(windows: list[UsageWindow]) -> UsageWindow:
        scored = [
            (window.used_percent(), window)
            for window in windows
            if window.used_percent() is not None
        ]
        if not scored:
            return windows[0]
        return max(scored, key=lambda item: item[0])[1]

    def _window_row(
        self,
        window: UsageWindow,
        remaining: bool,
        start_percent: float | None = None,
        animate: bool = False,
        runway: QuotaRunway | None = None,
        delay: int = 0,
    ) -> QWidget:
        row = QWidget()
        layout = QVBoxLayout(row)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(2)

        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0)
        top.setSpacing(8)
        label = QLabel(window.label)
        label.setObjectName("windowLabel")
        label.setText(label.fontMetrics().elidedText(window.label, Qt.TextElideMode.ElideRight, 176))
        value = QLabel(window_value(window, remaining=remaining))
        value.setObjectName("windowValue")
        value.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        top.addWidget(label)
        top.addStretch(1)
        top.addWidget(value)
        layout.addLayout(top)

        if not window.unlimited:
            percent = window.used_percent()
            bar = UsageBar()
            bar.set_chalk(self._mascot_style != "off")
            bar.set_value(
                percent,
                bar_color(percent),
                start=start_percent if start_percent is not None else 0.0,
                animate=animate,
                delay=delay if animate else 0,
            )
            layout.addWidget(bar)

        detail = window_detail(window, remaining=remaining)
        if detail:
            footnote = QLabel(detail)
            footnote.setObjectName("resetText")
            layout.addWidget(footnote)
        if runway is not None:
            summary = runway.summary()
            if summary:
                forecast = QLabel(summary)
                forecast.setObjectName("runwayWarn" if runway.before_reset else "runwayText")
                forecast.setToolTip(runway.tooltip())
                layout.addWidget(forecast)
        return row


class TitleBar(QWidget):
    def __init__(self, window: "UsageWidget"):
        super().__init__(window)
        self._window = window
        self._drag_offset: QPoint | None = None

        row = QHBoxLayout(self)
        row.setContentsMargins(1, 0, 0, 0)
        row.setSpacing(6)

        dot = QFrame()
        dot.setObjectName("logoDot")
        dot.setFixedSize(11, 11)
        dot.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        title = QLabel("CodeMode")
        title.setObjectName("appTitle")
        title.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        subtitle = QLabel("usage")
        subtitle.setObjectName("appSubtitle")
        subtitle.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)

        row.addWidget(dot)
        row.addSpacing(1)
        row.addWidget(title)
        row.addWidget(subtitle)
        row.addStretch(1)

        self.refresh_button = icon_button("↻", "Refresh now", window.refresh)
        settings_button = icon_button("⚙", "Settings", window.open_settings)
        self.collapse_button = icon_button("▾", "Collapse", window.toggle_collapsed)
        self.close_button = icon_button("✕", "Hide to tray", window.close_clicked)
        row.addWidget(self.refresh_button)
        row.addWidget(settings_button)
        row.addWidget(self.collapse_button)
        row.addWidget(self.close_button)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_offset = event.globalPosition().toPoint() - self._window.frameGeometry().topLeft()
            event.accept()

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._drag_offset is not None and event.buttons() & Qt.MouseButton.LeftButton:
            self._window.move(event.globalPosition().toPoint() - self._drag_offset)
            event.accept()

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        self._drag_offset = None

    def mouseDoubleClickEvent(self, event) -> None:  # noqa: N802
        self._window.toggle_collapsed()


class RefreshThread(QThread):
    result = Signal(object)

    def __init__(self, specs: list[dict], parent: QWidget | None = None):
        super().__init__(parent)
        self._specs = list(specs)

    def run(self) -> None:
        from concurrent.futures import ThreadPoolExecutor, as_completed

        workers = min(4, max(1, len(self._specs)))
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futures = [pool.submit(fetch_provider, spec) for spec in self._specs]
            for future in as_completed(futures):
                try:
                    usage = future.result()
                except Exception as exc:  # defensive: fetch_provider already catches
                    usage = ProviderUsage(provider_id="", label="", error=str(exc))
                self.result.emit(usage)


class UsageWidget(QWidget):
    def __init__(
        self,
        config: dict,
        config_file: Path | None = None,
        *,
        fit_screen: bool = True,
        use_cache: bool = True,
    ):
        super().__init__()
        self.config = config
        self.config_file = config_file or config_path()
        self.settings = QSettings("CodeMode", "UsageWidget")
        self.options = options_for(config)
        self._fit_screen = fit_screen
        self._use_cache = use_cache
        self._cache = UsageCache() if (use_cache and self.options["cache"]) else None
        if use_cache and self.options["cache"]:
            self._history = UsageHistory()
        else:
            self._history = UsageHistory(persist=False)
        self._cache_good: dict[str, ProviderUsage] = {}
        self._usages: dict[str, ProviderUsage] = {}
        self._runways: dict[str, dict[str, QuotaRunway]] = {}
        self._specs: list[dict] = []
        self._spec_by_id: dict[str, dict] = {}
        self._cards: dict[str, ProviderCard] = {}
        self._busy: set[str] = set()
        self._threads: dict[int, RefreshThread] = {}
        self._thread_specs: dict[int, set[str]] = {}
        self._alerted = self._load_alerts()
        self._lock = threading.RLock()
        self._last_refresh: datetime | None = None
        self._hovered = False
        self._auto_hidden = False
        self._auto_collapsed = False
        self._started = False
        self._shutdown = False
        self._local_api_error = ""
        self.tray: QSystemTrayIcon | None = None
        self.tray_menu: QMenu | None = None
        self._pin_action = None
        self._hotkey = winplatform.GlobalHotkey()
        self._hotkey.activated.connect(self.toggle_visible)
        self._server = UsageServer(self._snapshot)
        application = QApplication.instance()
        if application is not None:
            application.installEventFilter(self)

        flags = Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool
        if bool(config.get("always_on_top", True)):
            flags |= Qt.WindowType.WindowStaysOnTopHint
        self.setWindowFlags(flags)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setWindowTitle("CodeMode")
        self.setWindowIcon(make_icon(64))
        self.setFixedWidth(352)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(6, 6, 6, 6)
        outer.setSpacing(0)
        self.panel = QFrame()
        self.panel.setObjectName("panel")
        self.panel.setFixedWidth(340)
        outer.addWidget(self.panel)

        column = QVBoxLayout(self.panel)
        column.setContentsMargins(12, 10, 12, 9)
        column.setSpacing(7)

        self.title_bar = TitleBar(self)
        column.addWidget(self.title_bar)

        self.cards_host = QWidget()
        self.cards = QVBoxLayout(self.cards_host)
        self.cards.setContentsMargins(0, 0, 0, 0)
        self.cards.setSpacing(7)

        self.scroll = QScrollArea()
        self.scroll.setObjectName("scroll")
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.scroll.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.scroll.setWidget(self.cards_host)
        self.scroll.setMaximumHeight(700 if not fit_screen else 620)
        column.addWidget(self.scroll)

        self.connect_button = QPushButton()
        self.connect_button.setObjectName("connectButton")
        self.connect_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.connect_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.connect_button.clicked.connect(lambda: self.open_connect())
        self.connect_button.hide()
        column.addWidget(self.connect_button)

        footer = QHBoxLayout()
        footer.setContentsMargins(1, 0, 1, 0)
        footer.setSpacing(6)
        self.updated = QLabel("Not refreshed yet")
        self.updated.setObjectName("footer")
        self.count = QLabel()
        self.count.setObjectName("footer")
        self.count.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.ping_button = QPushButton("Ping")
        self.ping_button.setObjectName("pingButton")
        self.ping_button.setToolTip("Ping providers now")
        self.ping_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.ping_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.ping_button.setFixedHeight(18)
        self.ping_button.clicked.connect(lambda: self.refresh())
        self.ping_button.hide()
        footer.addWidget(self.updated)
        footer.addStretch(1)
        footer.addWidget(self.ping_button)
        footer.addWidget(self.count)
        column.addLayout(footer)

        self._age_timer = QTimer(self)
        self._age_timer.setInterval(30_000)
        self._age_timer.timeout.connect(self._update_footer)
        self._age_timer.start()

        self._timer = QTimer(self)
        self._timer.setInterval(self._refresh_minutes(config) * 60_000)
        self._timer.timeout.connect(self.refresh)

        self._fit_timer = QTimer(self)
        self._fit_timer.setSingleShot(True)
        self._fit_timer.setInterval(0)
        self._fit_timer.timeout.connect(self._fit)

        self._collapse_timer = QTimer(self)
        self._collapse_timer.setSingleShot(True)
        self._collapse_timer.setInterval(450)
        self._collapse_timer.timeout.connect(self._auto_collapse)

        self._mascot_timer = QTimer(self)
        self._mascot_timer.setInterval(110)
        self._mascot_timer.timeout.connect(self._tick_mascots)

        self._fullscreen_timer = QTimer(self)
        self._fullscreen_timer.setInterval(1500)
        self._fullscreen_timer.timeout.connect(self._check_fullscreen)

        if self._cache is not None:
            loaded = self._cache.load()
            self._cache_good.update(loaded)
            self._usages.update(loaded)

        self._diagnostics: list[ProviderDiagnostic] = self._scan_diagnostics()
        self._specs, self._spec_by_id = self._prepare_specs(config, self._hidden_ids())
        self._build_cards()

        self.adjustSize()
        geometry = self.settings.value("geometry")
        if geometry:
            self.restoreGeometry(geometry)
        else:
            self._place_bottom_right()
        self._clamp_to_screen()

        collapsed = str(self.settings.value("collapsed", "0")).lower() in ("1", "true")
        self._set_collapsed(collapsed, save=False)
        self._apply_compact()
        self._apply_transparency()
        self._update_footer()
        self._update_refresh_button()

    # -- construction ---------------------------------------------------

    @staticmethod
    def _refresh_minutes(config: dict) -> int:
        try:
            return max(1, min(1440, int(config.get("refresh_minutes", 5))))
        except (TypeError, ValueError):
            return 5

    def _scan_diagnostics(self) -> list[ProviderDiagnostic]:
        """Local credential check; no network and no quota is used."""
        try:
            return diagnose_config(self.config)
        except Exception:  # a broken config must not take the widget down
            return []

    def _hidden_ids(self) -> set[str]:
        return hidden_provider_ids(self._diagnostics)

    @staticmethod
    def _prepare_specs(
        config: dict,
        hidden: set[str] | None = None,
    ) -> tuple[list[dict], dict[str, dict]]:
        """Enabled providers to show, plus every entry for context menus."""
        used: set[str] = set()
        specs: list[dict] = []
        by_id: dict[str, dict] = {}
        hidden_ids = set(hidden or ())
        for index, raw in enumerate(config.get("providers") or []):
            if not isinstance(raw, dict) or not raw.get("type"):
                continue
            spec = dict(raw)
            spec["id"] = make_id(spec, index, used)
            spec["label"] = provider_label(spec)
            by_id[spec["id"]] = spec
            if spec.get("enabled", True) and spec["id"] not in hidden_ids:
                specs.append(spec)
        return specs, by_id

    def _build_cards(self) -> None:
        while self.cards.count():
            item = self.cards.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.hide()
                widget.setParent(None)
                widget.deleteLater()

        self._cards = {}
        for spec in self._specs:
            card = ProviderCard(
                spec["id"],
                spec["label"],
                options_for(self.config, spec),
                mascot_style=self.options.get("mascots", "off"),
                kind=str(spec.get("type") or ""),
                animate_bars=self._fit_screen,
            )
            card.context_requested.connect(self._open_card_menu)
            self.cards.addWidget(card)
            self._cards[spec["id"]] = card
            with self._lock:
                usage = self._usages.get(spec["id"])
            if usage is not None:
                card.set_usage(
                    usage,
                    self._runways.get(spec["id"], {}) if not usage.from_cache else {},
                )
            elif not self.options.get("auto_refresh"):
                card.set_idle()
        if not self._specs:
            if self._hidden_ids():
                empty = QLabel("No providers connected yet.\nOpen Connect to sign one in.")
            else:
                empty = QLabel("No providers enabled.\nOpen providers.json to add one.")
            empty.setObjectName("muted")
            empty.setWordWrap(True)
            self.cards.addWidget(empty)
        self.cards.addStretch(1)
        self._apply_compact()
        self._update_footer()
        self._update_refresh_button()
        self._update_connect_button()
        self._schedule_fit()

    def _update_connect_button(self) -> None:
        hidden = len(self._hidden_ids())
        self.connect_button.setVisible(bool(hidden))
        if not hidden:
            return
        label = "provider" if hidden == 1 else "providers"
        self.connect_button.setText(f"Connect {hidden} more {label}…")
        self.connect_button.setToolTip(
            "Sign in to the providers that are not set up on this computer."
        )

    # -- layout ---------------------------------------------------------

    def _place_bottom_right(self) -> None:
        screen = self.screen() or QApplication.primaryScreen()
        if screen is None:
            return
        area = screen.availableGeometry()
        self.move(
            max(area.left(), area.right() - self.width() - 18),
            max(area.top(), area.bottom() - self.height() - 18),
        )

    def _clamp_to_screen(self) -> None:
        if not self._fit_screen:
            return
        screen = self.screen() or QApplication.primaryScreen()
        if screen is None:
            return
        area = screen.availableGeometry()
        frame = self.frameGeometry()
        x = min(max(frame.x(), area.left()), max(area.left(), area.right() - frame.width()))
        y = min(max(frame.y(), area.top()), max(area.top(), area.bottom() - frame.height()))
        if (x, y) != (frame.x(), frame.y()):
            self.move(x, y)

    def _fit(self) -> None:
        if self._shutdown:
            return
        self.cards.activate()
        if not self.scroll.isHidden():
            cap = 760
            if self._fit_screen:
                screen = self.screen() or QApplication.primaryScreen()
                if screen is not None:
                    cap = max(240, min(660, screen.availableGeometry().height() - 260))
            content = self.cards.sizeHint().height()
            self.scroll.setFixedHeight(max(48, min(content, cap)))
        self.cards_host.adjustSize()
        self.panel.layout().activate()
        self.adjustSize()
        self._clamp_to_screen()

    def _schedule_fit(self) -> None:
        if not self._shutdown:
            self._fit_timer.start()

    def _set_collapsed(self, collapsed: bool, *, save: bool = True) -> None:
        self.scroll.setVisible(not collapsed)
        self.title_bar.collapse_button.setText("▸" if collapsed else "▾")
        self.title_bar.collapse_button.setToolTip("Expand" if collapsed else "Collapse")
        if save:
            # An explicit choice wins over the pointer-leave behaviour.
            self._auto_collapsed = False
            self.settings.setValue("collapsed", "1" if collapsed else "0")
        self._fit()

    def toggle_collapsed(self) -> None:
        self._set_collapsed(self.scroll.isVisible())

    # -- compact / hover -------------------------------------------------

    def _compact_for(self, spec: dict) -> bool:
        options = options_for(self.config, spec)
        if not options.get("compact"):
            return False
        if options.get("expand_on_hover") and self._hovered:
            return False
        return True

    def _apply_compact(self) -> None:
        for spec in self._specs:
            card = self._cards.get(spec["id"])
            if card is not None:
                card.set_compact(self._compact_for(spec))
        self._schedule_fit()

    def _apply_transparency(self) -> None:
        self.setStyleSheet(
            theme.translucent_stylesheet() if self.options.get("transparent") else ""
        )

    def _apply_mascots(self) -> None:
        style = str(self.options.get("mascots") or "off")
        for card in self._cards.values():
            card.set_mascot_style(style)
        self._sync_mascot_timer()

    def _sync_mascot_timer(self) -> None:
        active = (
            str(self.options.get("mascots") or "off") != "off"
            and self.isVisible()
            and not self._shutdown
        )
        if active:
            if not self._mascot_timer.isActive():
                self._mascot_timer.start()
        else:
            self._mascot_timer.stop()

    def _tick_mascots(self) -> None:
        for card in self._cards.values():
            card.mascot.tick()

    def showEvent(self, event) -> None:  # noqa: N802 (Qt API)
        super().showEvent(event)
        if self._auto_collapsed:
            # Summoning the widget (tray, hotkey) opens it again.
            self._auto_collapsed = False
            self._set_collapsed(False, save=False)
        self._sync_mascot_timer()

    def hideEvent(self, event) -> None:  # noqa: N802 (Qt API)
        super().hideEvent(event)
        self._collapse_timer.stop()
        self._mascot_timer.stop()

    def _hover_expand_enabled(self) -> bool:
        return any(
            options_for(self.config, spec).get("compact")
            and options_for(self.config, spec).get("expand_on_hover")
            for spec in self._specs
        )

    def _hover_tracking_enabled(self) -> bool:
        return self._hover_expand_enabled() or bool(self.options.get("collapse_on_leave"))

    def _auto_collapse_enabled(self) -> bool:
        return bool(self.options.get("collapse_on_leave")) and not self._shutdown

    def eventFilter(self, obj, event) -> bool:  # noqa: N802 (Qt API)
        if (
            event.type() in (QEvent.Type.Enter, QEvent.Type.Leave)
            and isinstance(obj, QWidget)
            and obj.window() is self
            and self._hover_tracking_enabled()
        ):
            inside = cursor_inside(self)
            if event.type() == QEvent.Type.Enter and inside:
                self._collapse_timer.stop()
                if self._auto_collapsed:
                    self._auto_collapsed = False
                    self._set_collapsed(False, save=False)
                if not self._hovered and self._hover_expand_enabled():
                    self._hovered = True
                    self._apply_compact()
            elif event.type() == QEvent.Type.Leave and not inside:
                if self._hovered:
                    self._hovered = False
                    self._apply_compact()
                self._schedule_auto_collapse()
        return super().eventFilter(obj, event)

    def _schedule_auto_collapse(self) -> None:
        """Start a short grace period before collapsing a left-behind widget."""
        if not self._auto_collapse_enabled() or not self.isVisible():
            return
        if not self.scroll.isVisible():
            return
        if QApplication.activePopupWidget() is not None:
            return
        if QApplication.activeModalWidget() is not None:
            return
        self._collapse_timer.start()

    def _auto_collapse(self) -> None:
        if not self._auto_collapse_enabled() or not self.isVisible():
            return
        if not self.scroll.isVisible() or cursor_inside(self):
            return
        if QApplication.activePopupWidget() is not None:
            return
        if QApplication.activeModalWidget() is not None:
            return
        self._auto_collapsed = True
        self._hovered = False
        self._apply_compact()
        self._set_collapsed(True, save=False)

    def _apply_collapse_setting(self) -> None:
        if self.options.get("collapse_on_leave"):
            return
        self._collapse_timer.stop()
        if self._auto_collapsed:
            self._auto_collapsed = False
            self._set_collapsed(False, save=False)

    # -- data -----------------------------------------------------------

    def refresh(self, ids=None) -> None:
        if self._shutdown or not self._specs:
            return
        wanted = None if ids is None else set(ids)
        specs = [
            spec
            for spec in self._specs
            if (wanted is None or spec["id"] in wanted) and spec["id"] not in self._busy
        ]
        if not specs:
            return
        selected = {spec["id"] for spec in specs}
        self._busy |= selected
        for provider_id in selected:
            card = self._cards.get(provider_id)
            if card is not None:
                card.set_busy(True)
            with self._lock:
                has_usage = provider_id in self._usages
            if not has_usage and card is not None:
                card.set_loading()
        self._update_refresh_button()

        thread = RefreshThread(specs, self)
        self._threads[id(thread)] = thread
        self._thread_specs[id(thread)] = selected
        thread.result.connect(self._on_result)
        thread.finished.connect(lambda thread=thread: self._thread_done(thread))
        thread.start()

    def _on_result(self, usage: ProviderUsage) -> None:
        if self._shutdown:
            return
        runways: dict[str, QuotaRunway] = {}
        if not usage.error and usage.windows and not usage.from_cache:
            usage.captured_at = usage.captured_at or datetime.now(timezone.utc)
            runways = self._history.record(usage)
            self._runways[usage.provider_id] = runways
        else:
            self._runways.pop(usage.provider_id, None)
        with self._lock:
            self._usages[usage.provider_id] = usage
        card = self._cards.get(usage.provider_id)
        if card is not None:
            card.set_usage(usage, runways)
        if not usage.error and usage.windows:
            self._cache_good[usage.provider_id] = usage
            self._maybe_alert(usage)
            self._maybe_runway_alert(usage, runways)
        self._update_tray()

    def _thread_done(self, thread: RefreshThread) -> None:
        if self._shutdown:
            return
        selected = self._thread_specs.pop(id(thread), set())
        self._threads.pop(id(thread), None)
        self._busy -= selected
        for provider_id in selected:
            card = self._cards.get(provider_id)
            if card is not None:
                card.set_busy(False)
        thread.deleteLater()
        self._save_cache()
        self._save_history()
        self._update_refresh_button()
        if not self._busy:
            self._last_refresh = datetime.now(timezone.utc)
            self._update_footer()
            self._schedule_fit()

    def _update_refresh_button(self) -> None:
        busy = bool(self._busy)
        manual = not self.options.get("auto_refresh")
        self.title_bar.refresh_button.setEnabled(not busy)
        self.title_bar.refresh_button.setToolTip(
            "Pinging…" if busy else ("Ping providers now" if manual else "Refresh now")
        )
        self._update_ping_button()

    def _update_ping_button(self) -> None:
        manual = not self.options.get("auto_refresh")
        self.ping_button.setVisible(manual)
        self.ping_button.setEnabled(manual and not self._busy)

    def _apply_auto_refresh(self) -> None:
        if self._started and self.options.get("auto_refresh"):
            if not self._timer.isActive():
                self._timer.start()
        else:
            self._timer.stop()
        self._update_ping_button()

    def _save_cache(self) -> None:
        if self._cache is None or not self.options.get("cache"):
            return
        self._cache.save(dict(self._cache_good))

    def _save_history(self) -> None:
        if self.options.get("cache"):
            self._history.save()

    def apply_usages(self, usages: list[ProviderUsage], at: datetime | None = None) -> None:
        for usage in usages:
            with self._lock:
                self._usages[usage.provider_id] = usage
            self._runways.pop(usage.provider_id, None)
            card = self._cards.get(usage.provider_id)
            if card is not None:
                card.set_usage(usage)
        self._last_refresh = at or datetime.now(timezone.utc)
        self._update_footer()
        self._update_tray()
        self._schedule_fit()

    def _snapshot(self) -> dict:
        with self._lock:
            usages = [
                self._usages[spec["id"]]
                for spec in self._specs
                if spec["id"] in self._usages
            ]
        return snapshot_payload(usages)

    def _update_footer(self) -> None:
        if self._last_refresh is None:
            text = "Ping to check" if not self.options.get("auto_refresh") else "Not refreshed yet"
        else:
            seconds = max(0, int((datetime.now(timezone.utc) - self._last_refresh).total_seconds()))
            if seconds < 45:
                text = "Updated just now"
            elif seconds < 3600:
                text = f"Updated {seconds // 60}m ago"
            else:
                text = f"Updated {seconds // 3600}h ago"
        self.updated.setText(text)
        total = len(self._specs)
        self.count.setText(f"{total} provider" + ("" if total == 1 else "s"))

    # -- alerts / tray --------------------------------------------------

    def _load_alerts(self) -> set[str]:
        stored = self.settings.value("alerted", [])
        if isinstance(stored, str):
            stored = [stored]
        if not isinstance(stored, (list, tuple)):
            return set()
        return {str(value) for value in stored if value}

    def _persist_alerts(self) -> None:
        self.settings.setValue("alerted", list(self._alerted)[-80:])

    def _maybe_alert(self, usage: ProviderUsage) -> None:
        if not self.options.get("alerts"):
            return
        thresholds = self.options.get("alert_thresholds") or [90, 100]
        best: tuple[float, int, UsageWindow] | None = None
        for window in usage.windows:
            percent = window.used_percent()
            level = highest_threshold(percent, thresholds)
            if level is None:
                continue
            if best is None or percent > best[0]:
                best = (percent, level, window)
        if best is None:
            return
        percent, level, window = best
        if window.resets_at is not None:
            reset = window.resets_at.astimezone(timezone.utc).isoformat()
        else:
            reset = datetime.now(timezone.utc).date().isoformat()
        key = f"{usage.provider_id}|{window.label}|{reset}|{level}"
        if key in self._alerted:
            return
        self._alerted.add(key)
        self._persist_alerts()
        self._notify(f"{usage.label}: {window.label}", f"{percent:.0f}% used — {level}% alert")

    def _maybe_runway_alert(
        self,
        usage: ProviderUsage,
        runways: dict[str, QuotaRunway],
    ) -> None:
        if not self.options.get("alerts") or not self.options.get("runway", True):
            return
        warnings = []
        for window in usage.windows:
            forecast = runways.get(window.label)
            if forecast is None or not forecast.before_reset or window.resets_at is None:
                continue
            eta = forecast.eta_seconds
            warnings.append((eta if eta is not None else float("inf"), window, forecast))
        if not warnings:
            return
        _, window, forecast = min(warnings, key=lambda item: item[0])
        reset = window.resets_at.astimezone(timezone.utc).isoformat()
        key = f"{usage.provider_id}|{reset}|runway"
        if key in self._alerted:
            return
        self._alerted.add(key)
        self._persist_alerts()
        self._notify(f"{usage.label}: {window.label}", forecast.summary())

    def _notify(self, title: str, body: str) -> None:
        if self.tray is not None and self.tray.isVisible():
            self.tray.showMessage(
                title,
                body,
                QSystemTrayIcon.MessageIcon.Warning,
                8000,
            )

    def _update_tray(self) -> None:
        if self.tray is None:
            return
        lines = ["CodeMode"]
        worst: float | None = None
        for spec in self._specs:
            with self._lock:
                usage = self._usages.get(spec["id"])
            if usage is None:
                continue
            if usage.error:
                lines.append(f"{usage.label}: !")
                continue
            value = worst_percent(usage)
            if value is not None:
                worst = value if worst is None else max(worst, value)
                suffix = " (cached)" if usage.from_cache else ""
                lines.append(f"{usage.label}: {value:.0f}%{suffix}")
        if self.options.get("tray_badge"):
            self.tray.setIcon(make_badge_icon(worst))
        else:
            self.tray.setIcon(make_icon(64))
        if self.options.get("tray_tooltip"):
            self.tray.setToolTip("\n".join(lines)[:500])
        else:
            self.tray.setToolTip("CodeMode")

    # -- runtime options ------------------------------------------------

    def _apply_hotkey(self, *, force: bool = False) -> str:
        if not self.options.get("hotkey") or not winplatform.WINDOWS:
            self._hotkey.unregister()
            return ""
        if self._hotkey.registered and not force:
            return ""
        if self._hotkey.register(self):
            return ""
        return f"Global hotkey {winplatform.HOTKEY_SEQUENCE} is unavailable (already in use)."

    def _apply_local_api(self) -> str:
        port = int(self.options.get("local_api_port") or 8787)
        if not self.options.get("local_api"):
            self._server.stop()
            self._local_api_error = ""
            return ""
        if self._server.running and self._server.port == port:
            return ""
        self._server.stop()
        try:
            self._server.start(port)
        except OSError as exc:
            self._local_api_error = f"Local API could not bind 127.0.0.1:{port}: {exc}"
            return self._local_api_error
        self._local_api_error = ""
        return ""

    def _apply_fullscreen(self) -> None:
        if self.options.get("hide_on_fullscreen") and winplatform.WINDOWS:
            if not self._fullscreen_timer.isActive():
                self._fullscreen_timer.start()
        else:
            self._fullscreen_timer.stop()
            if self._auto_hidden:
                self._auto_hidden = False
                self.show()

    def _check_fullscreen(self) -> None:
        if self._shutdown or not winplatform.WINDOWS:
            return
        try:
            active = winplatform.fullscreen_active(int(self.winId()))
        except Exception:
            return
        if active and self.isVisible():
            self._auto_hidden = True
            self.hide()
        elif not active and self._auto_hidden:
            self._auto_hidden = False
            self.show()

    def _apply_on_top(self, enabled: bool) -> None:
        current = bool(self.windowFlags() & Qt.WindowType.WindowStaysOnTopHint)
        if current != enabled:
            was_visible = self.isVisible()
            self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, enabled)
            if was_visible:
                self.show()
        if self._pin_action is not None:
            self._pin_action.blockSignals(True)
            self._pin_action.setChecked(enabled)
            self._pin_action.blockSignals(False)

    def set_always_on_top(self, enabled: bool, *, persist: bool = False) -> None:
        self._apply_on_top(enabled)
        if not persist:
            return
        try:
            update_config_file(self.config_file, {"always_on_top": enabled})
            self.config["always_on_top"] = enabled
        except ConfigError as exc:
            self._notify("CodeMode", str(exc))

    # -- settings -------------------------------------------------------

    def open_settings(self) -> None:
        from .settings_dialog import SettingsDialog

        dialog = SettingsDialog(
            self.options,
            self._refresh_minutes(self.config),
            bool(self.windowFlags() & Qt.WindowType.WindowStaysOnTopHint),
            self._save_settings,
            self,
            on_diagnose=self._credential_report,
            on_connect=self.open_connect,
        )
        dialog.exec()

    def open_connect(self, parent=None) -> None:
        """Show every configured provider and what each one still needs."""
        from .connect_dialog import ConnectDialog

        dialog = ConnectDialog(self._diagnostics, self._recheck_providers, parent or self)
        dialog.exec()

    def _recheck_providers(self) -> list[ProviderDiagnostic]:
        self._diagnostics = self._scan_diagnostics()
        self._specs, self._spec_by_id = self._prepare_specs(self.config, self._hidden_ids())
        self._build_cards()
        return self._diagnostics

    def _credential_report(self) -> str:
        from .diagnostics import diagnose_config, format_diagnostics

        return format_diagnostics(diagnose_config(self.config))

    def _save_settings(self, values: dict) -> str:
        options = normalise_options(values.get("options"))
        update_config_file(
            self.config_file,
            {
                "options": options,
                "refresh_minutes": values.get("refresh_minutes", 5),
                "always_on_top": bool(values.get("always_on_top", True)),
            },
        )
        config = load_config(str(self.config_file))
        warnings = self.apply_config(config)

        if winplatform.autostart_supported():
            desired = bool(options.get("start_with_windows"))
            try:
                if desired != winplatform.autostart_enabled():
                    winplatform.set_autostart(desired)
            except Exception as exc:
                warnings = (warnings + "\n" if warnings else "") + f"Start with Windows: {exc}"
        return warnings

    def apply_config(self, config: dict) -> str:
        if self._shutdown:
            return ""
        self.config = config
        self.options = options_for(config)
        self._timer.setInterval(self._refresh_minutes(config) * 60_000)
        self._apply_on_top(bool(config.get("always_on_top", True)))

        self._diagnostics = self._scan_diagnostics()
        specs, by_id = self._prepare_specs(config, self._hidden_ids())
        self._specs, self._spec_by_id = specs, by_id
        current = {spec["id"] for spec in specs}
        with self._lock:
            self._usages = {pid: usage for pid, usage in self._usages.items() if pid in current}
            self._cache_good = {pid: usage for pid, usage in self._cache_good.items() if pid in current}
            self._runways = {pid: value for pid, value in self._runways.items() if pid in current}

        if self.options.get("cache"):
            if self._cache is None:
                self._cache = UsageCache()
            if self._history.path is None:
                self._history = UsageHistory()
            self._save_cache()
        else:
            self._cache = None
            self._history = UsageHistory(persist=False)

        self._build_cards()
        self._apply_mascots()
        self._apply_transparency()
        self._apply_collapse_setting()
        self._apply_auto_refresh()
        self._update_tray()

        warnings: list[str] = []
        if self._started:
            hotkey_warning = self._apply_hotkey()
            if hotkey_warning:
                warnings.append(hotkey_warning)
            api_warning = self._apply_local_api()
            if api_warning:
                warnings.append(api_warning)
            self._apply_fullscreen()
            if self.options.get("auto_refresh"):
                self.refresh()
        return "\n".join(warnings)

    # -- window behaviour ----------------------------------------------

    def start(self) -> None:
        if self._started or self._shutdown:
            return
        self._started = True
        self._apply_fullscreen()
        warnings = [
            warning
            for warning in (self._apply_hotkey(force=True), self._apply_local_api())
            if warning
        ]
        if warnings:
            self._notify("CodeMode", "\n".join(warnings))
        self._apply_mascots()
        self._apply_auto_refresh()
        self._update_tray()
        if self.options.get("auto_refresh"):
            self.refresh()

    def shutdown(self) -> None:
        if self._shutdown:
            return
        self._shutdown = True
        self.settings.setValue("geometry", self.saveGeometry())
        self._hovered = False
        application = QApplication.instance()
        if application is not None:
            application.removeEventFilter(self)
        self._timer.stop()
        self._age_timer.stop()
        self._fit_timer.stop()
        self._collapse_timer.stop()
        self._mascot_timer.stop()
        self._fullscreen_timer.stop()
        self._hotkey.unregister()
        self._server.stop()
        self._save_cache()
        self._save_history()
        deadline = time.monotonic() + 2.5
        for thread in list(self._threads.values()):
            try:
                remaining = max(0, int((deadline - time.monotonic()) * 1000))
                if thread.isRunning():
                    thread.wait(remaining)
            except RuntimeError:
                pass
        self._threads.clear()
        self._thread_specs.clear()

    def close_clicked(self) -> None:
        if self.tray is not None and self.tray.isVisible():
            self.hide()
        else:
            self.shutdown()
            QApplication.quit()

    def toggle_visible(self) -> None:
        if self.isVisible():
            self._auto_hidden = False
            self.hide()
        else:
            self._auto_hidden = False
            self.show()
            self.raise_()
            self.activateWindow()

    def open_config(self) -> None:
        path = Path(self.config_file)
        if not path.exists():
            try:
                path.write_text('{\n  "providers": []\n}\n', encoding="utf-8")
            except OSError:
                pass
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))

    # -- card context menu ---------------------------------------------

    def _open_card_menu(self, provider_id: str) -> None:
        spec = self._spec_by_id.get(provider_id, {})
        menu = QMenu(self)

        refresh_action = menu.addAction("Ping this provider")
        refresh_action.setEnabled(provider_id not in self._busy)
        refresh_action.triggered.connect(lambda: self.refresh([provider_id]))

        copy_action = menu.addAction("Copy usage")
        copy_action.setEnabled(provider_id in self._usages)
        copy_action.triggered.connect(lambda: self._copy_usage(provider_id))

        url = str(spec.get("dashboard_url") or DASHBOARD_URLS.get(spec.get("type", ""), ""))
        if url:
            open_action = menu.addAction("Open usage page")
            open_action.triggered.connect(lambda: QDesktopServices.openUrl(QUrl(url)))

        menu.exec(QCursor.pos())

    def _copy_usage(self, provider_id: str) -> None:
        with self._lock:
            usage = self._usages.get(provider_id)
        if usage is None:
            return
        spec = self._spec_by_id.get(provider_id, {})
        remaining = bool(options_for(self.config, spec).get("show_remaining"))
        QApplication.clipboard().setText(usage_text(usage, remaining=remaining))

    # -- tray -----------------------------------------------------------

    def setup_tray(self) -> None:
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return
        self.tray = QSystemTrayIcon(make_icon(64), self)
        self.tray.setToolTip("CodeMode")

        menu = QMenu(self)
        show_action = menu.addAction("Show / hide")
        show_action.triggered.connect(lambda: self.toggle_visible())
        refresh_action = menu.addAction("Refresh now")
        refresh_action.triggered.connect(lambda: self.refresh())
        settings_action = menu.addAction("Settings…")
        settings_action.triggered.connect(lambda: self.open_settings())
        pin_action = menu.addAction("Always on top")
        pin_action.setCheckable(True)
        pin_action.setChecked(bool(self.windowFlags() & Qt.WindowType.WindowStaysOnTopHint))
        pin_action.toggled.connect(lambda checked: self.set_always_on_top(checked, persist=True))
        self._pin_action = pin_action
        menu.addSeparator()
        providers_action = menu.addAction("Connect your providers…")
        providers_action.triggered.connect(lambda: self.open_connect())
        config_action = menu.addAction("Open providers.json")
        config_action.triggered.connect(lambda: self.open_config())
        quit_action = menu.addAction("Quit")
        quit_action.triggered.connect(lambda: QApplication.quit())

        self.tray_menu = menu
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(self._tray_activated)
        self.tray.show()
        self._update_tray()

    def _tray_activated(self, reason) -> None:
        if reason in (
            QSystemTrayIcon.ActivationReason.Trigger,
            QSystemTrayIcon.ActivationReason.DoubleClick,
        ):
            self.toggle_visible()

    def closeEvent(self, event) -> None:  # noqa: N802
        self.settings.setValue("geometry", self.saveGeometry())
        if self.tray is not None and self.tray.isVisible():
            event.ignore()
            self.hide()
        else:
            self.shutdown()
            event.accept()
            QApplication.quit()
