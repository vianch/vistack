"""Building the refinement tiers from settings. A tier that cannot run says why on every fork
instead of failing the engine."""

from __future__ import annotations

import os
import signal
import threading
from typing import Any, Callable, Mapping

from .config import TRUE_VALUES
from .errors import InferenceTimeout, LayaUnavailable


def is_on(value: str | None) -> bool:
    return (value or "").strip().lower() in TRUE_VALUES


def positive_int(value: Any) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) and value > 0 else None


def model_setting(explicit: str | None, variable: str) -> str | None:
    """An explicit ``none`` or empty value turns the tier off even when the environment names a
    model, so a project's switch file can opt out of a machine-wide setting."""

    value = (os.environ.get(variable) if explicit is None else explicit) or ""
    return None if value.strip().lower() in {"", "none"} else value.strip()


def milliseconds(explicit: int | None, variable: str, name: str) -> int | None:
    if explicit is None:
        raw = os.environ.get(variable, "").strip()
        try:
            explicit = int(raw) if raw else None
        except ValueError:
            raise ValueError(f"{variable} must be a whole number of milliseconds") from None
        name = variable
    if explicit is not None and explicit <= 0:
        raise ValueError(f"{name} must be positive")
    return explicit


def unit_interval(explicit: float | None, variable: str, name: str) -> float | None:
    if explicit is None:
        raw = os.environ.get(variable, "").strip()
        try:
            explicit = float(raw) if raw else None
        except ValueError:
            raise ValueError(f"{variable} must be a number between 0 and 1") from None
        name = variable
    if explicit is not None and not 0.0 <= explicit <= 1.0:
        raise ValueError(f"{name} must be between 0 and 1")
    return explicit


def tolerant(read: Callable[..., Any], explicit: Any, variable: str, name: str) -> tuple[Any, str | None]:
    """A setting, or why its variable is unusable. A wrong explicit argument still raises."""

    try:
        return read(explicit, variable, name), None
    except ValueError as exc:
        if explicit is not None:
            raise
        return None, str(exc)


def predict_within(
    timeout_ms: int,
    backend: Any,
    state: Mapping[str, Any],
    questions: Mapping[str, Mapping[str, Any]],
) -> dict[str, Any]:
    """One prediction inside the backend's own budget, or the engine's when it declares none;
    0 sets no limit."""

    # Model load is a one-time cost. Charging it to the per-call budget would time out
    # the first request, discard the half-loaded model, and repeat on every request.
    warm = getattr(backend, "warm", None)
    if callable(warm):
        warm()
    if (
        timeout_ms == 0
        or not hasattr(signal, "SIGALRM")
        or threading.current_thread() is not threading.main_thread()
    ):
        return backend.predict(state, questions)
    # A backend that declares its own budget (Ollama) is timed by it, so the engine default
    # cannot kill a call the backend was built to wait for.
    budget_ms = positive_int(getattr(backend, "timeout_ms", None)) or timeout_ms

    def alarm_handler(_signum: int, _frame: Any) -> None:
        raise InferenceTimeout(f"inference exceeded {budget_ms} ms")

    previous_handler = signal.getsignal(signal.SIGALRM)
    previous_timer = signal.setitimer(signal.ITIMER_REAL, 0)
    signal.signal(signal.SIGALRM, alarm_handler)
    signal.setitimer(signal.ITIMER_REAL, budget_ms / 1000.0)
    try:
        return backend.predict(state, questions)
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, previous_handler)
        if previous_timer[0] > 0:
            signal.setitimer(signal.ITIMER_REAL, previous_timer[0], previous_timer[1])


def floor_of(backend: Any) -> float | None:
    value = getattr(backend, "min_confidence", None)
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else None


class UnavailableTier:
    """A configured backend that cannot run; every call falls through to the next tier."""

    def __init__(self, reason: str) -> None:
        self.reason = reason

    def predict(self, state: Mapping[str, Any], questions: Mapping[str, Mapping[str, Any]]) -> dict[str, Any]:
        raise LayaUnavailable(self.reason)


# The HTTP adapters are imported only when configured, so the default deterministic path does
# not pay for urllib at startup.
def jev_tier(*, model: str | None, timeout_ms: int) -> Any:
    from .system_one import JevBackend, jev_api_key

    key = jev_api_key()
    if not key:
        return UnavailableTier("Jev is enabled but neither TYPESAFE_API_KEY nor TYPESAFE_KEY is set")
    return JevBackend(api_key=key, model=model, timeout_ms=timeout_ms)


def cloudflare_tier(*, timeout_ms: int | None) -> Any:
    from .cloudflare import DEFAULT_TIMEOUT_MS, cloudflare_credentials, daily_cap, missing_credentials
    from .system_one import CloudflareBackend

    token, account = cloudflare_credentials()
    if not token or not account:
        return UnavailableTier(f"Cloudflare is enabled but {missing_credentials(token, account)}")
    # A mistyped variable turns the tier off with the reason rather than failing the engine.
    try:
        cap = daily_cap()
        budget_ms = milliseconds(timeout_ms, "VISTACK_LAYA_CLOUDFLARE_TIMEOUT_MS", "cloudflare_timeout_ms") or DEFAULT_TIMEOUT_MS
    except ValueError as exc:
        return UnavailableTier(str(exc))
    return CloudflareBackend(api_token=token, account_id=account, cap=cap, timeout_ms=budget_ms)


def ollama_tier(model: str, *, url: str | None, keep_alive: str | None, timeout_ms: int, min_confidence: float | None) -> Any:
    from .system_one import OllamaBackend

    try:
        return OllamaBackend(model, url=url, keep_alive=keep_alive, timeout_ms=timeout_ms, min_confidence=min_confidence)
    except LayaUnavailable as exc:
        # An old switch file or shell can still name an unsupported model; the tier reports why
        # on every fork instead of failing the engine.
        return UnavailableTier(str(exc))
