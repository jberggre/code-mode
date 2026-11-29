"""Quota-runway forecasting from local readings.

This module is deliberately Qt-free. The widget records successful readings in
``UsageHistory`` and asks this module for a forecast; tests can do the same with
plain datetimes.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from math import isfinite

from .model import UsageWindow

MIN_SAMPLE_SPAN = timedelta(minutes=10)
MAX_SAMPLE_AGE = timedelta(hours=24)
RESET_TOLERANCE = timedelta(minutes=2)
MIN_BURN_PER_HOUR = 0.05


def as_utc(value: datetime) -> datetime:
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


@dataclass(frozen=True)
class HistoryPoint:
    captured_at: datetime
    percent: float
    resets_at: datetime | None = None


@dataclass(frozen=True)
class QuotaRunway:
    percent: float
    burn_per_hour: float | None
    eta_seconds: float | None
    reset_seconds: float | None
    safe_per_hour: float | None
    sample_count: int
    span_seconds: float
    before_reset: bool = False

    def summary(self) -> str:
        if self.percent >= 99.5:
            return "Quota exhausted"
        if self.eta_seconds is None:
            return ""
        runway = format_duration(self.eta_seconds)
        if self.before_reset:
            return f"Runway {runway} · before reset"
        if self.reset_seconds is not None:
            return f"Runway {runway} · lasts to reset"
        return f"Runway {runway}"

    def tooltip(self) -> str:
        parts: list[str] = []
        if self.burn_per_hour is not None and self.percent < 99.5:
            parts.append(f"Using about {self.burn_per_hour:.1f}%/hour")
        if self.safe_per_hour is not None:
            parts.append(f"safe pace {self.safe_per_hour:.1f}%/hour")
        if self.percent >= 99.5:
            parts.append("This window is used up.")
        elif self.before_reset:
            parts.append("Projected to run out before the reset.")
        elif self.reset_seconds is None:
            parts.append("No reset time is available for this window.")
        else:
            parts.append("Projected to last until the reset.")
        parts.append(
            f"Based on {self.sample_count} readings over {format_duration(self.span_seconds)}."
        )
        return " · ".join(parts)


def format_duration(seconds: float | None) -> str:
    if seconds is None or not isfinite(seconds):
        return "—"
    seconds = max(0, int(seconds))
    if seconds < 60:
        return "under a minute"
    minutes = seconds // 60
    hours, minutes = divmod(minutes, 60)
    days, hours = divmod(hours, 24)
    if days:
        return f"{days}d {hours}h" if hours else f"{days}d"
    if hours:
        return f"{hours}h {minutes:02d}m" if minutes else f"{hours}h"
    return f"{minutes}m"


def project(
    window: UsageWindow,
    points: list[HistoryPoint],
    now: datetime | None = None,
) -> QuotaRunway | None:
    """Return a forecast, or ``None`` when there is not enough reliable signal."""
    percent = window.used_percent()
    if percent is None or window.unlimited:
        return None
    current = as_utc(now or datetime.now(timezone.utc))
    reset = as_utc(window.resets_at) if window.resets_at is not None else None
    if reset is not None and reset <= current:
        return None

    samples: list[HistoryPoint] = []
    for point in points:
        captured = as_utc(point.captured_at)
        if captured > current + timedelta(minutes=5):
            continue
        if captured < current - MAX_SAMPLE_AGE:
            continue
        if not 0.0 <= point.percent <= 100.0:
            continue
        if reset is not None and point.resets_at is not None:
            if abs(as_utc(point.resets_at) - reset) > RESET_TOLERANCE:
                continue
        samples.append(HistoryPoint(captured, float(point.percent), point.resets_at))

    samples.sort(key=lambda point: point.captured_at)
    # Keep one reading per timestamp; duplicate refreshes should not weight a point.
    unique: list[HistoryPoint] = []
    for point in samples:
        if unique and point.captured_at == unique[-1].captured_at:
            unique[-1] = point
        else:
            unique.append(point)
    samples = unique
    if len(samples) < 2:
        return None
    span_seconds = (samples[-1].captured_at - samples[0].captured_at).total_seconds()
    if span_seconds < MIN_SAMPLE_SPAN.total_seconds():
        return None

    origin = samples[0].captured_at
    times = [(point.captured_at - origin).total_seconds() / 3600.0 for point in samples]
    values = [point.percent for point in samples]
    mean_time = sum(times) / len(times)
    mean_percent = sum(values) / len(values)
    denominator = sum((value - mean_time) ** 2 for value in times)
    burn = 0.0
    if denominator > 0:
        burn = sum(
            (time_value - mean_time) * (percent_value - mean_percent)
            for time_value, percent_value in zip(times, values)
        ) / denominator
    burn = max(0.0, burn)

    remaining = max(0.0, 100.0 - percent)
    reset_seconds = (
        max(0.0, (reset - current).total_seconds()) if reset is not None else None
    )
    if percent >= 99.5:
        eta_seconds = 0.0
    elif burn >= MIN_BURN_PER_HOUR:
        eta_seconds = remaining / burn * 3600.0
    else:
        return None

    safe_per_hour = None
    if remaining > 0 and reset_seconds is not None and reset_seconds > 60:
        safe_per_hour = remaining / (reset_seconds / 3600.0)
    before_reset = (
        reset_seconds is not None
        and eta_seconds < reset_seconds
        and percent < 99.5
    )
    return QuotaRunway(
        percent=percent,
        burn_per_hour=burn if burn > 0 else None,
        eta_seconds=eta_seconds,
        reset_seconds=reset_seconds,
        safe_per_hour=safe_per_hour,
        sample_count=len(samples),
        span_seconds=span_seconds,
        before_reset=before_reset,
    )
