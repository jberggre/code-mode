"""Google Antigravity model quotas.

Antigravity stores its Google session beside the CLI's config; the quota itself
comes from the Cloud Code endpoint the product calls. Buckets report a
``remainingFraction`` per model group and window, which is inverted to "used".
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from ..model import ProviderUsage, UsageWindow
from .base import (
    CredentialReport,
    NotConfigured,
    ProviderError,
    clamp,
    display_path,
    find_string,
    load_json,
    num,
    parse_iso,
    request_json,
)

QUOTA_URL = "https://cloudcode-pa.googleapis.com/v1internal:retrieveUserQuotaSummary"
TOKEN_URL = "https://oauth2.googleapis.com/token"
TOKEN_FILE = Path.home() / ".gemini" / "antigravity-cli" / "antigravity-oauth-token"
ENV_VARS = ("ANTIGRAVITY_ACCESS_TOKEN",)

SIGN_IN_HINT = (
    "Open Antigravity (or run `agy` and `/usage`) once so it signs in, "
    'or add "token" to this provider in providers.json.'
)

BUCKET_LABELS = {
    "gemini-5h": "Gemini · 5h",
    "gemini-weekly": "Gemini · week",
    "3p-5h": "Claude/GPT · 5h",
    "3p-weekly": "Claude/GPT · week",
}


def _credential_path(config: dict) -> Path:
    return Path(os.path.expanduser(str(config.get("token_file") or TOKEN_FILE)))


def _session_with_source(config: dict) -> tuple[dict, str]:
    token = str(config.get("token") or "").strip()
    if token:
        return {"access_token": token}, "providers.json token"
    for variable in ENV_VARS:
        token = os.environ.get(variable, "").strip()
        if token:
            return {"access_token": token}, f"environment ({variable})"
    path = _credential_path(config)
    payload = load_json(path)
    if isinstance(payload, str) and payload.strip():
        return {"access_token": payload.strip()}, display_path(path)
    if isinstance(payload, dict):
        access = find_string(payload, ("access_token", "accessToken", "token"))
        session = {
            "access_token": access or "",
            "refresh_token": find_string(payload, ("refresh_token", "refreshToken")),
            "client_id": find_string(payload, ("client_id", "clientId")),
            "client_secret": find_string(payload, ("client_secret", "clientSecret")),
        }
        if session["access_token"] or (session["refresh_token"] and session["client_id"]):
            return session, display_path(path)
    raise NotConfigured("Antigravity is not signed in", SIGN_IN_HINT)


def _session(config: dict) -> dict:
    return _session_with_source(config)[0]


def diagnose(config: dict) -> CredentialReport:
    path = display_path(_credential_path(config))
    try:
        session, source = _session_with_source(config)
    except ProviderError as exc:
        return CredentialReport.from_error(exc, path)
    if session.get("access_token"):
        detail = "OAuth access token found"
        if session.get("refresh_token") and session.get("client_id"):
            detail += "; refresh token available"
        return CredentialReport("ready", source, detail)
    return CredentialReport(
        "ready",
        source,
        "OAuth refresh token found; a fresh access token will be requested",
    )


def _refresh(session: dict) -> str | None:
    if not session.get("refresh_token") or not session.get("client_id"):
        return None
    form = {
        "grant_type": "refresh_token",
        "refresh_token": session["refresh_token"],
        "client_id": session["client_id"],
    }
    if session.get("client_secret"):
        form["client_secret"] = session["client_secret"]
    request = urllib.request.Request(
        TOKEN_URL,
        data=urllib.parse.urlencode(form).encode("utf-8"),
        headers={
            "Content-Type": "application/x-www-form-urlencoded",
            "Accept": "application/json",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=12) as response:
            payload = json.loads(response.read().decode("utf-8", "replace"))
    except (urllib.error.HTTPError, urllib.error.URLError, OSError, ValueError):
        return None
    token = payload.get("access_token") if isinstance(payload, dict) else None
    return token.strip() if isinstance(token, str) and token.strip() else None


def _quota(access_token: str):
    return request_json(
        QUOTA_URL,
        method="POST",
        body={},
        headers={
            "Authorization": f"Bearer {access_token}",
            "User-Agent": "antigravity",
        },
    )


def _label(bucket: dict) -> str:
    bucket_id = str(bucket.get("bucketId") or "").strip()
    if bucket_id in BUCKET_LABELS:
        return BUCKET_LABELS[bucket_id]
    name = str(bucket.get("displayName") or "").strip()
    for suffix in (" Limit Remaining", " Remaining", " Limit"):
        if name.endswith(suffix):
            name = name[: -len(suffix)]
    return name or bucket_id or "Quota"


def parse(payload) -> ProviderUsage:
    if not isinstance(payload, dict):
        raise ProviderError("Unexpected Antigravity response", "Expected a JSON object.")
    body = payload.get("response") if isinstance(payload.get("response"), dict) else payload
    groups = body.get("groups")
    if not isinstance(groups, list):
        raise ProviderError("Antigravity returned no quota", "The response had no model groups.")

    windows: list[UsageWindow] = []
    seen: set[str] = set()
    for group in groups:
        if not isinstance(group, dict):
            continue
        buckets = group.get("buckets")
        if not isinstance(buckets, list):
            continue
        for bucket in buckets:
            if not isinstance(bucket, dict):
                continue
            remaining = num(bucket.get("remainingFraction"))
            if remaining is None or not 0.0 <= remaining <= 1.0:
                continue
            label = _label(bucket)
            if label in seen:
                continue
            seen.add(label)
            windows.append(
                UsageWindow(
                    label=label,
                    percent=clamp((1.0 - remaining) * 100.0),
                    resets_at=parse_iso(bucket.get("resetTime")),
                )
            )

    if not windows:
        raise ProviderError(
            "Antigravity returned no quota",
            "The response contained no buckets with a remaining fraction.",
        )
    plan = ""
    for source in (body, payload):
        value = source.get("plan")
        if isinstance(value, str) and value.strip():
            plan = value.strip()
            break
    return ProviderUsage(provider_id="", label="", plan=plan, windows=windows)


def fetch(config: dict) -> ProviderUsage:
    session = _session(config)
    if not session.get("access_token"):
        refreshed = _refresh(session)
        if not refreshed:
            raise NotConfigured("Antigravity sign-in expired", SIGN_IN_HINT)
        session["access_token"] = refreshed
    try:
        payload = _quota(session["access_token"])
    except ProviderError as exc:
        if not exc.auth_failed:
            raise
        refreshed = _refresh(session)
        if not refreshed:
            raise NotConfigured("Antigravity sign-in expired", SIGN_IN_HINT, status=exc.status) from None
        try:
            payload = _quota(refreshed)
        except ProviderError as retry_exc:
            if retry_exc.auth_failed:
                raise NotConfigured(
                    "Antigravity sign-in expired",
                    SIGN_IN_HINT,
                    status=retry_exc.status,
                ) from None
            raise
    return parse(payload)
