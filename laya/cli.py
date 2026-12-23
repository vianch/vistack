"""Command-line entry points for the local decision engine."""

from __future__ import annotations

import argparse
from dataclasses import replace
import json
from pathlib import Path
import sys
from typing import Any, Mapping

from .approvals import approving_flags, unapproved_tiers
from .endpoints import ollama_url_variable
from .engine import BACKENDS, CONSULT_MODES, FALLBACKS, DecisionEngine
from .config import Settings, default_config_path, default_history_path, read_settings, resolve_config_path, usable_settings, write_enabled
from .feedback import feedback, fork_summary
from .files import cache_dir, real_location, to_json
from .history import HistoryStore
from .ollama_models import OLLAMA_MODELS, describe, supported_ollama_model, unsupported_reason
from .outages import OUTAGES_NAME, Outages
from .redaction import redact, scrub_secrets
from .schema import DECISION_TYPES, OPEN_ACTION_TYPES
from .server import serve


CLOUDFLARE_HELP = (
    "opt into Cloudflare Workers AI clef-flash (CLOUDFLARE_API_TOKEN, CLOUDFLARE_ACCOUNT_ID), "
    "held under the free daily Neurons by VISTACK_LAYA_CLOUDFLARE_DAILY_NEURONS, default 9000"
)
OLLAMA_MODEL_HELP = (
    "local Ollama decision model, or none to turn the tier off. Supported: "
    + "; ".join(describe(model) for model in OLLAMA_MODELS.values())
)


def ollama_model_argument(value: str) -> str:
    """An argparse type: a supported tag or ``none``, as typed; anything else names the fix."""

    if value.strip().lower() == "none" or supported_ollama_model(value):
        return value.strip()
    raise argparse.ArgumentTypeError(unsupported_reason(value))


def _history(args: argparse.Namespace) -> str:
    return args.history or default_history_path()


def _outages() -> Outages:
    return Outages(cache_dir() / OUTAGES_NAME)


def _engine(args: argparse.Namespace) -> DecisionEngine:
    settings = usable_settings(args.config, typed_url=args.ollama_url)
    enabled = settings.enabled and not args.disable_laya
    return DecisionEngine(
        backend=args.backend if enabled else "deterministic",
        jev=settings.jev if args.jev is None else args.jev,
        jev_model=args.jev_model or settings.jev_model,
        cloudflare=settings.cloudflare if args.cloudflare is None else args.cloudflare,
        ollama_model=args.ollama_model or settings.ollama_model,
        ollama_url=args.ollama_url or settings.ollama_url,
        ollama_keep_alive=args.ollama_keep_alive or settings.ollama_keep_alive,
        ollama_timeout_ms=args.ollama_timeout_ms,
        ollama_min_confidence=args.ollama_min_confidence,
        consult=args.consult or settings.consult,
        fallback=args.fallback or settings.fallback,
        min_confidence=args.min_confidence,
        timeout_ms=args.timeout_ms,
        history_path=None if args.no_history else _history(args),
        outages=_outages(),
        settings_problem=settings.problem,
        unapproved={
            tier: f"not approved for this project; run `{_approving_command(ignored, args.config)}`"
            for tier, ignored in unapproved_tiers(settings.ignored).items()
            if enabled and getattr(args, tier, None) is not False
        },
    )


def _json_context(args: argparse.Namespace) -> dict:
    value = json.loads(Path(args.context).read_text(encoding="utf-8")) if args.context else json.loads(sys.stdin.read())
    if not isinstance(value, dict):
        raise ValueError("context must be a JSON object")
    value.setdefault("decision_type", args.decision_type)
    return value


def _require_options(decision_type: str, context: dict) -> None:
    """Exit with a usage error when an option-choosing decision type has no candidates to choose from."""

    if decision_type not in OPEN_ACTION_TYPES:
        return
    if context.get("available_actions", []) != []:
        return
    example = {"available_actions": ["<option one>", "<option two>"], "task": {"request": "<the request>"}}
    print(
        f"vistack-decision: {decision_type} chooses among candidates you supply; "
        f'pass "available_actions" in the context JSON, e.g. {json.dumps(example)}',
        file=sys.stderr,
    )
    sys.exit(2)


def _add_runtime_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--backend", choices=BACKENDS, default="auto")
    parser.add_argument("--fallback", choices=FALLBACKS, help="tiers after the primary; none keeps the primary only")
    parser.add_argument("--jev", action=argparse.BooleanOptionalAction, default=None, help="opt into hosted TypeSafe Jev")
    parser.add_argument("--jev-model", help="Jev model, default jev-latest")
    parser.add_argument("--cloudflare", action=argparse.BooleanOptionalAction, default=None, help=CLOUDFLARE_HELP)
    parser.add_argument("--ollama-model", type=ollama_model_argument, help=OLLAMA_MODEL_HELP)
    parser.add_argument("--ollama-url", help="Ollama server; defaults to OLLAMA_HOST, then http://127.0.0.1:11434")
    parser.add_argument("--ollama-keep-alive", help="how long Ollama keeps the model loaded, default 30m")
    parser.add_argument("--ollama-timeout-ms", type=int, help="Ollama budget; defaults to the larger of --timeout-ms and 8000")
    parser.add_argument(
        "--ollama-min-confidence",
        type=float,
        help="the Ollama model's own answer floor, default from its table entry; the stricter of it and --min-confidence applies",
    )
    parser.add_argument("--consult", choices=CONSULT_MODES, help="always also records a model opinion on sharp forks")
    parser.add_argument("--min-confidence", type=float, default=0.65)
    parser.add_argument("--timeout-ms", type=int, default=2000)
    parser.add_argument("--config", help="switch file; defaults to the host's state root")
    parser.add_argument("--disable-laya", action="store_true", help="force deterministic policy for this request")
    parser.add_argument("--history", help="decision history; defaults to the host's state root")
    parser.add_argument("--no-history", action="store_true")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="vistack-decision")
    commands = parser.add_subparsers(dest="command", required=True)

    decision = commands.add_parser("decision", help="evaluate one typed decision")
    decision.add_argument("decision_type", choices=DECISION_TYPES)
    decision.add_argument("--context", help="JSON context file; stdin is used when omitted")
    decision.add_argument("--request-id", help="stable id for retry-safe history recording")
    decision.add_argument("--brief", action="store_true", help="omit diagnostic fields for sharp forks; history retains them")
    _add_runtime_options(decision)

    server = commands.add_parser("serve", help="run the long-lived JSONL decision server")
    _add_runtime_options(server)

    override = commands.add_parser("override", help="record a human override")
    override.add_argument("decision_id")
    override.add_argument("human_action")
    override.add_argument("--reason", required=True)
    override.add_argument("--outcome")
    override.add_argument("--recommended-action")
    override.add_argument("--history")

    outcome = commands.add_parser("outcome", help="record a decision outcome")
    outcome.add_argument("decision_id")
    outcome.add_argument("outcome")
    outcome.add_argument("--evidence", action="append", default=[])
    outcome.add_argument("--history")

    feedback = commands.add_parser("feedback", help="summarize decisions and propose policy reviews")
    feedback.add_argument("--history")
    feedback.add_argument("--minimum-repeats", type=int, default=3)

    forks = commands.add_parser("forks", help="tally forks per decision type: sharp, split, backend")
    forks.add_argument("--history")

    toggle = commands.add_parser("decisions", aliases=["laya"], help="show or change the fork-layer decision models")
    toggle.add_argument("action", choices=("on", "off", "status"))
    toggle.add_argument("--config", help="switch file; defaults to the host's state root")
    toggle.add_argument("--jev", action=argparse.BooleanOptionalAction, default=None, help="on: opt this project into Jev")
    toggle.add_argument("--cloudflare", action=argparse.BooleanOptionalAction, default=None, help="on: " + CLOUDFLARE_HELP)
    toggle.add_argument("--ollama-model", type=ollama_model_argument, help="on: " + OLLAMA_MODEL_HELP)
    toggle.add_argument("--ollama-url", help="on: the Ollama server URL")
    toggle.add_argument(
        "--probe",
        action="store_true",
        help=(
            "status: one tiny Jev call to prove key and credits (billed), one Cloudflare call inside the free daily Neurons, "
            "and one local Ollama decision (free)"
        ),
    )
    return parser


def _configured_engine(settings: Settings) -> DecisionEngine:
    return DecisionEngine(
        backend="auto" if settings.enabled else "deterministic",
        jev=settings.jev,
        jev_model=settings.jev_model,
        cloudflare=settings.cloudflare,
        ollama_model=settings.ollama_model,
        ollama_url=settings.ollama_url,
        ollama_keep_alive=settings.ollama_keep_alive,
        fallback=settings.fallback,
        consult=settings.consult,
        outages=_outages(),
    )


def _ollama_status(engine: DecisionEngine) -> dict:
    """Local calls with 1 s timeouts only, so status stays fast when Ollama is down."""

    from .system_one import ollama_inventory, same_model

    model = engine.ollama_model
    supported = supported_ollama_model(model)
    inventory = ollama_inventory(engine.ollama_url, model=model)
    reachable = inventory["reachable"]
    missing: bool | None = False
    if model:
        # Unknown, not false, while the server is down.
        missing = not any(same_model(model, name) for name in inventory["installed"]) if reachable else None
    floor = engine.ollama_min_confidence
    if supported and floor is None:
        floor = OLLAMA_MODELS[supported].min_confidence
    report = {"model": model, **inventory, "missing": missing, "min_confidence": floor}
    if engine.ollama_problem:
        report["hint"] = engine.ollama_problem
    elif model and not supported:
        report["hint"] = unsupported_reason(model)
    elif model and not reachable:
        report["hint"] = f"start Ollama with `ollama serve`, or point OLLAMA_HOST or --ollama-url at it ({inventory['url']})"
    elif model and inventory["version_ok"] is False:
        report["hint"] = f"Ollama {inventory['version']} cannot serve {model}; it needs Ollama {OLLAMA_MODELS[supported].min_ollama} or newer"
    elif missing:
        report["hint"] = f"run `ollama pull {model}` (about {OLLAMA_MODELS[supported].disk_gb:g} GB)"
    return report


def _cloudflare_status(engine: DecisionEngine) -> dict:
    """The local ledger and which credentials are set, never their values; sends nothing."""

    from .cloudflare import MIN_CONFIDENCE, MODEL_ID, NeuronBudget, cloudflare_credentials, daily_cap, missing_credentials

    token, account = cloudflare_credentials()
    report = {
        "enabled": engine.cloudflare,
        "token": bool(token),
        "account": bool(account),
        "model": MODEL_ID,
        "min_confidence": MIN_CONFIDENCE,
        "budget": None,
    }
    hints = []
    try:
        cap: int | None = daily_cap()
    except ValueError as exc:
        cap = None
        hints.append(str(exc))
    if account and cap is not None:
        report["budget"] = NeuronBudget(account, cap=cap).snapshot()
    missing = missing_credentials(token, account)
    if engine.cloudflare and missing:
        hints.append(f"export {missing}")
    if hints:
        report["hint"] = "; ".join(hints)
    return report


def _preload_ollama(engine: DecisionEngine) -> dict:
    """Load the configured model now so the first fork does not pay for it. A failed load is
    reported, never raised."""

    if not engine.ollama_model:
        return {}
    from .system_one import OllamaBackend

    try:
        backend = OllamaBackend(engine.ollama_model, url=engine.ollama_url, keep_alive=engine.ollama_keep_alive)
        backend.warm()
        engine.outages.answered(f"ollama:{engine.ollama_model}", backend)
    except Exception as exc:
        return {"preloaded": False, "preload_error": str(exc) or type(exc).__name__}
    return {"preloaded": True, "preload_error": None}


def _approving_command(ignored: Mapping[str, Any], config: str | None) -> str:
    command = ["decisions on", *approving_flags(ignored)]
    if config and real_location(Path(config)) != real_location(Path(default_config_path())):
        from shlex import quote

        command.append(f"--config {quote(config)}")
    return " ".join(command)


def _settings_hint(settings: Settings, config: str | None) -> str | None:
    steps = []
    if settings.problem:
        steps.append(f"no decision model runs until the settings are repaired: {settings.problem}")
    if settings.ignored:
        steps.append(
            f"ignoring {', '.join(settings.ignored)}, which only the project's switch file sets"
            + (f"; {ollama_url_variable()} names another machine, so the model's use of it is yours to approve" if "ollama_model" in settings.ignored else "")
            + f"; to approve, run `{_approving_command(settings.ignored, config)}`"
        )
    leftovers = _obsolete_hint(settings)
    if leftovers:
        steps.append(leftovers)
    return "; ".join(steps) or None


def _obsolete_hint(settings: Settings) -> str | None:
    steps = []
    if settings.obsolete_env:
        steps.append(f"remove {', '.join(settings.obsolete_env)} from your shell profile")
    if settings.obsolete_fields:
        steps.append(f"run `decisions on` to rewrite the switch file without {', '.join(settings.obsolete_fields)}")
    return "; ".join(steps) + " (left over from removed decision tiers)" if steps else None


def _status(args: argparse.Namespace) -> dict:
    from .system_one import default_status_path, jev_api_key, jev_refusal, probe_cloudflare, probe_jev, probe_ollama

    settings = usable_settings(args.config)
    engine = _configured_engine(settings)
    problem = settings.problem or engine.problem
    report = {
        "enabled": settings.enabled,
        "config": str(resolve_config_path(args.config)),
        "source": settings.source,
        "ladder": ["deterministic", *(name for name, _ in engine.ladder())],
        "consult": engine.consult,
        "python": sys.executable,
        "jev": {"enabled": engine.jev, "key": bool(jev_api_key()), "refused": jev_refusal(default_status_path())},
        "cloudflare": _cloudflare_status(engine),
        "fallback": settings.fallback,
        "ollama": _ollama_status(engine),
        "obsolete": {"fields": list(settings.obsolete_fields), "env": list(settings.obsolete_env)},
        "approval": redact({"approved": settings.approved, "ignored": settings.ignored}),
    }
    if problem:
        report["problem"] = problem
    try:
        tally, unreadable = fork_summary(default_history_path()), {}
    except (OSError, ValueError) as exc:
        tally, unreadable = {"forks": 0, "sharp": 0, "split": 0, "by_type": {}}, {"error": str(exc)}
    report["forks"] = {
        "forks": tally["forks"],
        "sharp": tally["sharp"],
        "split": tally["split"],
        "by_type": {name: {key: bucket[key] for key in ("forks", "sharp", "mean_confidence")} for name, bucket in tally["by_type"].items()},
        **unreadable,
    }
    hint = _settings_hint(replace(settings, problem=problem), args.config)
    if hint:
        report["hint"] = hint
    if args.probe:
        # A key alone is not consent to a billed call that sends state off the machine.
        if settings.enabled and engine.jev:
            report["jev"]["probe"] = probe_jev()
        if settings.enabled and engine.cloudflare:
            probe = probe_cloudflare()
            # Rebuilt after the call, so the budget shows what the probe spent.
            report["cloudflare"] = {**_cloudflare_status(engine), "probe": probe}
        if settings.enabled and engine.ollama_model:
            report["ollama"]["probe"] = probe_ollama(engine.ollama_model, engine.ollama_url)
    return report


def main(argv: list[str] | None = None) -> None:
    try:
        _run(build_parser().parse_args(argv))
    except (OSError, RecursionError, ValueError) as exc:
        print(f"vistack-decision: {scrub_secrets(str(exc))}", file=sys.stderr)
        sys.exit(1)


def _run(args: argparse.Namespace) -> None:
    if args.command == "decision":
        context = _json_context(args)
        _require_options(args.decision_type, context)
        result = _engine(args).decide(context, decision_type=args.decision_type, request_id=args.request_id)
        payload = result.to_dict()
        if args.brief and result.fork == "sharp":
            for key in ("alternatives", "change_conditions", "created_at", "evidence_considered", "probabilities"):
                del payload[key]
            print(to_json(payload, separators=(",", ":"), sort_keys=True))
        else:
            print(to_json(payload, indent=2, sort_keys=True))
        return
    if args.command == "serve":
        engine = _engine(args)
        engine.warm()
        serve(engine)
        return
    # argparse records the spelling that was typed, so the alias is matched here too.
    if args.command in {"decisions", "laya"}:
        if args.action in {"on", "off"}:
            path = write_enabled(
                args.config,
                args.action == "on",
                jev=args.jev,
                cloudflare=args.cloudflare,
                ollama_model=args.ollama_model,
                ollama_url=args.ollama_url,
            )
            preload = _preload_ollama(_configured_engine(read_settings(path))) if args.action == "on" else {}
            report = {**_status(argparse.Namespace(config=str(path), probe=False)), "config": str(path)}
            report["ollama"].update(preload)
            print(json.dumps(report, sort_keys=True))
        else:
            print(json.dumps(_status(args), sort_keys=True))
        return
    if args.command == "forks":
        print(json.dumps(fork_summary(_history(args)), indent=2, sort_keys=True))
        return
    history = _history(args)
    store = HistoryStore(history)
    if args.command == "override":
        changed = store.record_override(
            args.decision_id,
            args.human_action,
            args.reason,
            args.outcome,
            args.recommended_action,
        )
        print(json.dumps({"recorded": changed, "history": history}, sort_keys=True))
        return
    if args.command == "outcome":
        changed = store.record_outcome(args.decision_id, args.outcome, args.evidence)
        print(json.dumps({"recorded": changed, "history": history}, sort_keys=True))
        return
    if args.command == "feedback":
        print(
            json.dumps(
                feedback(history, minimum_repeats=args.minimum_repeats),
                indent=2,
                sort_keys=True,
            )
        )
