"""providers.json loading, validation and atomic writes."""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path

from .options import default_options, normalise_options

APP_ROOT = Path(__file__).resolve().parent.parent

DEFAULT_PROVIDERS = [
    {"type": "freebuff", "label": "Freebuff"},
    {"type": "copilot", "label": "GitHub Copilot"},
    {"type": "claude", "label": "Claude"},
    {"type": "antigravity", "label": "Antigravity"},
    {"type": "codex", "label": "Codex"},
    {"type": "cursor", "label": "Cursor"},
]

DEFAULT_CONFIG = {
    "refresh_minutes": 5,
    "always_on_top": True,
    "options": default_options(),
    "providers": DEFAULT_PROVIDERS,
}


class ConfigError(Exception):
    pass


def config_path(explicit: str | None = None) -> Path:
    if explicit:
        return Path(explicit).expanduser()
    override = os.environ.get("CODEMODE_CONFIG", "").strip()
    if override:
        return Path(override).expanduser()
    return APP_ROOT / "providers.json"


def default_config() -> dict:
    return json.loads(json.dumps(DEFAULT_CONFIG))


def load_config(explicit: str | None = None) -> dict:
    path = config_path(explicit)
    if not path.exists():
        config = default_config()
        try:
            _write_atomic(path, config)
        except OSError:
            pass
        return config
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ConfigError(f"{path.name} is not valid JSON: {exc}") from None
    except OSError as exc:
        raise ConfigError(f"{path.name} could not be read: {exc}") from None
    return normalise(payload)


def normalise(payload) -> dict:
    if not isinstance(payload, dict):
        raise ConfigError("providers.json must contain a JSON object.")
    config = default_config()

    providers = payload.get("providers")
    if isinstance(providers, list):
        clean = []
        for entry in providers:
            if not isinstance(entry, dict) or not entry.get("type"):
                continue
            provider = dict(entry)
            provider["enabled"] = _as_bool(provider.get("enabled", True), True)
            clean.append(provider)
        config["providers"] = clean

    try:
        minutes = int(payload.get("refresh_minutes", config["refresh_minutes"]))
    except (TypeError, ValueError):
        minutes = config["refresh_minutes"]
    config["refresh_minutes"] = max(1, min(1440, minutes))
    config["always_on_top"] = _as_bool(payload.get("always_on_top", config["always_on_top"]), True)
    config["options"] = normalise_options(payload.get("options"))
    return config


def _as_bool(value, fallback: bool) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    if isinstance(value, str):
        return value.strip().lower() in ("1", "true", "yes", "on")
    return fallback


def update_config_file(path: str | Path, changes: dict) -> None:
    """Merge changes into the file on disk, preserving unknown keys/providers."""
    destination = Path(path).expanduser()
    raw = {}
    if destination.exists():
        try:
            raw = json.loads(destination.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise ConfigError(f"{destination.name} is not valid JSON: {exc}") from None
        except OSError as exc:
            raise ConfigError(f"{destination.name} could not be read: {exc}") from None
        if not isinstance(raw, dict):
            raise ConfigError(f"{destination.name} must contain a JSON object.")
    raw.update(changes)
    try:
        _write_atomic(destination, raw)
    except OSError as exc:
        raise ConfigError(f"{destination.name} could not be saved: {exc}") from None


def _write_atomic(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temporary = tempfile.mkstemp(
        dir=str(path.parent),
        prefix=f".{path.name}.",
        suffix=".tmp",
    )
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as stream:
            json.dump(payload, stream, ensure_ascii=False, indent=2)
            stream.write("\n")
        os.replace(temporary, path)
        temporary = ""
    finally:
        if temporary:
            try:
                os.unlink(temporary)
            except OSError:
                pass
