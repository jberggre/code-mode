"""Tiny provider mascots that sleep between pings and work during refreshes.

Claude's mascot is Anthropic's official Clawd pixel art, used from the frames
published with Claude Code. Freebuff's Buffy is drawn from Freebuff's official
character design (green capsule, white headband, gloves and flame). The other
providers do not publish a usable mascot, so their characters are original and
drawn on the same 30x20 pixel grid. GitHub explicitly retired Copilot's old
mascot head in 2026 and asks that existing imagery not be reused, so Copilot
gets an original character instead.

Clawd is copyright Anthropic. Buffy is copyright Freebuff/Codebuff. This is an
unofficial widget and is not endorsed by either company.
"""

from __future__ import annotations

import hashlib
import math
import time
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QWidget

from .options import MASCOT_LABELS, MASCOT_STYLES  # noqa: F401 (public re-export)

ASSET_ROOT = Path(__file__).resolve().parent.parent / "assets" / "mascots"
CLAWD_SHEET = ASSET_ROOT / "clawd" / "clawd-sheet.png"
CLAWD_FRAME_WIDTH = 24
CLAWD_FRAME_HEIGHT = 16
CLAWD_SLEEP_FRAME = 4
CLAWD_ADJUST_FRAME = 3
CLAWD_RUN_FRAMES = 3

CLI_SHAPE_BY_PROVIDER = {
    "freebuff": "buffy",
    "copilot": "rocket",
    "claude": "clawd",
    "antigravity": "astronaut",
    "codex": "terminal",
    "cursor": "pointer",
}
CLI_PAINTED_SHAPES = frozenset(CLI_SHAPE_BY_PROVIDER.values())
FALLBACK_BODY = "#8b949e"
FALLBACK_INK = "#0d1117"

CREATURES = ("cat", "bunny", "ghost", "blob", "frog", "star")
PALETTES = (
    ("#f0a020", "#2b1a00"),
    ("#58a6ff", "#061a2e"),
    ("#a371f7", "#211235"),
    ("#3fb950", "#07130a"),
    ("#db61a2", "#2d0c1d"),
    ("#e3b341", "#2b2100"),
)

_CLAWD_FRAMES: list[QPixmap] | None = None


def normalise_mascot_style(value) -> str:
    if isinstance(value, bool):
        return "cli" if value else "off"
    text = str(value or "").strip().lower()
    if text in ("off", "none", "no", "false", "0"):
        return "off"
    if text in ("random", "critters", "animals", "cute"):
        return "random"
    if text in ("cli", "mascots", "on", "true", "yes", "1"):
        return "cli"
    return "cli"


def _random_look(provider_id: str) -> tuple[str, str, str]:
    digest = hashlib.sha256(provider_id.encode("utf-8")).digest()
    shape = CREATURES[digest[0] % len(CREATURES)]
    body, ink = PALETTES[digest[1] % len(PALETTES)]
    return shape, body, ink


def clawd_frames() -> list[QPixmap]:
    """Load the six official Clawd frames (24x16) from the bundled sheet.

    Lazy because QPixmap needs a QGuiApplication; the sheet is six frames:
    idle, blink, two pointing frames and two closed-eye frames. The closed-eye
    frame is used for sleeping.
    """

    global _CLAWD_FRAMES
    if _CLAWD_FRAMES is not None:
        return _CLAWD_FRAMES
    sheet = QPixmap(str(CLAWD_SHEET))
    if sheet.isNull() or sheet.height() < CLAWD_FRAME_HEIGHT:
        _CLAWD_FRAMES = []
        return _CLAWD_FRAMES
    count = max(1, sheet.width() // CLAWD_FRAME_WIDTH)
    _CLAWD_FRAMES = [
        sheet.copy(index * CLAWD_FRAME_WIDTH, 0, CLAWD_FRAME_WIDTH, CLAWD_FRAME_HEIGHT)
        for index in range(count)
    ]
    return _CLAWD_FRAMES


class MascotWidget(QWidget):
    """A 30x20 pixel creature: sleeping, running, or adjusting a bar."""

    def __init__(
        self,
        style: str = "off",
        provider_id: str = "",
        kind: str = "",
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self.setFixedSize(30, 20)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self.setAutoFillBackground(False)
        self._provider_id = provider_id
        self._kind = kind
        self._style = "off"
        self._shape = "blob"
        self._body = "#8b949e"
        self._ink = "#0d1117"
        self._phase = 0.0
        self._state = "sleeping"
        self._until = 0.0
        self.set_style(style)

    @property
    def state(self) -> str:
        return self._state

    def set_style(self, style: str) -> None:
        self._style = normalise_mascot_style(style)
        if self._style == "cli":
            self._shape = CLI_SHAPE_BY_PROVIDER.get(
                self._kind, CLI_SHAPE_BY_PROVIDER.get(self._provider_id, "blob")
            )
            self._body, self._ink = FALLBACK_BODY, FALLBACK_INK
        elif self._style == "random":
            self._shape, self._body, self._ink = _random_look(self._provider_id)
        self._state = "sleeping"
        self.setVisible(self._style != "off")
        self.update()

    def set_busy(self, busy: bool) -> None:
        if self._style == "off":
            return
        if busy:
            self._state = "running"
        elif self._state != "adjusting":
            self._state = "sleeping"
        self.update()

    def adjust(self) -> None:
        if self._style == "off":
            return
        self._state = "adjusting"
        self._until = time.monotonic() + 1.2
        self.update()

    def tick(self) -> None:
        if self._style == "off":
            return
        self._phase += 0.18
        if self._state == "adjusting" and time.monotonic() >= self._until:
            self._state = "sleeping"
        self.update()

    # -- painting -------------------------------------------------------

    def paintEvent(self, event) -> None:  # noqa: N802 (Qt API)
        if self._style == "off":
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        painter.setPen(Qt.PenStyle.NoPen)

        sleeping = self._state == "sleeping"
        running = self._state == "running"
        adjusting = self._state == "adjusting"
        bob = xoff = 0.0
        if running:
            bob = -abs(math.sin(self._phase * 2.2)) * 1.4
            xoff = math.sin(self._phase * 1.4) * 2.2
        elif sleeping:
            bob = math.sin(self._phase * 0.65) * 0.35

        if self._style == "cli" and self._shape in CLI_PAINTED_SHAPES:
            getattr(self, f"_paint_{self._shape}")(
                painter, sleeping, running, adjusting, bob, xoff
            )
        else:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            self._paint_generic(painter, sleeping, running, adjusting, bob, xoff)

        if sleeping:
            self._draw_zzz(painter)
        elif running:
            self._draw_motion(painter)
        if adjusting:
            self._draw_chalk(painter)
        painter.end()

    # -- official mascots ----------------------------------------------

    def _paint_clawd(
        self, painter: QPainter, sleeping: bool, running: bool, adjusting: bool, bob: float, xoff: float
    ) -> None:
        frames = clawd_frames()
        if not frames:
            self._paint_fallback_clawd(painter, sleeping, bob)
            return
        if sleeping:
            index = CLAWD_SLEEP_FRAME
        elif adjusting:
            index = CLAWD_ADJUST_FRAME
        elif running:
            index = int(self._phase * 1.2) % min(CLAWD_RUN_FRAMES, len(frames))
        else:
            index = 0
        if index >= len(frames):
            self._paint_fallback_clawd(painter, sleeping, bob)
            return
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, False)
        painter.drawPixmap(
            3 + int(round(xoff * 0.6)), 3 + int(round(bob)), frames[index]
        )

    def _paint_fallback_clawd(
        self, painter: QPainter, sleeping: bool, bob: float
    ) -> None:
        """Small orange fallback if the official sheet is ever missing."""
        r = int(round(bob))
        self._rect(painter, 9, 6 + r, 12, 9, "#d97757")
        self._rect(painter, 6, 8 + r, 18, 5, "#d97757")
        self._rect(painter, 9, 15 + r, 3, 4, "#d97757")
        self._rect(painter, 13, 15 + r, 3, 4, "#d97757")
        self._rect(painter, 17, 15 + r, 3, 4, "#d97757")
        eye_y = 10 + r
        if sleeping:
            self._rect(painter, 11, eye_y, 3, 1, "#1a0d08")
            self._rect(painter, 17, eye_y, 3, 1, "#1a0d08")
        else:
            self._rect(painter, 11, eye_y - 1, 2, 3, "#1a0d08")
            self._rect(painter, 17, eye_y - 1, 2, 3, "#1a0d08")

    def _paint_buffy(
        self, painter: QPainter, sleeping: bool, running: bool, adjusting: bool, bob: float, xoff: float
    ) -> None:
        """Buffy, Freebuff's official green headband character, at 1x pixel scale."""
        body = "#a9bd9b"
        body_light = "#b9cbaa"
        body_shade = "#91a884"
        band = "#e9ede6"
        band_shade = "#d4dbd0"
        glove = "#edf1e9"
        ink = "#20241f"
        cheek = "#df8a9e"
        flame_outer = "#ef5335"
        flame_mid = "#f39c34"
        flame_inner = "#ffd05a"
        left, top = int(round(xoff)), int(round(bob))
        stride = 1 if running and math.sin(self._phase * 2.2) > 0 else 0

        if sleeping:
            self._rect(painter, 15 + left, 5 + top, 2, 1, "#7f8b78")
        else:
            flicker = int(round(math.sin(self._phase * 3.1)))
            fx, fy = 14 + left, 1 + top + (flicker > 0)
            self._rect(painter, fx + 1, fy + 3, 4, 3, flame_outer)
            self._rect(painter, fx, fy + 2, 1, 3, flame_outer)
            self._rect(painter, fx + 4, fy + 1, 1, 4, flame_outer)
            self._rect(painter, fx + 1, fy + 2, 3, 4, flame_mid)
            self._rect(painter, fx + 2, fy + 1, 1, 4, flame_mid)
            self._rect(painter, fx + 2, fy + 3, 2, 2, flame_inner)

        # capsule body and headband
        self._rect(painter, 9 + left, 7 + top, 13, 9, body)
        self._rect(painter, 8 + left, 8 + top, 15, 7, body)
        self._rect(painter, 10 + left, 6 + top, 11, 2, body)
        self._rect(painter, 9 + left, 16 + top, 13, 1, body_shade)
        self._rect(painter, 10 + left, 7 + top, 2, 7, body_light)
        self._rect(painter, 8 + left, 8 + top, 15, 2, band)
        self._rect(painter, 16 + left, 8 + top, 7, 1, band_shade)

        if sleeping:
            self._rect(painter, 11 + left, 12 + top, 3, 1, ink)
            self._rect(painter, 18 + left, 12 + top, 3, 1, ink)
        else:
            self._rect(painter, 11 + left, 11 + top, 2, 3, ink)
            self._rect(painter, 18 + left, 11 + top, 2, 3, ink)
            if adjusting:
                self._rect(painter, 14 + left, 15 + top, 4, 1, ink)
                self._rect(painter, 13 + left, 14 + top, 1, 1, cheek)
                self._rect(painter, 19 + left, 14 + top, 1, 1, cheek)

        # arms, gloves and feet
        arm_swing = 1 if running and stride else 0
        self._rect(painter, 7 + left, 13 + top, 2, 2, body_shade)
        self._rect(painter, 22 + left, 13 + top, 2, 2, body_shade)
        self._rect(painter, 5 + left, 12 + top - arm_swing, 3, 3, glove)
        self._rect(painter, 23 + left, 12 + top + arm_swing, 3, 3, glove)
        self._rect(painter, 10 + left, 17 + top, 4, 2, body_shade)
        self._rect(painter, 17 + left, 17 + top, 4, 2, body_shade)
        self._rect(painter, 10 + left, 18 + top, 4, 1, glove)
        self._rect(painter, 17 + left, 18 + top, 4, 1, glove)

    # -- original mascots, matched to the same pixel grid ----------------

    def _paint_rocket(
        self, painter: QPainter, sleeping: bool, running: bool, adjusting: bool, bob: float, xoff: float
    ) -> None:
        left, top = int(round(xoff)), int(round(bob))
        body = "#8957e5"
        body_light = "#a371f7"
        body_dark = "#6e40c9"
        white = "#eef1f7"
        glass = "#b9e5ff"
        ink = "#0b0616"

        self._rect(painter, 8 + left, 9 + top, 4, 7, body_dark)
        self._rect(painter, 20 + left, 9 + top, 4, 7, body_dark)
        self._rect(painter, 9 + left, 10 + top, 2, 4, body)
        self._rect(painter, 21 + left, 10 + top, 2, 4, body)
        self._rect(painter, 12 + left, 5 + top, 8, 11, body)
        self._rect(painter, 13 + left, 3 + top, 6, 2, body_light)
        self._rect(painter, 14 + left, 2 + top, 4, 1, white)
        self._rect(painter, 13 + left, 6 + top, 1, 8, body_light)
        self._rect(painter, 13 + left, 7 + top, 6, 5, glass)
        self._rect(painter, 13 + left, 7 + top, 6, 1, white)
        if sleeping:
            self._rect(painter, 14 + left, 9 + top, 2, 1, ink)
            self._rect(painter, 17 + left, 9 + top, 2, 1, ink)
        else:
            self._rect(painter, 14 + left, 9 + top, 2, 2, ink)
            self._rect(painter, 17 + left, 9 + top, 2, 2, ink)
            if adjusting:
                self._rect(painter, 15 + left, 12 + top, 2, 1, ink)
        if running:
            flick = int(round(math.sin(self._phase * 3.5)))
            self._rect(painter, 13 + left, 16 + top, 6, 2, "#f39c34")
            self._rect(painter, 14 + left, 18 + top + (flick > 0), 4, 1, "#ffd05a")
        else:
            self._rect(painter, 13 + left, 16 + top, 6, 2, body_dark)

    def _paint_astronaut(
        self, painter: QPainter, sleeping: bool, running: bool, _adjusting: bool, bob: float, xoff: float
    ) -> None:
        left, top = int(round(xoff)), int(round(bob))
        suit = "#dce6f2"
        shade = "#b8c8da"
        white = "#f2f6fb"
        visor = "#1d3b5b"
        cyan = "#58c8ff"

        self._rect(painter, 10 + left, 2 + top, 11, 2, white)
        self._rect(painter, 8 + left, 4 + top, 15, 7, suit)
        self._rect(painter, 9 + left, 11 + top, 13, 2, shade)
        self._rect(painter, 11 + left, 5 + top, 9, 5, visor)
        self._rect(painter, 11 + left, 5 + top, 3, 1, "#315b85")
        self._rect(painter, 18 + left, 8 + top, 2, 1, "#2a5077")
        if sleeping:
            self._rect(painter, 12 + left, 8 + top, 2, 1, cyan)
            self._rect(painter, 17 + left, 8 + top, 2, 1, cyan)
        else:
            self._rect(painter, 12 + left, 7 + top, 2, 2, cyan)
            self._rect(painter, 17 + left, 7 + top, 2, 2, cyan)
        self._rect(painter, 12 + left, 12 + top, 7, 5, suit)
        self._rect(painter, 12 + left, 16 + top, 7, 1, shade)
        swing = 1 if running and math.sin(self._phase * 2.2) > 0 else 0
        self._rect(painter, 8 + left, 12 + top - swing, 4, 2, suit)
        self._rect(painter, 19 + left, 12 + top + swing, 4, 2, suit)
        self._rect(painter, 7 + left, 13 + top - swing, 2, 2, white)
        self._rect(painter, 22 + left, 13 + top + swing, 2, 2, white)
        for offset, color in enumerate(("#4285f4", "#ea4335", "#fbbc04", "#34a853")):
            self._rect(painter, 14 + left + offset, 13 + top, 1, 1, color)
        self._rect(painter, 13 + left, 17 + top, 5, 1, shade)
        self._rect(painter, 11 + left, 18 + top, 3, 1, white)
        self._rect(painter, 17 + left, 18 + top, 3, 1, white)
        if running:
            flick = int(round(math.sin(self._phase * 3.3)))
            self._rect(painter, 14 + left, 18 + top + (flick > 0), 3, 1, cyan)

    def _paint_terminal(
        self, painter: QPainter, sleeping: bool, running: bool, _adjusting: bool, bob: float, xoff: float
    ) -> None:
        left, top = int(round(xoff)), int(round(bob))
        shell = "#3fb950"
        shell_light = "#56d364"
        green = "#7ee787"

        self._rect(painter, 9 + left, 3 + top, 3, 2, shell)
        self._rect(painter, 18 + left, 3 + top, 3, 2, shell)
        self._rect(painter, 7 + left, 5 + top, 16, 12, shell)
        self._rect(painter, 8 + left, 5 + top, 14, 2, shell_light)
        self._rect(painter, 9 + left, 7 + top, 12, 8, "#07130a")
        self._rect(painter, 10 + left, 17 + top, 3, 2, shell)
        self._rect(painter, 17 + left, 17 + top, 3, 2, shell)
        if sleeping:
            self._rect(painter, 12 + left, 10 + top, 2, 1, green)
            self._rect(painter, 17 + left, 10 + top, 2, 1, green)
        else:
            self._rect(painter, 12 + left, 9 + top, 2, 2, green)
            self._rect(painter, 17 + left, 9 + top, 2, 2, green)
            self._rect(painter, 12 + left, 12 + top, 1, 2, green)
            self._rect(painter, 13 + left, 13 + top, 2, 1, green)
            self._rect(painter, 16 + left, 13 + top, 3, 1, green)

    def _paint_pointer(
        self, painter: QPainter, sleeping: bool, running: bool, _adjusting: bool, bob: float, xoff: float
    ) -> None:
        left, top = int(round(xoff)), int(round(bob))
        body = "#58a6ff"
        light = "#9ecbff"
        shade = "#2f81f7"
        ink = "#06182b"

        self._rect(painter, 9 + left, 2 + top, 3, 12, body)
        self._rect(painter, 12 + left, 4 + top, 2, 3, body)
        self._rect(painter, 14 + left, 6 + top, 2, 3, body)
        self._rect(painter, 16 + left, 8 + top, 2, 3, body)
        self._rect(painter, 12 + left, 10 + top, 3, 4, body)
        self._rect(painter, 13 + left, 14 + top, 3, 3, body)
        self._rect(painter, 15 + left, 16 + top, 2, 1, shade)
        self._rect(painter, 13 + left, 17 + top, 2, 2, shade)
        self._rect(painter, 9 + left, 2 + top, 1, 11, light)
        self._rect(painter, 12 + left, 4 + top, 1, 2, light)
        if sleeping:
            self._rect(painter, 10 + left, 7 + top, 2, 1, ink)
            self._rect(painter, 14 + left, 9 + top, 1, 1, ink)
        else:
            self._rect(painter, 10 + left, 6 + top, 1, 2, ink)
            self._rect(painter, 14 + left, 8 + top, 1, 2, ink)

    # -- generic random critters ---------------------------------------

    def _paint_generic(
        self, painter: QPainter, sleeping: bool, running: bool, adjusting: bool, bob: float, xoff: float
    ) -> None:
        width = 22
        height = 10 if sleeping else 13
        top = 8 if sleeping else 5
        area = QRectF((30 - width) / 2 + xoff, top + bob, width, height)
        body = QColor(self._body)
        ink = QColor(self._ink)

        self._draw_shape(painter, area, body, ink)
        self._draw_face(painter, area, ink, sleeping, running or adjusting)

        if running:
            painter.setPen(QPen(ink, 1.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            swing = math.sin(self._phase * 2.2) * 2.2
            base_y = area.bottom() - 0.5
            painter.drawLine(QPointF(area.center().x() - 4, base_y), QPointF(area.center().x() - 5 + swing, 19))
            painter.drawLine(QPointF(area.center().x() + 4, base_y), QPointF(area.center().x() + 5 - swing, 19))
            painter.drawLine(QPointF(area.center().x() - 7, area.center().y() + 1), QPointF(area.center().x() - 10, area.center().y() - 2 + swing))
            painter.drawLine(QPointF(area.center().x() + 7, area.center().y() + 1), QPointF(area.center().x() + 10, area.center().y() - 2 - swing))

    def _draw_shape(self, painter: QPainter, area: QRectF, body: QColor, ink: QColor) -> None:
        painter.setBrush(body)
        painter.setPen(Qt.PenStyle.NoPen)

        if self._shape == "star":
            path = QPainterPath()
            center = area.center()
            outer = area.width() * 0.62
            inner = outer * 0.44
            for index in range(10):
                radius = outer if index % 2 == 0 else inner
                angle = -math.pi / 2 + index * math.pi / 5
                vertical = area.height() * 0.55 if index % 2 == 0 else area.height() * 0.24
                point = QPointF(center.x() + math.cos(angle) * radius, center.y() + math.sin(angle) * vertical)
                if index == 0:
                    path.moveTo(point)
                else:
                    path.lineTo(point)
            path.closeSubpath()
            painter.drawPath(path)
            return

        if self._shape == "ghost":
            path = QPainterPath()
            path.addRoundedRect(area, 9, 9)
            for index in range(3):
                x = area.left() + (index + 0.5) * area.width() / 3
                painter.drawEllipse(QPointF(x, area.bottom()), area.width() / 6, 2.2)
            painter.drawPath(path)
            return

        if self._shape == "cat":
            path = QPainterPath()
            path.moveTo(area.left() + 2, area.top() + 4)
            path.lineTo(area.left() + 4, area.top() - 2.5)
            path.lineTo(area.left() + 8, area.top() + 1.5)
            path.moveTo(area.right() - 2, area.top() + 4)
            path.lineTo(area.right() - 4, area.top() - 2.5)
            path.lineTo(area.right() - 8, area.top() + 1.5)
            path.closeSubpath()
            painter.drawPath(path)
            painter.drawRoundedRect(area, 7, 7)
            return

        if self._shape == "bunny":
            ear_h = 6 if area.height() > 11 else 4
            ear_top = area.top() - ear_h + 1
            painter.drawEllipse(QRectF(area.left() + 4, ear_top, 4, ear_h))
            painter.drawEllipse(QRectF(area.right() - 8, ear_top, 4, ear_h))
            painter.drawRoundedRect(area, 8, 8)
            return

        if self._shape == "frog":
            painter.drawEllipse(QPointF(area.left() + 6, area.top() + 2), 3.4, 3.0)
            painter.drawEllipse(QPointF(area.right() - 6, area.top() + 2), 3.4, 3.0)
            painter.drawRoundedRect(area, 8, 8)
            return

        painter.drawRoundedRect(area, 7, 7)

    def _draw_face(self, painter: QPainter, area: QRectF, ink: QColor, sleeping: bool, awake: bool) -> None:
        cx, cy = area.center().x(), area.center().y() + 1.0
        if sleeping:
            painter.setPen(QPen(ink, 1.25, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            painter.drawArc(QRectF(cx - 6, cy - 1.5, 4, 3), 200 * 16, 140 * 16)
            painter.drawArc(QRectF(cx + 2, cy - 1.5, 4, 3), 200 * 16, 140 * 16)
            return

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(ink)
        painter.drawEllipse(QPointF(cx - 4, cy - 1), 1.45, 1.6)
        painter.drawEllipse(QPointF(cx + 4, cy - 1), 1.45, 1.6)
        if awake:
            painter.setPen(QPen(ink, 1.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            painter.drawArc(QRectF(cx - 2, cy + 1.5, 4, 2.5), 200 * 16, 140 * 16)

    # -- shared pixel details ------------------------------------------

    @staticmethod
    def _rect(painter: QPainter, x: int, y: int, width: int, height: int, color: QColor | str) -> None:
        painter.fillRect(QRectF(x, y, width, height), QColor(color) if isinstance(color, str) else color)

    def _draw_zzz(self, painter: QPainter) -> None:
        painter.setPen(QColor("#8b98a8"))
        font = QFont("DejaVu Sans", 6)
        font.setBold(True)
        painter.setFont(font)
        painter.drawText(QPointF(23, 7 + math.sin(self._phase * 0.45) * 0.8), "z")
        painter.drawText(QPointF(26, 3.5 + math.sin(self._phase * 0.45 + 1) * 0.6), "z")

    @staticmethod
    def _draw_motion(painter: QPainter) -> None:
        painter.setPen(QPen(QColor("#59636e"), 1.0))
        painter.drawLine(QPointF(0, 13), QPointF(2, 13))
        painter.drawLine(QPointF(0, 10), QPointF(1, 10))

    @staticmethod
    def _draw_chalk(painter: QPainter) -> None:
        """A stub of white chalk with a little dust at the tip."""
        painter.fillRect(QRectF(26, 11, 4, 2), QColor("#eef3f8"))
        painter.fillRect(QRectF(29, 11, 1, 1), QColor("#ffffff"))
        painter.fillRect(QRectF(27, 13, 1, 1), QColor(255, 255, 255, 90))
        painter.fillRect(QRectF(25, 12, 1, 1), QColor(255, 255, 255, 55))
