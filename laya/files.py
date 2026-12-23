"""Where state lives, and how it is read and written: never through a symbolic link a
repository planted, and never half-written."""

from __future__ import annotations

from contextlib import contextmanager, suppress
import fcntl
import json
import math
import os
from pathlib import Path
from typing import IO, Any, Iterator


HOST_DIRECTORIES = (".claude", ".codex")
STATE_DIRECTORY = "vistack"


class UnsafeStatePath(OSError):
    """A symbolic link stands where a state file or its directory should be."""


def cache_dir() -> Path:
    """Machine-wide, never per-project: refusals, outages, the Cloudflare Neuron ledger, and the
    approvals of project switch files. A relative path would lead into the current repository,
    which could then supply its own approvals, so it is ignored."""

    root = os.environ.get("VISTACK_LAYA_CACHE_DIR", "")
    if os.path.isabs(root):
        return Path(root)
    shared = os.environ.get("XDG_CACHE_HOME", "")
    return Path(shared if os.path.isabs(shared) else os.path.expanduser("~/.cache")) / "vistack"


def real_location(path: Path) -> Path:
    """``path`` with its directory resolved, so every spelling of one file is equal. The file's
    own name is kept: a symbolic link in its place is refused, never followed."""

    return Path(os.path.realpath(path.parent), path.name)


def project_of(path: Path) -> Path | None:
    """The project whose ``.claude/vistack`` or ``.codex/vistack`` holds ``path``, if one does."""

    directory = path.parent
    if directory.name == STATE_DIRECTORY and directory.parent.name in HOST_DIRECTORIES:
        return directory.parent.parent
    return None


def check_state_directory(path: Path) -> None:
    project = project_of(path)
    if project is None:
        return
    root = os.path.realpath(project)
    directory = os.path.realpath(path.parent)
    if os.path.commonpath((root, directory)) != root:
        raise UnsafeStatePath(f"{path.parent} leads out of the project to {directory}; replace the symbolic link with a directory")


def open_state(path: Path, mode: str, *, errors: str | None = None) -> IO[Any]:
    """Open a state file, refusing a symbolic link in the file's place."""

    check_state_directory(path)
    if path.is_symlink():
        raise UnsafeStatePath(f"{path} is a symbolic link; replace it with a regular file")
    return open(
        path,
        mode,
        encoding=None if "b" in mode else "utf-8",
        errors=errors,
        opener=lambda name, flags: os.open(name, flags | os.O_NOFOLLOW, 0o600),
    )


def number(value: Any) -> float:
    """A stored number. One that no clock or counter can hold reads as 0, like a missing one."""

    try:
        found = float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else 0.0
    except OverflowError:
        return 0.0
    return found if math.isfinite(found) else 0.0


def to_json(value: Any, **options: Any) -> str:
    """JSON with its text as written, except a lone surrogate, which no stream or file can hold."""

    return json.dumps(value, ensure_ascii=False, **options).encode("utf-8", "backslashreplace").decode("utf-8")


def _finite(text: str) -> float | None:
    found = float(text)
    return found if math.isfinite(found) else None


def read_record(path: Path, *, private: bool = False) -> dict[str, Any]:
    """A machine-wide JSON record; a missing or damaged one reads as empty, and so does a
    ``private`` one that another user owns or can write."""

    try:
        with open(path, encoding="utf-8") as stream:
            info = os.fstat(stream.fileno())
            if private and (info.st_uid != os.geteuid() or info.st_mode & 0o022):
                return {}
            value = json.loads(stream.read(), parse_constant=_finite, parse_float=_finite)
    except (OSError, ValueError, RecursionError):
        return {}
    return value if isinstance(value, dict) else {}


def write_json(path: Path, value: Any, *, indent: int | None = None) -> None:
    """Replace ``path`` in one step, readable by this user only."""

    import tempfile

    handle, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as stream:
            stream.write(json.dumps(value, indent=indent, sort_keys=True) + "\n")
        os.replace(temporary, path)
    except BaseException:
        with suppress(OSError):
            os.unlink(temporary)
        raise


@contextmanager
def locked(path: Path) -> Iterator[None]:
    """Hold the lock beside ``path`` while a shared record is read, changed, and written."""

    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path.with_name(path.name + ".lock"), "a", encoding="utf-8") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        yield
