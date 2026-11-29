"""Credential diagnostics must be useful without making a network request."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from app.diagnostics import diagnose_config, format_diagnostics
from app.providers import fetch_provider

ENV_KEYS = (
    "FREEBUFF_TOKEN",
    "CODEBUFF_TOKEN",
    "GITHUB_COPILOT_TOKEN",
    "CLAUDE_CODE_OAUTH_TOKEN",
    "ANTHROPIC_OAUTH_TOKEN",
    "ANTIGRAVITY_ACCESS_TOKEN",
    "CODEX_ACCESS_TOKEN",
    "CHATGPT_ACCESS_TOKEN",
    "CODEX_ACCOUNT_ID",
    "CURSOR_SESSION_TOKEN",
    "CURSOR_ACCESS_TOKEN",
)


def clean_environment():
    return mock.patch.dict(os.environ, {key: "" for key in ENV_KEYS})


class DiagnosticsTests(unittest.TestCase):
    def test_all_builtin_adapters_accept_explicit_tokens(self):
        config = {
            "providers": [
                {"type": "freebuff", "token": "freebuff-secret-123456789"},
                {"type": "copilot", "token": "copilot-secret-123456789"},
                {"type": "claude", "token": "claude-secret-123456789"},
                {"type": "antigravity", "token": "antigravity-secret-123456789"},
                {
                    "type": "codex",
                    "token": "codex-secret-123456789",
                    "account_id": "account-1",
                },
                {"type": "cursor", "token": "cursor-secret-123456789"},
            ]
        }
        with clean_environment():
            reports = diagnose_config(config)
        self.assertEqual(len(reports), 6)
        self.assertTrue(all(report.status == "ready" for report in reports))
        self.assertTrue(all(report.source == "providers.json token" for report in reports))
        rendered = repr([report.as_dict() for report in reports])
        for secret in ("freebuff-secret", "copilot-secret", "claude-secret", "antigravity-secret", "codex-secret", "cursor-secret"):
            self.assertNotIn(secret, rendered)

    def test_missing_file_is_missing_not_an_error(self):
        with tempfile.TemporaryDirectory() as directory:
            config = {
                "providers": [
                    {
                        "type": "claude",
                        "token_file": str(Path(directory) / "not-there.json"),
                    }
                ]
            }
            with clean_environment():
                report = diagnose_config(config)[0]
        self.assertEqual(report.status, "missing")
        self.assertIn("not signed in", report.detail)
        self.assertIn("claude", report.hint)

    def test_malformed_file_is_reported_without_file_contents(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "auth.json"
            path.write_text("{ this is not json", encoding="utf-8")
            config = {"providers": [{"type": "codex", "token_file": str(path)}]}
            with clean_environment():
                report = diagnose_config(config)[0]
        self.assertEqual(report.status, "error")
        self.assertNotIn("this is not json", report.detail)

    def test_disabled_and_unknown_providers(self):
        config = {
            "providers": [
                {"type": "claude", "enabled": False},
                {"type": "mystery"},
                {"type": "http", "url": "http://127.0.0.1:9999/usage"},
                {"type": "command", "command": "printf '{}'"},
            ]
        }
        reports = diagnose_config(config)
        self.assertEqual([report.status for report in reports], ["disabled", "error", "not-applicable", "not-applicable"])
        self.assertIn("Unknown provider type", reports[1].detail)

    def test_diagnostics_do_not_call_the_network(self):
        config = {"providers": [{"type": "claude", "token_file": "/does/not/exist"}]}
        with clean_environment(), mock.patch("app.adapters.claude.request_json") as request:
            diagnose_config(config)
        request.assert_not_called()

    def test_format_summarises_ready_providers(self):
        config = {
            "providers": [
                {"type": "claude", "token": "secret"},
                {"type": "cursor", "token_file": "/does/not/exist"},
            ]
        }
        with clean_environment():
            text = format_diagnostics(diagnose_config(config))
        self.assertIn("1/2 providers have usable local credentials.", text)
        self.assertIn("Claude (claude)  [ready]", text)
        self.assertNotIn("secret", text)

    def test_unexpected_fetch_error_is_redacted(self):
        spec = {"type": "http", "id": "custom", "url": "https://example.test/usage"}
        with mock.patch("app.providers.TYPES", {"http": lambda _: (_ for _ in ()).throw(RuntimeError("token=super-secret-token-value"))}):
            usage = fetch_provider(spec)
        self.assertIn("Unexpected error", usage.error)
        self.assertNotIn("super-secret-token-value", usage.error)
        self.assertIn("--diagnose", usage.hint)


if __name__ == "__main__":
    unittest.main()
