"""Default-on local decision-engine settings and the explicit on/off switch."""

from __future__ import annotations

from dataclasses import dataclass, field
import json
from pathlib import Path
import os
from typing import Any, Mapping

from .approvals import approved_values, is_approved, needs_approval, record_approval
from .endpoints import environment_ollama_url, is_loopback_url
from .files import cache_dir as cache_dir, check_state_directory, open_state, write_json
from .redaction import scrub_secrets


CODEX_STATE_ROOT = ".codex/vistack"
CONFIG_NAME = "decisions.json"
# The switch file's name before 0.23.0: read while no decisions.json exists beside it, and
# removed when the switch is next written.
LEGACY_CONFIG_NAME = "laya.json"
FALSE_VALUES = {"0", "false", "off", "no", "disabled"}
TRUE_VALUES = {"1", "true", "on", "yes", "enabled"}
FALLBACKS = ("none", "jev", "cloudflare")
CONSULT_MODES = ("split", "always")
CHOICE_FIELDS = {"fallback": FALLBACKS, "consult": CONSULT_MODES}
STRING_FIELDS = {
    "fallback": "VISTACK_LAYA_FALLBACK",
    "jev_model": "VISTACK_LAYA_JEV_MODEL",
    "ollama_model": "VISTACK_LAYA_OLLAMA_MODEL",
    "ollama_url": "VISTACK_LAYA_OLLAMA_URL",
    "ollama_keep_alive": "VISTACK_LAYA_OLLAMA_KEEP_ALIVE",
    "consult": "VISTACK_LAYA_CONSULT",
}
# Every switch-file key and every VISTACK_LAYA_ variable the package reads. Anything else is
# left over from a removed tier: it is ignored, reported by ``decisions status``, and dropped
# when the switch file is rewritten.
BOOLEAN_FIELDS = {"jev": "VISTACK_LAYA_JEV", "cloudflare": "VISTACK_LAYA_CLOUDFLARE"}
KNOWN_FIELDS = frozenset({*STRING_FIELDS, *BOOLEAN_FIELDS, "enabled", "schema_version"})
ENV_PREFIX = "VISTACK_LAYA_"
KNOWN_ENV = frozenset(
    {
        *STRING_FIELDS.values(),
        *BOOLEAN_FIELDS.values(),
        "VISTACK_LAYA_CACHE_DIR",
        "VISTACK_LAYA_CLOUDFLARE_DAILY_NEURONS",
        "VISTACK_LAYA_CLOUDFLARE_TIMEOUT_MS",
        "VISTACK_LAYA_ENABLED",
        "VISTACK_LAYA_OLLAMA_MIN_CONFIDENCE",
        "VISTACK_LAYA_OLLAMA_TIMEOUT_MS",
    }
)


def state_root() -> str:
    """Use the launcher override or infer the host from the current shell."""

    host = os.environ.get("VISTACK_HOST")
    if host == "claude":
        return ".claude/vistack"
    if host == "codex" or os.environ.get("CODEX_THREAD_ID"):
        return CODEX_STATE_ROOT
    return ".claude/vistack" if os.environ.get("CLAUDECODE") == "1" else CODEX_STATE_ROOT


def default_config_path() -> str:
    return f"{state_root()}/{CONFIG_NAME}"


def default_history_path() -> str:
    return f"{state_root()}/decision-history.jsonl"


def _earlier_name(path: Path) -> Path | None:
    """The same switch under its pre-0.23.0 name, when only that file exists."""

    legacy = path.with_name(LEGACY_CONFIG_NAME)
    return legacy if path.name == CONFIG_NAME and not os.path.lexists(path) and os.path.lexists(legacy) else None


def resolve_config_path(path: str | Path | None = None) -> Path:
    """An explicit path wins. Otherwise the host's path, or the Codex-root file written before
    the Claude root existed, so an earlier ``decisions off`` keeps holding. Each is also found
    under its earlier name, ``laya.json``."""

    if path is not None:
        explicit = Path(path)
        return _earlier_name(explicit) or explicit
    host = Path(default_config_path())
    candidates = (host,) if host.parent == Path(CODEX_STATE_ROOT) else (host, Path(CODEX_STATE_ROOT) / CONFIG_NAME)
    for candidate in candidates:
        found = candidate if os.path.lexists(candidate) else _earlier_name(candidate)
        if found is not None:
            return found
    return host


@dataclass(frozen=True)
class Settings:
    enabled: bool = True
    fallback: str | None = None
    jev: bool | None = None
    jev_model: str | None = None
    cloudflare: bool | None = None
    # ``none`` is kept as written: it is how a project turns off a model the environment names.
    ollama_model: str | None = None
    ollama_url: str | None = None
    ollama_keep_alive: str | None = None
    consult: str | None = None
    source: str = "default"
    obsolete_fields: tuple[str, ...] = ()
    obsolete_env: tuple[str, ...] = ()
    # Switch-file values that need the user's approval (``laya.approvals``): those it covers, and
    # those ignored because it does not.
    approved: Mapping[str, Any] = field(default_factory=dict)
    ignored: Mapping[str, Any] = field(default_factory=dict)
    problem: str | None = None


def _env_flag(name: str) -> bool | None:
    value = os.environ.get(name, "").strip().lower()
    if value in TRUE_VALUES:
        return True
    if value in FALSE_VALUES:
        return False
    return None


def obsolete_env() -> tuple[str, ...]:
    return tuple(sorted(name for name, value in os.environ.items() if name.startswith(ENV_PREFIX) and name not in KNOWN_ENV and value.strip()))


def choice_error(name: str, value: str | None) -> str | None:
    choices = CHOICE_FIELDS[name]
    return None if not value or value in choices else f"{name} must be one of: {', '.join(choices)}; got {value!r}"


def environment_choice(name: str) -> tuple[str | None, str | None]:
    """A choice the environment makes, or why it cannot be used."""

    value = os.environ.get(STRING_FIELDS[name]) or None
    error = choice_error(name, value)
    return (None, f"{STRING_FIELDS[name]}: {error}") if error else (value, None)


def _environment_fields() -> dict[str, Any]:
    fields: dict[str, Any] = {name: os.environ.get(variable) or None for name, variable in STRING_FIELDS.items()}
    fields.update({name: _env_flag(variable) for name, variable in BOOLEAN_FIELDS.items()})
    fields.update({name: environment_choice(name)[0] for name in CHOICE_FIELDS})
    fields["obsolete_env"] = obsolete_env()
    return fields


def _field_error(name: str, value: Any) -> str | None:
    if name == "enabled":
        return None if isinstance(value, bool) else "enabled must be boolean"
    if name in BOOLEAN_FIELDS:
        return None if value is None or isinstance(value, bool) else f"{name} must be boolean"
    if name in STRING_FIELDS:
        if value is not None and not isinstance(value, str):
            return f"{name} must be a string"
        return choice_error(name, value) if name in CHOICE_FIELDS else None
    return None


def _read_switch(path: Path) -> dict[str, Any] | None:
    try:
        with open_state(path, "r") as stream:
            value = json.loads(stream.read())
    except FileNotFoundError:
        return None
    except (ValueError, RecursionError) as exc:
        raise ValueError(f"{path} is not valid JSON ({exc}); fix or delete it, then run `decisions on`") from exc
    if not isinstance(value, dict):
        raise ValueError(f"Laya config must be a JSON object: {path}")
    return value


def _names_model(value: Any) -> bool:
    return (value or "").strip().lower() not in {"", "none"}


def read_settings(path: str | Path | None = None, *, typed_url: str | None = None) -> Settings:
    """Read project settings over the environment. A missing file means enabled by default.
    ``typed_url`` is an Ollama server the user named for this command."""

    fields = _environment_fields()
    if _env_flag("VISTACK_LAYA_ENABLED") is False:
        return Settings(enabled=False, source="environment", **fields)
    config_path = resolve_config_path(path)
    value = _read_switch(config_path)
    if value is None:
        return Settings(enabled=True, source="default", **fields)
    for name, item in value.items():
        error = _field_error(name, item)
        if error:
            raise ValueError(f"Laya config {error}: {config_path}")
    enabled = value.get("enabled", True)
    needed = needs_approval(value)
    granted = approved_values(config_path) if needed else {}
    approved = {name: item for name, item in needed.items() if is_approved(granted, name, item)}
    ignored = {name: item for name, item in needed.items() if name not in approved and fields[name] != item}
    model = value.get("ollama_model")
    if _names_model(model) and model != fields["ollama_model"] and not typed_url:
        # ``OLLAMA_HOST`` was set for the user's own use, not to receive this repository's text.
        address = (None if "ollama_url" in ignored else value.get("ollama_url")) or environment_ollama_url()
        if not is_loopback_url(address):
            covered = is_approved(granted or approved_values(config_path), "ollama_model", model, address)
            (approved if covered else ignored)["ollama_model"] = model
    if not enabled:
        # Nothing runs while the switch is off, so the stored choices show as written. The URL is
        # still withheld: ``decisions status`` contacts it.
        ignored = {name: item for name, item in ignored.items() if name == "ollama_url"}
    fields.update({name: value[name] for name in (*STRING_FIELDS, *BOOLEAN_FIELDS) if name in value and name not in ignored})
    return Settings(
        enabled=enabled,
        source=str(config_path),
        obsolete_fields=tuple(sorted(key for key in value if key not in KNOWN_FIELDS)),
        approved=approved,
        ignored=ignored if enabled else {},
        **fields,
    )


def usable_settings(path: str | Path | None = None, *, typed_url: str | None = None) -> Settings:
    """``read_settings`` for a fork, which bad settings must not crash: every tier is off, and
    ``problem`` says why."""

    try:
        return read_settings(path, typed_url=typed_url)
    except (OSError, ValueError) as exc:
        return Settings(enabled=False, source=str(resolve_config_path(path)), obsolete_env=obsolete_env(), problem=scrub_secrets(str(exc)))


def write_enabled(path: str | Path | None, enabled: bool, **updates: Any) -> Path:
    """Flip the switch, and set any setting given, keeping the other known fields. Only the
    settings given are approved; what the file already named stays as it was."""

    unknown = sorted(set(updates) - KNOWN_FIELDS)
    if unknown:
        raise ValueError(f"unknown Laya setting: {', '.join(unknown)}")
    source = resolve_config_path(path)
    config_path = Path(path) if path is not None else Path(default_config_path())
    check_state_directory(config_path)
    found = _read_switch(source) or {}
    existing = {key: item for key, item in found.items() if key in KNOWN_FIELDS and _field_error(key, item) is None}
    named = {key: item for key, item in updates.items() if item is not None}
    existing.update(named)
    existing.update({"schema_version": 1, "enabled": enabled})
    config_path.parent.mkdir(parents=True, exist_ok=True)
    if enabled:
        record_approval(config_path, True, named)
    write_json(config_path, existing, indent=2)
    if not enabled:
        record_approval(config_path, False, named)
    if source.name == LEGACY_CONFIG_NAME and source != config_path and source.parent == config_path.parent:
        source.unlink(missing_ok=True)
    return config_path
