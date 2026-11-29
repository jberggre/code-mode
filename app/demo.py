"""Sample usage for ``--render`` (and for a screenshot without credentials)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from .model import ProviderUsage, UsageWindow


def demo_usages() -> list[ProviderUsage]:
    now = datetime.now(timezone.utc)
    return [
        ProviderUsage(
            "freebuff",
            "Freebuff",
            "Full access",
            [
                UsageWindow("Today", used=2, limit=6, unit="sessions", resets_at=now + timedelta(hours=5, minutes=12)),
                UsageWindow("5-day", used=7, limit=30, unit="sessions"),
                UsageWindow("Plan period", used=18, limit=120, unit="sessions", resets_at=now + timedelta(days=12, hours=3)),
                UsageWindow("Premium today", used=1, limit=6, unit="sessions", resets_at=now + timedelta(hours=5, minutes=12)),
            ],
        ),
        ProviderUsage(
            "copilot",
            "GitHub Copilot",
            "Copilot Pro",
            [
                UsageWindow("Premium requests", used=186, limit=300, unit="credits", resets_at=now + timedelta(days=9, hours=4)),
                UsageWindow("Chat", unlimited=True),
                UsageWindow("Completions", unlimited=True),
            ],
        ),
        ProviderUsage(
            "claude",
            "Claude",
            "",
            [
                UsageWindow("Session · 5h", percent=43, resets_at=now + timedelta(hours=2, minutes=41)),
                UsageWindow("Week", percent=61, resets_at=now + timedelta(days=4, hours=7)),
            ],
        ),
        ProviderUsage(
            "antigravity",
            "Antigravity",
            "Google AI Pro",
            [
                UsageWindow("Gemini · 5h", percent=43, resets_at=now + timedelta(hours=3, minutes=5)),
                UsageWindow("Gemini · week", percent=8, resets_at=now + timedelta(days=5, hours=2)),
                UsageWindow("Claude/GPT · 5h", percent=75, resets_at=now + timedelta(hours=3, minutes=5)),
                UsageWindow("Claude/GPT · week", percent=0, resets_at=now + timedelta(days=5, hours=2)),
            ],
        ),
        ProviderUsage(
            "codex",
            "Codex",
            "Plus",
            [
                UsageWindow("Weekly", percent=34, resets_at=now + timedelta(days=6, hours=3)),
                UsageWindow("5-hour", percent=7, resets_at=now + timedelta(hours=4, minutes=12)),
            ],
        ),
        ProviderUsage(
            "cursor",
            "Cursor",
            "Pro",
            [
                UsageWindow("Total usage", percent=42, resets_at=now + timedelta(days=18)),
                UsageWindow("Auto usage", percent=31),
                UsageWindow("API usage", percent=58),
            ],
        ),
    ]
