"""Widget options: defaults, validation and per-provider overrides."""

from __future__ import annotations

MASCOT_STYLES = ("off", "cli", "random")
MASCOT_LABELS = {
    "off": "Off",
    "cli": "CLI mascots",
    "random": "Random critters",
}

DEFAULT_OPTIONS = {
    "auto_refresh": True,
    "mascots": "cli",
    "compact": False,
    "expand_on_hover": False,
    "collapse_on_leave": False,
    "transparent": False,
    "show_remaining": False,
    "hide_unlimited": False,
    "runway": True,
    "alerts": True,
    "alert_thresholds": [90, 100],
    "tray_badge": True,
    "tray_tooltip": True,
    "hide_on_fullscreen": True,
    "hotkey": False,
    "start_with_windows": False,
    "local_api": False,
    "local_api_port": 8787,
    "cache": True,
}

BOOL_KEYS = (
    "auto_refresh",
    "compact",
    "expand_on_hover",
    "collapse_on_leave",
    "transparent",
    "show_remaining",
    "hide_unlimited",
    "runway",
    "alerts",
    "tray_badge",
    "tray_tooltip",
    "hide_on_fullscreen",
    "hotkey",
    "start_with_windows",
    "local_api",
    "cache",
)

# Display choices a single provider may override in its own "options" object.
OVERRIDABLE = ("compact", "expand_on_hover", "show_remaining", "hide_unlimited")


def _as_bool(value, fallback: bool) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    if isinstance(value, str):
        return value.strip().lower() in ("1", "true", "yes", "on")
    return fallback


def _as_mascot_style(value, fallback: str) -> str:
    if isinstance(value, bool):
        return "cli" if value else "off"
    text = str(value or "").strip().lower()
    if text in ("off", "none", "no", "false", "0"):
        return "off"
    if text in ("random", "critters", "animals", "cute"):
        return "random"
    if text in ("cli", "mascots", "on", "true", "yes", "1"):
        return "cli"
    return fallback


def _as_int(value, fallback: int, low: int, high: int) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError):
        return fallback
    return max(low, min(high, number))


def default_options() -> dict:
    return {
        **DEFAULT_OPTIONS,
        "alert_thresholds": list(DEFAULT_OPTIONS["alert_thresholds"]),
    }


def normalise_options(raw) -> dict:
    options = default_options()
    if not isinstance(raw, dict):
        return options

    for key in BOOL_KEYS:
        if key in raw:
            options[key] = _as_bool(raw[key], options[key])

    thresholds = raw.get("alert_thresholds")
    if isinstance(thresholds, (list, tuple)):
        clean: list[int] = []
        for value in thresholds:
            try:
                level = int(value)
            except (TypeError, ValueError):
                continue
            if 1 <= level <= 100 and level not in clean:
                clean.append(level)
        if clean:
            options["alert_thresholds"] = sorted(clean)

    options["mascots"] = _as_mascot_style(raw.get("mascots", options["mascots"]), options["mascots"])
    options["local_api_port"] = _as_int(
        raw.get("local_api_port", options["local_api_port"]),
        options["local_api_port"],
        1024,
        65535,
    )
    return options


def options_for(config: dict, spec: dict | None = None) -> dict:
    options = normalise_options(config.get("options"))
    if isinstance(spec, dict):
        overrides = spec.get("options")
        if isinstance(overrides, dict):
            for key in OVERRIDABLE:
                if key in overrides:
                    options[key] = _as_bool(overrides[key], options[key])
    return options


def highest_threshold(percent: float | None, thresholds) -> int | None:
    if percent is None:
        return None
    crossed = [level for level in thresholds if percent >= level]
    return max(crossed) if crossed else None
