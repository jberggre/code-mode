"""Local percentage history used by the quota-runway forecast.

Only successful, freshly fetched readings are recorded. The file lives beside
the usage cache, is mode 0600 where the platform supports it, and is pruned to
a small recent window so it never becomes an unbounded log.
"""

from __future__ import annotations

import json
import os
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .model import ProviderUsage
from .runway import HistoryPoint, QuotaRunway, as_utc, project
from .state import iso, parse_time, state_dir

HISTORY_VERSION = 1
MAX_AGE = timedelta(days=14)
MAX_POINTS = 288


def history_path() -> Path:
    return state_dir() / "history.json"


class UsageHistory:
    def __init__(
        self,
        path: str | Path | None = None,
        *,
        persist: bool = True,
    ):
        self.path = (
            Path(path).expanduser()
            if path is not None
            else (history_path() if persist else None)
        )
        self._points: dict[str, dict[str, list[HistoryPoint]]] = {}
        self._dirty = False
        self.load()

    def load(self) -> None:
        if self.path is None:
            return
        try:
            if self.path.stat().st_size > 2_000_000:
                return
            payload = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        if not isinstance(payload, dict) or payload.get("version") != HISTORY_VERSION:
            return
        providers = payload.get("providers")
        if not isinstance(providers, dict):
            return
        for provider_id, windows in providers.items():
            if not isinstance(provider_id, str) or not isinstance(windows, dict):
                continue
            for label, entries in windows.items():
                if not isinstance(label, str) or not isinstance(entries, list):
                    continue
                points: list[HistoryPoint] = []
                for entry in entries:
                    if not isinstance(entry, dict):
                        continue
                    captured = parse_time(entry.get("captured_at"))
                    percent = entry.get("percent")
                    if captured is None or isinstance(percent, bool) or not isinstance(percent, (int, float)):
                        continue
                    if not 0.0 <= float(percent) <= 100.0:
                        continue
                    points.append(
                        HistoryPoint(
                            captured_at=captured,
                            percent=float(percent),
                            resets_at=parse_time(entry.get("resets_at")),
                        )
                    )
                if points:
                    points.sort(key=lambda point: point.captured_at)
                    self._points.setdefault(provider_id, {})[label] = points[-MAX_POINTS:]

    def record(self, usage: ProviderUsage, at: datetime | None = None) -> dict[str, QuotaRunway]:
        if usage.error or not usage.windows:
            return {}
        timestamp = as_utc(at or datetime.now(timezone.utc))
        provider = self._points.setdefault(usage.provider_id, {})
        for window in usage.windows:
            percent = window.used_percent()
            if window.unlimited or percent is None:
                continue
            points = provider.setdefault(window.label, [])
            reset = as_utc(window.resets_at) if window.resets_at is not None else None
            if points:
                last = points[-1]
                if reset is not None and last.resets_at is not None:
                    if abs(as_utc(last.resets_at) - reset) > timedelta(minutes=2):
                        points.clear()
                if points and percent < points[-1].percent - 0.05:
                    points.clear()
            points.append(HistoryPoint(timestamp, float(percent), reset))
            points[:] = [
                point
                for point in points[-MAX_POINTS:]
                if timestamp - as_utc(point.captured_at) <= MAX_AGE
            ]
            self._dirty = True
        return self.project(usage, now=timestamp)

    def project(self, usage: ProviderUsage, now: datetime | None = None) -> dict[str, QuotaRunway]:
        result: dict[str, QuotaRunway] = {}
        windows = self._points.get(usage.provider_id, {})
        for window in usage.windows:
            forecast = project(window, windows.get(window.label, []), now=now)
            if forecast is not None:
                result[window.label] = forecast
        return result

    def save(self) -> bool:
        if self.path is None or not self._dirty:
            return True
        providers = {
            provider_id: {
                label: [
                    {
                        "captured_at": iso(point.captured_at),
                        "percent": point.percent,
                        "resets_at": iso(point.resets_at),
                    }
                    for point in points
                ]
                for label, points in windows.items()
                if points
            }
            for provider_id, windows in self._points.items()
            if windows
        }
        payload = {"version": HISTORY_VERSION, "providers": providers}
        temporary = None
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            handle, temporary = tempfile.mkstemp(
                dir=str(self.path.parent),
                prefix=".history-",
                suffix=".json",
            )
            with os.fdopen(handle, "w", encoding="utf-8") as stream:
                json.dump(payload, stream, ensure_ascii=False, indent=2)
                stream.write("\n")
            try:
                os.chmod(temporary, 0o600)
            except OSError:
                pass
            os.replace(temporary, self.path)
            temporary = None
            self._dirty = False
            return True
        except OSError:
            return False
        finally:
            if temporary:
                try:
                    os.unlink(temporary)
                except OSError:
                    pass
