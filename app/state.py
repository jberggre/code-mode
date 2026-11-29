"""Cache and snapshot serialisation — no Qt, safe to use from tests."""

from __future__ import annotations

import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from .model import ProviderUsage, UsageWindow

CACHE_VERSION = 1


def iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).isoformat()


def parse_time(value) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def state_dir() -> Path:
    override = os.environ.get("CODEMODE_STATE_DIR", "").strip()
    if override:
        return Path(override).expanduser()
    if os.name == "nt":
        base = os.environ.get("APPDATA", "").strip()
        return (Path(base) if base else Path.home() / "AppData" / "Roaming") / "CodeMode"
    base = os.environ.get("XDG_STATE_HOME", "").strip()
    return (Path(base) if base else Path.home() / ".local" / "state") / "codemode"


def cache_path() -> Path:
    return state_dir() / "cache.json"


def window_to_dict(window: UsageWindow) -> dict:
    return {
        "label": window.label,
        "percent": window.percent,
        "used": window.used,
        "limit": window.limit,
        "unit": window.unit,
        "resets_at": iso(window.resets_at),
        "unlimited": window.unlimited,
        "note": window.note,
    }


def window_from_dict(payload) -> UsageWindow | None:
    if not isinstance(payload, dict):
        return None
    label = payload.get("label")
    if not isinstance(label, str) or not label.strip():
        return None
    return UsageWindow(
        label=label,
        percent=_number(payload.get("percent")),
        used=_number(payload.get("used")),
        limit=_number(payload.get("limit")),
        unit=str(payload.get("unit") or ""),
        resets_at=parse_time(payload.get("resets_at")),
        unlimited=bool(payload.get("unlimited")),
        note=str(payload.get("note") or ""),
    )


def _number(value) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    return None


def usage_to_dict(usage: ProviderUsage) -> dict:
    return {
        "provider_id": usage.provider_id,
        "label": usage.label,
        "plan": usage.plan,
        "windows": [window_to_dict(window) for window in usage.windows],
        "error": usage.error,
        "hint": usage.hint,
        "captured_at": iso(usage.captured_at),
        "from_cache": usage.from_cache,
    }


def usage_from_dict(payload) -> ProviderUsage | None:
    if not isinstance(payload, dict):
        return None
    provider_id = str(payload.get("provider_id") or "")
    if not provider_id:
        return None
    windows = [
        window
        for window in (window_from_dict(entry) for entry in payload.get("windows") or [])
        if window is not None
    ]
    return ProviderUsage(
        provider_id=provider_id,
        label=str(payload.get("label") or provider_id),
        plan=str(payload.get("plan") or ""),
        windows=windows,
        error=str(payload.get("error") or ""),
        hint=str(payload.get("hint") or ""),
        captured_at=parse_time(payload.get("captured_at")),
        from_cache=bool(payload.get("from_cache")),
    )


def snapshot_payload(usages: list[ProviderUsage], generated_at: datetime | None = None) -> dict:
    return {
        "app": "CodeMode",
        "version": CACHE_VERSION,
        "generated_at": iso(generated_at or datetime.now(timezone.utc)),
        "providers": [usage_to_dict(usage) for usage in usages],
    }


def usage_text(usage: ProviderUsage, remaining: bool = False) -> str:
    from .model import window_detail, window_value

    lines = [usage.label + (f" · {usage.plan}" if usage.plan else "")]
    if usage.error:
        lines.append(f"! {usage.error}")
        if usage.hint:
            lines.append(f"  {usage.hint}")
        return "\n".join(lines)
    for window in usage.windows:
        value = window_value(window, remaining=remaining)
        detail = window_detail(window, remaining=remaining)
        line = f"  {window.label}: {value}"
        if detail:
            line += f" ({detail})"
        lines.append(line)
    return "\n".join(lines)


class UsageCache:
    """Last successful readings, so a restart shows numbers immediately."""

    def __init__(self, path: str | Path | None = None):
        self.path = Path(path).expanduser() if path else cache_path()

    def load(self) -> dict[str, ProviderUsage]:
        try:
            payload = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {}
        if not isinstance(payload, dict):
            return {}
        entries = payload.get("providers")
        if not isinstance(entries, dict):
            return {}

        loaded: dict[str, ProviderUsage] = {}
        for provider_id, entry in entries.items():
            if not isinstance(entry, dict):
                continue
            usage = usage_from_dict(entry.get("payload"))
            if usage is None or not usage.windows:
                continue
            usage.provider_id = str(provider_id)
            usage.from_cache = True
            usage.captured_at = parse_time(entry.get("captured_at")) or usage.captured_at
            loaded[usage.provider_id] = usage
        return loaded

    def save(self, usages: dict[str, ProviderUsage]) -> bool:
        now = datetime.now(timezone.utc)
        entries = {
            provider_id: {
                "captured_at": iso(usage.captured_at) or iso(now),
                "payload": usage_to_dict(usage),
            }
            for provider_id, usage in usages.items()
            if usage.windows and not usage.error
        }
        if not entries:
            return True
        payload = {"version": CACHE_VERSION, "providers": entries}

        temporary = None
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            handle, temporary = tempfile.mkstemp(
                dir=str(self.path.parent),
                prefix=".cache-",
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
            return True
        except OSError:
            return False
        finally:
            if temporary:
                try:
                    os.unlink(temporary)
                except OSError:
                    pass
