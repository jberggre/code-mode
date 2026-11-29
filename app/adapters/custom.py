"""Bring-your-own providers.

Point ``http`` at a URL or ``command`` at a script that prints CodeMode's
usage shape, and any other provider can live in the widget:

    {"plan": "Pro",
     "windows": [{"label": "Today", "used": 3, "limit": 10, "unit": "requests",
                  "resets_at": "2026-12-01T00:00:00Z"}]}
"""

from __future__ import annotations

from ..model import ProviderUsage
from .base import (
    CredentialReport,
    NotConfigured,
    num,
    request_json,
    run_json_command,
    standard_usage,
)


def diagnose_http(config: dict) -> CredentialReport:
    url = str(config.get("url") or "").strip()
    if not url:
        return CredentialReport(
            "error",
            "HTTP endpoint",
            "No URL configured",
            'Add "url" to this provider in providers.json.',
        )
    return CredentialReport(
        "not-applicable",
        "HTTP endpoint",
        "Credentials, if any, are defined in this provider's headers/token.",
    )


def diagnose_command(config: dict) -> CredentialReport:
    command = str(config.get("command") or "").strip()
    if not command:
        return CredentialReport(
            "error",
            "Command",
            "No command configured",
            'Add "command" to this provider in providers.json.',
        )
    return CredentialReport(
        "not-applicable",
        "Command",
        "Credentials, if any, are supplied by the command itself.",
    )


def fetch_http(config: dict) -> ProviderUsage:
    url = str(config.get("url") or "").strip()
    if not url:
        raise NotConfigured("No URL configured", 'Add "url" to this provider in providers.json.')
    headers = {
        str(key): str(value)
        for key, value in (config.get("headers") or {}).items()
    }
    token = str(config.get("token") or "").strip()
    if token and "Authorization" not in headers:
        headers["Authorization"] = f"Bearer {token}"
    timeout = int(num(config.get("timeout")) or 12)
    return standard_usage(request_json(url, headers=headers, timeout=timeout))


def fetch_command(config: dict) -> ProviderUsage:
    command = str(config.get("command") or "").strip()
    if not command:
        raise NotConfigured("No command configured", 'Add "command" to this provider in providers.json.')
    timeout = int(num(config.get("timeout")) or 20)
    return standard_usage(run_json_command(command, timeout=timeout))
