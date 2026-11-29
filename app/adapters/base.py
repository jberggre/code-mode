"""Shared plumbing for provider adapters — standard library only."""

from __future__ import annotations

import json
import math
import socket
import subprocess
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from ..model import ProviderUsage, UsageWindow


class ProviderError(Exception):
    """A provider problem that should be shown to the user as-is."""

    def __init__(self, message: str, hint: str = ""):
        super().__init__(message)
        self.message = message
        self.hint = hint


class NotConfigured(ProviderError):
    """The provider has no usable credential on this machine yet."""


def num(value) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value) if math.isfinite(value) else None
    if isinstance(value, str):
        text = value.strip().replace(",", "")
        if not text:
            return None
        try:
            parsed = float(text)
        except ValueError:
            return None
        return parsed if math.isfinite(parsed) else None
    return None


def clamp(value: float, low: float = 0.0, high: float = 100.0) -> float:
    return max(low, min(high, value))


def parse_iso(value) -> datetime | None:
    """Parse ISO strings and unix seconds/milliseconds into aware datetimes."""
    if value is None or value == "":
        return None
    if isinstance(value, (int, float)):
        seconds = float(value)
        if seconds < 1_000_000_000:  # epoch zero / placeholder, not a real time
            return None
        if seconds > 1e11:
            seconds /= 1000.0
        try:
            return datetime.fromtimestamp(seconds, timezone.utc)
        except (OverflowError, OSError, ValueError):
            return None
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return None
        if text.replace(".", "", 1).isdigit():
            return parse_iso(float(text))
        try:
            parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
        except ValueError:
            return None
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)
    return None


def find_string(payload, keys: tuple[str, ...]) -> str | None:
    """Depth-first search for the first non-empty string under one of ``keys``."""
    if isinstance(payload, dict):
        for key in keys:
            value = payload.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()
        for value in payload.values():
            found = find_string(value, keys)
            if found:
                return found
    elif isinstance(payload, list):
        for value in payload:
            found = find_string(value, keys)
            if found:
                return found
    return None


def load_json(path: str | Path):
    file = Path(path).expanduser()
    if not file.exists():
        return None
    try:
        return json.loads(file.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ProviderError(f"Cannot read {file.name}", str(exc)[:200]) from None


def request_json(
    url: str,
    *,
    method: str = "GET",
    headers: dict | None = None,
    body=None,
    timeout: int = 12,
):
    payload = None
    request_headers = {
        "Accept": "application/json",
        "User-Agent": "CodeMode/1.0",
    }
    if body is not None:
        payload = json.dumps(body).encode("utf-8")
        request_headers["Content-Type"] = "application/json"
    request_headers.update({str(k): str(v) for k, v in (headers or {}).items()})

    host = urllib.parse.urlsplit(url).netloc or url
    request = urllib.request.Request(url, data=payload, headers=request_headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read()
    except urllib.error.HTTPError as exc:
        if exc.code in (401, 403):
            raise ProviderError(
                f"Sign-in rejected (HTTP {exc.code})",
                "Sign in again with the provider's CLI or app, then refresh.",
            ) from None
        if exc.code == 429:
            raise ProviderError("Rate limited (HTTP 429)", "Wait a minute, then refresh.") from None
        detail = ""
        try:
            detail = exc.read(300).decode("utf-8", "replace").strip()
        except Exception:
            pass
        raise ProviderError(f"Request failed (HTTP {exc.code})", detail[:200]) from None
    except urllib.error.URLError as exc:
        reason = str(getattr(exc, "reason", exc))
        if "timed out" in reason.lower():
            raise ProviderError("Request timed out", f"{host} did not answer within {timeout}s.") from None
        raise ProviderError(f"Cannot reach {host}", reason[:200]) from None
    except (socket.timeout, TimeoutError):
        raise ProviderError("Request timed out", f"{host} did not answer within {timeout}s.") from None
    except OSError as exc:
        raise ProviderError(f"Cannot reach {host}", str(exc)[:200]) from None

    if not raw:
        return {}
    try:
        return json.loads(raw.decode("utf-8", "replace"))
    except json.JSONDecodeError:
        raise ProviderError("Unexpected response", f"{host} did not return JSON.") from None


def run_json_command(command: str, timeout: int = 20):
    try:
        completed = subprocess.run(
            command,
            shell=True,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        raise ProviderError("Command timed out", f"{command} did not finish within {timeout}s.") from None
    except OSError as exc:
        raise ProviderError("Command could not start", str(exc)[:200]) from None

    if completed.returncode != 0:
        output = (completed.stderr or completed.stdout or "").strip().splitlines()
        detail = output[-1] if output else f"exit code {completed.returncode}"
        raise ProviderError("Command failed", detail[:200])
    try:
        return json.loads(completed.stdout)
    except json.JSONDecodeError:
        raise ProviderError(
            "Command did not return JSON",
            "The command's stdout must be a CodeMode usage object.",
        ) from None


def standard_usage(payload) -> ProviderUsage:
    """Parse the documented shape used by http/command providers:
    {"plan": "…", "windows": [{"label": "…", "used": 1, "limit": 10, …}]}
    """
    if not isinstance(payload, dict):
        raise ProviderError("Unexpected response", "Expected a JSON object with a 'windows' list.")
    raw_windows = payload.get("windows")
    if not isinstance(raw_windows, list):
        raise ProviderError("No 'windows' list", 'Expected {"windows": [{"label": …}]}.')

    windows: list[UsageWindow] = []
    for entry in raw_windows:
        if not isinstance(entry, dict):
            continue
        label = str(entry.get("label") or "Usage").strip() or "Usage"
        windows.append(
            UsageWindow(
                label=label,
                percent=num(entry.get("percent")),
                used=num(entry.get("used")),
                limit=num(entry.get("limit")),
                unit=str(entry.get("unit") or ""),
                resets_at=parse_iso(entry.get("resets_at")),
                unlimited=bool(entry.get("unlimited")),
                note=str(entry.get("note") or ""),
            )
        )
    if not windows:
        raise ProviderError("No usage windows", "The response contained an empty 'windows' list.")
    plan = str(payload.get("plan") or payload.get("tier") or "")
    return ProviderUsage(provider_id="", label="", plan=plan, windows=windows)
