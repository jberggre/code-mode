"""GitHub Copilot premium-request quota.

The quota lives behind the endpoint VS Code's Copilot extension calls, with
the GitHub token the official ``gh`` CLI already holds.
"""

from __future__ import annotations

import os
import shutil
import subprocess

from ..model import ProviderUsage, UsageWindow
from .base import NotConfigured, ProviderError, num, parse_iso, request_json

USAGE_URL = "https://api.github.com/copilot_internal/user"

WINDOWS = (
    ("premium_interactions", "Premium requests"),
    ("chat", "Chat"),
    ("completions", "Completions"),
)

SIGN_IN_HINT = (
    "Install the GitHub CLI and run `gh auth login`, "
    'or add "token" to this provider in providers.json.'
)


def _token(config: dict) -> str:
    token = str(config.get("token") or "").strip()
    if token:
        return token
    token = os.environ.get("GITHUB_COPILOT_TOKEN", "").strip()
    if token:
        return token
    if not shutil.which("gh"):
        raise NotConfigured("GitHub CLI not found", SIGN_IN_HINT)
    try:
        completed = subprocess.run(
            ["gh", "auth", "token"],
            capture_output=True,
            text=True,
            timeout=10,
            shell=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        raise NotConfigured("GitHub CLI did not answer", SIGN_IN_HINT) from None
    token = completed.stdout.strip()
    if completed.returncode != 0 or not token:
        raise NotConfigured("GitHub CLI is not signed in", SIGN_IN_HINT)
    return token


def parse(payload) -> ProviderUsage:
    if not isinstance(payload, dict):
        raise ProviderError("Unexpected Copilot response", "Expected a JSON object.")
    snapshots = payload.get("quota_snapshots")
    if not isinstance(snapshots, dict):
        raise ProviderError(
            "Copilot returned no quota",
            "The signed-in account may not have a Copilot subscription.",
        )

    plan = str(payload.get("copilot_plan") or "").strip()
    plan = f"Copilot {plan.title()}" if plan and not plan.lower().startswith("copilot") else plan
    unit = "credits" if payload.get("token_based_billing") else "requests"
    top_reset = parse_iso(payload.get("quota_reset_date_utc") or payload.get("quota_reset_date"))

    windows: list[UsageWindow] = []
    for key, label in WINDOWS:
        snapshot = snapshots.get(key)
        if not isinstance(snapshot, dict):
            continue
        entitlement = num(snapshot.get("entitlement"))
        remaining = num(snapshot.get("remaining"))
        percent_remaining = num(snapshot.get("percent_remaining"))
        unlimited = bool(snapshot.get("unlimited")) or entitlement == -1
        if unlimited:
            windows.append(UsageWindow(label=label, unlimited=True))
            continue
        if entitlement is None or entitlement <= 0:
            # Free/CFI accounts report a zero premium pool; showing it as
            # "100% used" would imply an exhaustion that never happened.
            continue
        used = entitlement - remaining if remaining is not None else None
        percent = 100.0 - percent_remaining if percent_remaining is not None else None
        windows.append(
            UsageWindow(
                label=label,
                percent=percent,
                used=used,
                limit=entitlement,
                unit=unit,
                resets_at=parse_iso(snapshot.get("quota_reset_at")) or top_reset,
            )
        )

    if not windows:
        raise ProviderError(
            "Copilot returned no quota",
            "No premium-request allowance was reported for this account.",
        )
    return ProviderUsage(provider_id="", label="", plan=plan, windows=windows)


def fetch(config: dict) -> ProviderUsage:
    headers = {
        "Authorization": f"Bearer {_token(config)}",
        "Accept": "application/json",
        "Editor-Version": "vscode/1.96.2",
        "Editor-Plugin-Version": "copilot-chat/0.26.7",
        "User-Agent": "GitHubCopilotChat/0.26.7",
        "X-GitHub-Api-Version": "2025-04-01",
    }
    try:
        payload = request_json(USAGE_URL, headers=headers)
    except NotConfigured:
        raise
    except ProviderError as exc:
        if "HTTP 401" in exc.message or "HTTP 403" in exc.message:
            raise NotConfigured("GitHub sign-in rejected", SIGN_IN_HINT) from None
        raise
    return parse(payload)
