"""Where a tier's server is, and how it is reached. urllib is imported only when needed: the
deterministic path asks these questions without sending anything."""

from __future__ import annotations

import os
import re
from typing import Any


OLLAMA_URL = "http://127.0.0.1:11434"
OLLAMA_PORT = 11434
_LOOPBACK_URL = re.compile(
    r"https?://(?:localhost|127(?:\.(?:25[0-5]|2[0-4]\d|1?\d?\d)){3}|\[::1\])(?::\d{1,5})?(?:/[^\s\\@]*)?", re.I | re.ASCII
)


def is_loopback_url(url: str) -> bool:
    """Only a spelling that cannot name another machine; anything unusual needs approval."""

    return _LOOPBACK_URL.fullmatch(url) is not None


def open_url(request: Any, *, timeout: float | None) -> Any:
    """``urlopen``, except that a server on this machine is called directly. urllib sends a loopback
    request to ``http_proxy`` too unless ``no_proxy`` lists it."""

    from urllib.request import ProxyHandler, build_opener

    handlers = [ProxyHandler({})] if is_loopback_url(request.full_url) else []
    return build_opener(*handlers).open(request, timeout=timeout)


def default_ollama_url() -> str:
    """``OLLAMA_HOST`` read the way the Ollama CLI reads it: a bare ``host[:port]`` is HTTP on
    port 11434, and a missing or bind-all host is dialled as loopback. An address that cannot be
    read is left for the request to reject, with the URL in its message."""

    value = os.environ.get("OLLAMA_HOST", "").strip()
    if not value:
        return OLLAMA_URL
    from urllib.parse import urlsplit, urlunsplit

    bare = "://" not in value
    if bare:
        value = f"http://{value}"
    try:
        parts = urlsplit(value)
        port = parts.port or (OLLAMA_PORT if bare else None)
    except ValueError:
        return value.rstrip("/")
    host = {None: "127.0.0.1", "0.0.0.0": "127.0.0.1", "::": "[::1]"}.get(parts.hostname)
    if host:
        parts = parts._replace(netloc=host + (f":{port}" if port else ""))
    elif bare and parts.port is None:
        parts = parts._replace(netloc=f"{parts.netloc.rstrip(':')}:{port}")
    return urlunsplit(parts).rstrip("/")


def ollama_url_variable() -> str:
    return "VISTACK_LAYA_OLLAMA_URL" if os.environ.get("VISTACK_LAYA_OLLAMA_URL") else "OLLAMA_HOST"


def environment_ollama_url() -> str:
    """The server the user's own environment names, which is not always this machine."""

    return os.environ.get("VISTACK_LAYA_OLLAMA_URL") or default_ollama_url()
