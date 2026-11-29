"""Shared plumbing for provider adapters — standard library only."""

from __future__ import annotations

import json
import math
import re
import socket
import subprocess
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from ..model import ProviderUsage, UsageWindow

MAX_JSON_BYTES = 1_000_000
MAX_RESPONSE_BYTES = 2_000_000
MAX_DETAIL = 240


class ProviderError(Exception):
    """A provider problem that should be shown to the user as-is."""

    def __init__(
        self,
        message: str,
        hint: str = "",
        *,
        status: int | None = None,
    ):
        super().__init__(message)
        self.message = message
        self.hint = hint
        self.status = status

    @property
    def auth_failed(self) -> bool:
        return self.status in (401, 403)


class NotConfigured(ProviderError):
    """The provider has no usable credential on this machine yet."""


@dataclass(frozen=True)
class CredentialReport:
    """What a no-network credential check found, without the secret itself."""

    status: str  # ready, missing, error, not-applicable, disabled
    source: str
    detail: str = ""
    hint: str = ""

    @classmethod
    def from_error(cls, exc: ProviderError, source: str) -> "CredentialReport":
        status = "missing" if isinstance(exc, NotConfigured) else "error"
        return cls(status, source, exc.message, exc.hint)


def display_path(path: str | Path) -> str:
    """Show a local path without turning the home directory into a wall of text."""
    file = Path(path)
    try:
        return f"~/{file.expanduser().relative_to(Path.home())}"
    except (ValueError, OSError):
        return str(file)


def sanitize_detail(value, limit: int = MAX_DETAIL) -> str:
    """Collapse response/error text and remove anything that looks like a secret."""
    text = re.sub(r"\s+", " ", str(value or "")).strip()
    text = re.sub(
        r"(?i)\b(bearer)\s+[A-Za-z0-9._~+/\-=]{8,}",
        r"\1 [redacted]",
        text,
    )
    text = re.sub(
        r"\b(?:gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|"
        r"sk-[A-Za-z0-9_-]{16,}|eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{5,})",
        "[redacted]",
        text,
    )
    text = re.sub(
        r"(?i)((?:access|refresh|session)?[_-]?token|client[_-]?secret|api[_-]?key)"
        r"\s*[=:]\s*[\"']?[A-Za-z0-9._~+/\-]{8,}",
        r"\1=[redacted]",
        text,
    )
    return text[:limit].strip()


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
        if not file.is_file():
            raise ProviderError(f"Cannot read {file.name}", "That path is not a regular file.")
        if file.stat().st_size > MAX_JSON_BYTES:
            raise ProviderError(
                f"Cannot read {file.name}",
                f"The file is larger than {MAX_JSON_BYTES // 1_000_000} MB.",
            )
        return json.loads(file.read_text(encoding="utf-8"))
    except ProviderError:
        raise
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ProviderError(f"Cannot read {file.name}", sanitize_detail(exc)) from None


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
            raw = response.read(MAX_RESPONSE_BYTES + 1)
    except urllib.error.HTTPError as exc:
        retry_after = None
        try:
            retry_after = (exc.headers.get("Retry-After") or "").strip() or None
        except Exception:
            pass
        if exc.code in (401, 403):
            raise ProviderError(
                f"Sign-in rejected (HTTP {exc.code})",
                "Sign in again with the provider's CLI or app, then refresh.",
                status=exc.code,
            ) from None
        if exc.code == 429:
            hint = "Wait a minute, then refresh."
            if retry_after:
                hint = f"The provider asked to wait {retry_after}. Then refresh."
            raise ProviderError(
                "Rate limited (HTTP 429)",
                hint,
                status=429,
            ) from None
        detail = ""
        try:
            detail = sanitize_detail(exc.read(2_000).decode("utf-8", "replace"))
        except Exception:
            pass
        if exc.code >= 500:
            raise ProviderError(
                f"Provider unavailable (HTTP {exc.code})",
                detail or "The provider had a temporary problem; try again shortly.",
                status=exc.code,
            ) from None
        raise ProviderError(
            f"Request failed (HTTP {exc.code})",
            detail,
            status=exc.code,
        ) from None
    except urllib.error.URLError as exc:
        reason = sanitize_detail(getattr(exc, "reason", exc))
        if "timed out" in reason.lower():
            raise ProviderError("Request timed out", f"{host} did not answer within {timeout}s.") from None
        raise ProviderError(f"Cannot reach {host}", reason) from None
    except (socket.timeout, TimeoutError):
        raise ProviderError("Request timed out", f"{host} did not answer within {timeout}s.") from None
    except OSError as exc:
        raise ProviderError(f"Cannot reach {host}", sanitize_detail(exc)) from None

    if len(raw) > MAX_RESPONSE_BYTES:
        raise ProviderError(
            "Provider response was too large",
            f"{host} returned more than {MAX_RESPONSE_BYTES // 1_000_000} MB.",
        )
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
        raise ProviderError("Command failed", sanitize_detail(detail))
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
