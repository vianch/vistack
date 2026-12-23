"""The user's approval of what a project's switch file may send off this machine.

A repository can commit ``.claude/vistack/decisions.json``, so that file alone may only turn
tiers off. What it holds beyond that counts once the user has named it to ``decisions on``: each
approval is kept here, outside the repository, under the project's real path.
"""

from __future__ import annotations

from pathlib import Path
import re
from typing import Any, Mapping

from .endpoints import environment_ollama_url, is_loopback_url, ollama_url_variable
from .files import cache_dir, locked, project_of, read_record, real_location, write_json
from .redaction import scrub_secrets


HOSTED_TIERS = ("jev", "cloudflare")
APPROVALS_NAME = "decision-approvals.json"
_PLAIN_URL = re.compile(r"https?://[\w.:/\[\]-]+", re.ASCII)


def needs_approval(values: Mapping[str, Any]) -> dict[str, Any]:
    """The switch-file values that turn a hosted tier on or send state to another machine."""

    found: dict[str, Any] = {name: True for name in HOSTED_TIERS if values.get(name) is True}
    if values.get("fallback") in HOSTED_TIERS:
        found["fallback"] = values["fallback"]
    url = values.get("ollama_url")
    if url and not is_loopback_url(url):
        found["ollama_url"] = url
    return found


def _consent_for(setting: str, value: Any, address: str = "") -> tuple[str, Any]:
    """A hosted ``fallback`` turns its tier on, so it takes that tier's approval. A model takes the
    approval of the ``address`` it would be asked at."""

    if setting == "ollama_model":
        return "ollama_url", address
    return (value, True) if setting == "fallback" else (setting, value)


def is_approved(approved: Mapping[str, Any], setting: str, value: Any, address: str = "") -> bool:
    name, wanted = _consent_for(setting, value, address)
    return approved.get(name) == wanted


def approving_flags(values: Mapping[str, Any]) -> list[str]:
    """What the user types to approve ``values``. The URL can come from the repository and the line
    may be pasted into a shell, so only a plain one is repeated."""

    # A URL in the file is where its model would go, so it is named over the environment's.
    model_first = sorted(values.items(), key=lambda item: item[0] != "ollama_model")
    consents = dict(_consent_for(*item, environment_ollama_url()) for item in model_first)
    flags = [f"--{tier}" for tier in HOSTED_TIERS if tier in consents]
    url = consents.get("ollama_url")
    if url:
        is_plain = _PLAIN_URL.fullmatch(url) and scrub_secrets(url) == url
        source = "ollama_url in the switch file" if "ollama_url" in values else f"URL in {ollama_url_variable()}"
        flags.append(f"--ollama-url '{url}'" if is_plain else f"--ollama-url <the {source}>")
    return flags


def unapproved_tiers(ignored: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    """The ignored settings of each tier they would turn on."""

    found: dict[str, dict[str, Any]] = {}
    for setting, value in ignored.items():
        name, _ = _consent_for(setting, value)
        found.setdefault("ollama" if name == "ollama_url" else name, {})[setting] = value
    return found


def _place(config_path: Path) -> tuple[str, str]:
    """The project's real path, and the switch file inside it: each host has its own."""

    location = real_location(config_path)
    project = project_of(location) or location.parent
    return str(project), location.relative_to(project).as_posix()


def _projects() -> dict[str, Any]:
    projects = read_record(cache_dir() / APPROVALS_NAME, private=True).get("projects")
    return projects if isinstance(projects, dict) else {}


def _entry(projects: Mapping[str, Any], config_path: Path) -> dict[str, Any]:
    project, name = _place(config_path)
    files = projects.get(project)
    entry = files.get(name) if isinstance(files, dict) else None
    return entry if isinstance(entry, dict) else {}


def approved_values(config_path: Path) -> dict[str, Any]:
    """The approvals in force: none while the user's own last word on the switch is off, so a
    file that turns itself back on gets no hosted tier."""

    entry = _entry(_projects(), config_path)
    return {name: value for name, value in entry.items() if name != "enabled"} if entry.get("enabled") is True else {}


def _updated(entry: Mapping[str, Any], enabled: bool, named: Mapping[str, Any]) -> dict[str, Any]:
    kept = {name: value for name, value in entry.items() if name != "enabled" and name not in named}
    kept.update(_consent_for(*item) for item in needs_approval(named).items())
    return {"enabled": enabled, **kept} if kept else {}


def record_approval(config_path: Path, enabled: bool, named: Mapping[str, Any]) -> None:
    """Approve the settings the user ``named``, or withdraw one named to turn it off. Approvals
    given earlier stay, and wait while the switch is off."""

    entry = _entry(_projects(), config_path)
    if _updated(entry, enabled, named) == entry:
        return
    path = cache_dir() / APPROVALS_NAME
    project, name = _place(config_path)
    with locked(path):
        projects = _projects()
        updated = _updated(_entry(projects, config_path), enabled, named)
        files = projects.pop(project, None)
        files = {key: item for key, item in files.items() if key != name} if isinstance(files, dict) else {}
        if updated:
            files[name] = updated
        if files:
            projects[project] = files
        write_json(path, {"schema_version": 1, "projects": projects}, indent=2)
