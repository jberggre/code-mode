"""No-network credential diagnostics for the configured providers.

The report deliberately contains source names and paths, never token values.
Running it does not call a provider's usage endpoint, so it is safe in manual
Ping mode.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass

from .adapters import antigravity, claude, codex, copilot, cursor, custom, freebuff
from .adapters.base import CredentialReport, ProviderError, sanitize_detail
from .providers import make_id, provider_label

CHECKERS = {
    "freebuff": freebuff.diagnose,
    "copilot": copilot.diagnose,
    "claude": claude.diagnose,
    "antigravity": antigravity.diagnose,
    "codex": codex.diagnose,
    "cursor": cursor.diagnose,
    "http": custom.diagnose_http,
    "command": custom.diagnose_command,
}


@dataclass(frozen=True)
class ProviderDiagnostic:
    provider_id: str
    label: str
    kind: str
    status: str
    source: str
    detail: str = ""
    hint: str = ""

    def as_dict(self) -> dict:
        return asdict(self)


def diagnose_config(config: dict) -> list[ProviderDiagnostic]:
    diagnostics: list[ProviderDiagnostic] = []
    used: set[str] = set()
    for index, raw in enumerate(config.get("providers") or []):
        if not isinstance(raw, dict) or not raw.get("type"):
            continue
        spec = dict(raw)
        provider_id = make_id(spec, index, used)
        label = provider_label(spec)
        kind = str(spec.get("type") or "").strip().lower()
        if not spec.get("enabled", True):
            diagnostics.append(
                ProviderDiagnostic(
                    provider_id,
                    label,
                    kind,
                    "disabled",
                    "providers.json",
                    "This provider is disabled.",
                )
            )
            continue
        checker = CHECKERS.get(kind)
        if checker is None:
            diagnostics.append(
                ProviderDiagnostic(
                    provider_id,
                    label,
                    kind,
                    "error",
                    "providers.json",
                    f"Unknown provider type '{kind or '?'}'.",
                    "Use one of: " + ", ".join(sorted(CHECKERS)) + ".",
                )
            )
            continue
        try:
            report: CredentialReport = checker(spec)
        except ProviderError as exc:
            report = CredentialReport("error", "providers.json", exc.message, exc.hint)
        except Exception as exc:  # diagnostics must never take down the widget
            report = CredentialReport(
                "error",
                "providers.json",
                f"{type(exc).__name__}: {sanitize_detail(exc)}",
            )
        diagnostics.append(
            ProviderDiagnostic(
                provider_id,
                label,
                kind,
                report.status,
                sanitize_detail(report.source),
                sanitize_detail(report.detail),
                sanitize_detail(report.hint),
            )
        )
    return diagnostics


def hidden_provider_ids(diagnostics: list[ProviderDiagnostic]) -> set[str]:
    """Providers with no local credential, so they stay off the widget.

    A provider with a broken credential (``error``) or a disabled entry is
    handled elsewhere: errors deserve a card, disabled entries are already
    skipped by the enabled flag.
    """
    return {item.provider_id for item in diagnostics if item.status == "missing"}


def format_diagnostics(diagnostics: list[ProviderDiagnostic]) -> str:
    if not diagnostics:
        return "No providers are configured."
    lines: list[str] = []
    for item in diagnostics:
        lines.append(f"{item.label} ({item.provider_id})  [{item.status}]")
        lines.append(f"  source: {item.source}")
        if item.detail:
            lines.append(f"  {item.detail}")
        if item.hint:
            lines.append(f"  hint: {item.hint}")
        lines.append("")
    ready = sum(1 for item in diagnostics if item.status == "ready")
    lines.append(
        f"{ready}/{len(diagnostics)} providers have usable local credentials."
    )
    return "\n".join(lines).rstrip()
