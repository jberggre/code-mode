"""Tests for options, cache/snapshot, config writes and the local API."""

from __future__ import annotations

import json
import tempfile
import unittest
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

from app.config import ConfigError, normalise, update_config_file
from app.localapi import UsageServer
from app.model import ProviderUsage, UsageWindow, window_detail, window_value
from app.options import highest_threshold, normalise_options, options_for
from app.state import UsageCache, snapshot_payload, usage_text


def sample_usage(provider_id: str = "claude") -> ProviderUsage:
    reset = datetime.now(timezone.utc) + timedelta(hours=2)
    return ProviderUsage(
        provider_id=provider_id,
        label="Claude",
        plan="Max",
        windows=[
            UsageWindow("Week", used=3, limit=10, unit="sessions", resets_at=reset),
            UsageWindow("Percent only", percent=62.5),
        ],
    )


class OptionsTests(unittest.TestCase):
    def test_defaults_and_string_bools(self):
        options = normalise_options({"compact": "true", "alerts": "off", "local_api_port": 7})
        self.assertTrue(options["compact"])
        self.assertFalse(options["alerts"])
        self.assertTrue(options["auto_refresh"])
        self.assertTrue(options["runway"])
        self.assertEqual(options["local_api_port"], 1024)
        self.assertFalse(normalise_options({"auto_refresh": "off"})["auto_refresh"])
        self.assertFalse(normalise_options({"runway": "false"})["runway"])
        self.assertEqual(options["mascots"], "cli")
        self.assertEqual(normalise_options({"mascots": "random"})["mascots"], "random")
        self.assertEqual(normalise_options({"mascots": False})["mascots"], "off")

    def test_thresholds_are_sorted_deduplicated_and_bounded(self):
        options = normalise_options({"alert_thresholds": [100, 80, "80", 0, 250, "x"]})
        self.assertEqual(options["alert_thresholds"], [80, 100])

    def test_invalid_options_fall_back(self):
        options = normalise_options("not a dict")
        self.assertFalse(options["compact"])
        self.assertEqual(options["alert_thresholds"], [90, 100])

    def test_provider_overrides_only_display_keys(self):
        config = {"options": {"compact": False, "show_remaining": False, "alerts": False}}
        spec = {"options": {"compact": True, "show_remaining": True, "alerts": True}}
        options = options_for(config, spec)
        self.assertTrue(options["compact"])
        self.assertTrue(options["show_remaining"])
        self.assertFalse(options["alerts"])

    def test_highest_threshold(self):
        self.assertEqual(highest_threshold(94, [80, 90, 100]), 90)
        self.assertIsNone(highest_threshold(50, [80, 90]))
        self.assertIsNone(highest_threshold(None, [80]))


class RemainingFormattingTests(unittest.TestCase):
    def test_counts_and_percent(self):
        window = UsageWindow("Week", used=3, limit=10, unit="hours")
        self.assertEqual(window_value(window), "3 hours / 10 hours")
        self.assertEqual(window_value(window, remaining=True), "7 / 10 hours left")
        self.assertEqual(window.remaining_percent(), 70.0)
        self.assertIn("70% left", window_detail(window, remaining=True))

    def test_dollar_unit(self):
        window = UsageWindow("Extra", used=12.5, limit=50, unit="$")
        self.assertEqual(window_value(window, remaining=True), "$37.50 / $50.00 left")

    def test_percent_only_remaining(self):
        window = UsageWindow("Week", percent=62.5)
        self.assertEqual(window_value(window, remaining=True), "38% left")


class CacheTests(unittest.TestCase):
    def test_round_trip(self):
        with tempfile.TemporaryDirectory() as directory:
            cache = UsageCache(Path(directory) / "cache.json")
            usage = sample_usage()
            self.assertTrue(cache.save({usage.provider_id: usage}))
            loaded = cache.load()
            self.assertIn("claude", loaded)
            restored = loaded["claude"]
            self.assertTrue(restored.from_cache)
            self.assertIsNotNone(restored.captured_at)
            self.assertEqual(len(restored.windows), 2)
            self.assertAlmostEqual(restored.windows[0].limit, 10)
            self.assertEqual(restored.windows[0].unit, "sessions")
            self.assertIsNotNone(restored.windows[0].resets_at)

    def test_errors_are_not_cached(self):
        with tempfile.TemporaryDirectory() as directory:
            cache = UsageCache(Path(directory) / "cache.json")
            failed = ProviderUsage("x", "X", error="boom")
            cache.save({"x": failed})
            self.assertEqual(cache.load(), {})

    def test_snapshot_shape(self):
        payload = snapshot_payload([sample_usage()])
        self.assertEqual(payload["app"], "CodeMode")
        self.assertEqual(payload["providers"][0]["provider_id"], "claude")
        self.assertEqual(len(payload["providers"][0]["windows"]), 2)

    def test_usage_text(self):
        text = usage_text(sample_usage(), remaining=True)
        self.assertIn("Claude · Max", text)
        self.assertIn("7 / 10 sessions left", text)


class LocalApiTests(unittest.TestCase):
    def test_serves_snapshot_and_404(self):
        server = UsageServer(lambda: snapshot_payload([sample_usage()]))
        port = server.start(0)
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/usage.json", timeout=5) as response:
                payload = json.loads(response.read().decode("utf-8"))
                self.assertEqual(response.status, 200)
                self.assertEqual(payload["providers"][0]["provider_id"], "claude")
            with self.assertRaises(urllib.error.HTTPError) as caught:
                urllib.request.urlopen(f"http://127.0.0.1:{port}/nope", timeout=5)
            self.assertEqual(caught.exception.code, 404)
        finally:
            server.stop()
        self.assertFalse(server.running)


class ConfigTests(unittest.TestCase):
    def test_normalise_reads_options(self):
        config = normalise({"options": {"compact": True}, "providers": []})
        self.assertTrue(config["options"]["compact"])
        self.assertEqual(config["refresh_minutes"], 5)

    def test_update_preserves_unknown_keys_and_providers(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "providers.json"
            path.write_text(
                json.dumps({"custom": 1, "providers": [{"type": "claude", "label": "Mine"}]}),
                encoding="utf-8",
            )
            update_config_file(path, {"options": {"compact": True}})
            payload = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(payload["custom"], 1)
            self.assertEqual(payload["providers"][0]["label"], "Mine")
            self.assertTrue(payload["options"]["compact"])

    def test_invalid_json_is_reported(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "providers.json"
            path.write_text("{ nope", encoding="utf-8")
            with self.assertRaises(ConfigError):
                update_config_file(path, {"options": {}})


if __name__ == "__main__":
    unittest.main()
