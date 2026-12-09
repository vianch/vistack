"""Deterministic viStack policy used as the baseline and safety fallback."""

from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Any, Mapping

from .schema import DECISION_TYPES, DecisionContext, Evidence, PLAYBOOKS, ROLES, TIER_ROLES
from .slice import NOT_A_SLICE, slice_like


@dataclass(frozen=True)
class PolicyDraft:
    action: str
    confidence: float
    rationale: str
    risks: tuple[str, ...]
    required_evidence: tuple[str, ...]
    alternatives: tuple[tuple[str, str], ...]
    change_conditions: tuple[str, ...]
    outputs: Mapping[str, Any]
    probabilities: Mapping[str, float]


MAX_CHANGED_LINES = 500
UNBLOCK_ATTEMPT_LIMIT = 20
IDENTICAL_RESULT_LIMIT = 3

# Signals are matched on word boundaries against observed values, never field names. The
# request text carries full weight; acceptance criteria, briefs, other task values, and text the
# request quotes carry SUPPORT_WEIGHT, so "no failures in the console" in a criterion cannot turn
# a feature into a bug fix. Strong signals (2.0) name a route outright; weak ones (<1.0) only
# break ties.
SUPPORT_WEIGHT = 0.35
MULTI_ASK_CLASSES = 3
MULTI_ASK_SCORE = 1.0
MULTI_ASK_CONFIDENCE = 0.6
CLASS_SIGNALS: tuple[tuple[str, tuple[tuple[str, float], ...]], ...] = (
    ("design-implementation", ((r"figma", 2.0), (r"design implementation", 2.0), (r"visual parity", 2.0), (r"mock-?ups?", 1.0))),
    ("worktree-cleanup", ((r"(?:clean(?:\s?up)?|prune|stale|old|orphaned|remove|delete)\b.{0,30}\bworktrees?", 2.0), (r"worktrees?\b.{0,30}\b(?:clean(?:\s?up)?|prune|stale)", 2.0))),
    ("pr-stack", ((r"stack(?:ed)? prs?", 2.0), (r"gh stack", 2.0), (r"split (?:the |this |my )?(?:branch|pr|diff)", 2.0), (r"(?:open|raise|create) (?:a |the )?(?:draft )?(?:pr|pull request)", 1.5))),
    ("babysit", ((r"babysit", 2.0), (r"status of (?:the |my )?(?:\w+ )?(?:run|lanes?|prs?|pull requests?)", 2.0), (r"check on (?:the )?(?:run|lanes?|prs?)", 1.5), (r"monitor (?:the )?(?:run|lanes?|prs?)", 1.5))),
    ("session-pickup", ((r"session pickup", 2.0), (r"resume", 1.5), (r"pick (?:it |this |the run )?(?:back )?up", 1.5), (r"where (?:did )?we (?:leave|left) off", 1.5))),
    ("pause-safely", ((r"pause", 1.5), (r"stop safely", 2.0), (r"park (?:the |this )?(?:run|work|slice)", 1.5))),
    ("html-report", ((r"html (?:report|page|file|artifact|timeline|diagram|chart|dashboard|view|document)s?", 2.0), (r"as (?:an? )?(?:html|artifact|page|diagram|chart|graph|board)", 2.0), (r"claude artifact", 2.0), (r"timeline (?:page|view)", 2.0), (r"design (?:system|tokens?) (?:page|view|sheet)", 2.0), (r"toggle editor", 2.0), (r"(?:make|give|show|generate|plot) me (?:an? |the )?(?:\w+ ){0,3}(?:charts?|graphs?|diagrams?|dashboards?|boards?|timelines?|reports?)", 1.5), (r"(?:make|generate|build) (?:me )?an? (?:\w+ ){0,2}reports? page", 1.5), (r"board of (?:the )?(?:\w+ )?(?:slices|lanes|prs|pull requests|tasks|tickets|agents)", 1.5), (r"visuali[sz]e .{0,60}?\b(?:as|in) (?:an? )?(?:html|page|artifact|diagram|chart|graph)", 1.2), (r"(?:architecture|flow) (?:diagram|map)", 0.6))),
    ("agent-design", ((r"design (?:an? |the |my )?(?:new )?(?:agent|bot|subagent)s?", 2.0), (r"(?:create|make|build) (?:an? |the |my )?(?:new )?(?:agent|bot|subagent)s?", 2.0))),
    ("authoring-skill", ((r"skill\.md", 2.0), (r"(?:create|write|add|update|change|edit) (?:(?:a|an|the|this|that|our|my|new|one) ){0,2}(?:[\w-]+ )?(?:skill|playbook)s?", 2.0), (r"skills?", 1.2), (r"playbooks?", 1.2), (r"workflow contract", 2.0), (r"agent (?:file|definition)", 1.2))),
    ("improve", ((r"make (?:each one|each of them|them|each mistake|(?:the|this|that|these|those) mistakes?) impossible", 2.0), (r"make (?:it|this|that) impossible to (?:repeat|recur|happen again)", 2.0), (r"repeat(?:ed|ing)? (?:\w+ )?mistakes?", 2.0), (r"mistakes? (?:\w+ ){0,3}keeps? (?:making|repeating)", 2.0), (r"keeps? (?:making|repeating) (?:the same |this |that |these |those )?mistakes?", 2.0), (r"(?<![^\s(\[]/)(?<=/)(?:vistack:)?(?:improve|correct)(?!/)|(?<=vistack:)(?:improve|correct)(?!/)", 2.0), (r"what went (?:well|right) and what went wrong", 2.0))),
    ("automate-me", ((r"preferences?", 1.2), (r"working style", 2.0), (r"mode skill", 2.0))),
    # The vocabulary's home is skills/maintenance/references/triggers.md.
    ("crash-hunt", ((r"fuzz(?:ing|ed|er)?", 2.0), (r"malformed (?:http |api )?(?:requests?|input|payloads?)", 2.0), (r"random (?:http |api )?requests?", 2.0), (r"until (?:it|something|the app|the server) crash(?:es)?", 2.0), (r"crash[- ]hunt(?:ing|er)?", 2.0))),
    ("maintenance", ((r"maintenance (?:change|pass|pr)", 2.0), (r"scheduled maintenance routine", 2.0), (r"(?:one|a|single) high[- ]value (?:change|fix|pr)", 2.0), (r"tech(?:nical)? debt", 1.5), (r"hardening pass", 2.0), (r"(?:riskiest|highest[- ]risk) (?:fix|change|thing|code path|area|spot|issue)", 2.0), (r"pick (?:it |one |something |the \w+ )?by (?:production[- ]incident )?risk", 1.5), (r"pick something to fix", 2.0), (r"find something worth fixing", 2.0))),
    ("perf-issue", ((r"performance", 1.2), (r"perf", 1.0), (r"latency", 1.2), (r"slow(?:er|ness|ly)?", 1.2), (r"throughput", 1.2), (r"memory leak", 1.5), (r"p9[059]", 1.2), (r"takes? \d+(?:\.\d+)? ?(?:ms|s|sec|seconds|minutes)", 1.2), (r"optimi[sz](?:e|ation)", 0.6), (r"cpu usage", 1.2))),
    ("bug-fix", ((r"bugs?", 1.2), (r"broken", 1.2), (r"regression", 1.2), (r"wrong", 1.0), (r"incorrect(?:ly)?", 1.0), (r"fail(?:s|ed|ing|ures?)?", 1.0), (r"crash(?:es|ed|ing)?", 1.2), (r"errors?", 0.8), (r"exceptions?", 0.8), (r"fix(?:es|ed|ing)?", 1.0), (r"not working", 1.2), (r"doesn'?t work", 1.2), (r"debug", 0.5))),
    ("refactor", ((r"refactor(?:ing)?", 1.5), (r"renam(?:e|es|ed|ing)", 1.2), (r"reorgani[sz]e", 1.2), (r"restructure", 1.2), (r"migrate", 1.0), (r"extract", 0.8), (r"dedupe|deduplicate", 1.0), (r"simplify", 0.8), (r"(?:variable|constant|function|identifier|method|class|parameter) names?", 1.2))),
    ("investigation", ((r"investigate", 1.5), (r"why", 0.6), (r"why did", 1.0), (r"understand", 1.0), (r"audit(?!\s+(?:logs?|trails?))", 1.2), (r"explain", 1.2), (r"how (?:does|do|is)", 1.0), (r"analy[sz]e", 1.0), (r"research", 1.0), (r"compare", 0.8))),
    ("prototype", ((r"prototype", 1.5), (r"experiment", 1.2), (r"spike", 1.5), (r"proof of concept|poc", 1.5))),
    ("blocker", ((r"blocker", 1.5), (r"blocked", 1.5), (r"stuck", 1.2))),
    ("qa-verification", ((r"qa", 1.2), (r"verify", 1.0), (r"verification", 1.0), (r"screenshot evidence", 1.5), (r"preview (?:deployment|url)", 1.0))),
    ("feature", ((r"build", 0.8), (r"add(?:s|ed|ing)?", 0.8), (r"implement", 0.8), (r"create", 0.8), (r"introduce", 0.8), (r"support", 0.5), (r"new", 0.4), (r"enable", 0.5), (r"allow", 0.4), (r"update|change|modify|improve", 0.4))),
)
_COMPILED = tuple(
    (name, tuple((re.compile(rf"\b(?:{pattern})\b"), weight, pattern) for pattern, weight in signals))
    for name, signals in CLASS_SIGNALS
)
_PRIORITY = {name: index for index, (name, _) in enumerate(CLASS_SIGNALS)}

_USAGE = re.compile(
    r"(?:(?:/|\$)vistack(?::(?:vistack|run|orchestrator|coordinator))?\s+)?usage(?:\s*:\s*\S.*)?",
    re.DOTALL,
)
_OVERNIGHT = re.compile(r"\b(?:going to bed|step(?:ping)? away|overnight|run until done|don'?t stop)\b")
_OVERNIGHT_RUN_NOUN = re.compile(r"\b(?:of|about|from) (?:the|last|this|that|tonight'?s|last night'?s) overnight (?:runs?|work|jobs?|queue)\b")
_AUTOPILOT_FULL = re.compile(r"\b(?:autopilot full|independent (?:prs?|pull requests|queue|tickets))\b")
_AUTOPILOT_NAME = r"autopilot(?:-(?:stack|full))?"
_AUTOPILOT_MODE = re.compile(
    rf"(?:^|[.;:!?,]\s)\W*{_AUTOPILOT_NAME} (?:it|this|that|them|these|those)\b|"
    r"(?:^|[.;!?]\s)\W*autopilot(?:\s*[.,:;!–—]|\s+-\s|\s*$)|"
    rf"\b(?:run|put|leave|set|take|drive|finish|ship|handle|work|go)\b(?:\s+(?!autopilot\b)[\w'#-]+){{0,3}}\s+(?:in |on |with |as )?{_AUTOPILOT_NAME}(?: mode)?"
    r"(?=\s*$|\s*[.,:;!?)–—]|\s+(?:and|then|on|for|with|until|tonight|overnight|now|please|while|from|in|so)\b)"
)
_UNATTENDED = re.compile(r"\bunattended\b")
_UNATTENDED_NOUN = re.compile(r"\b(?:the|an?|our|my|its|last|tonight'?s|last night'?s|yesterday'?s) unattended\b")
_NOT_A_TICKET = re.compile(r"\[image #\d+\]|\b(?:prs?|pull requests?)\s*#?\s*\d+\b", re.IGNORECASE)
_TICKET_REFERENCE = re.compile(
    r"(?i:\b(?:issues?|tickets?)\s*#?\s*\d+\b|/issues/\d+\b)|(?<![\w#&/])#\d+\b"
    r"|\b(?!(?:UTF|SHA|ISO|RFC|GPT|MD|HTTP|TLS|SSL|ES|COVID|IPV)-)[A-Z][A-Z0-9]{1,9}-\d+\b"
)
_QUOTED = re.compile(r"```.*?(?:```|\Z)|`[^`\n]*`|\"[^\"]*\"|“[^”]*”", re.DOTALL)
_CROSS_CUTTING = re.compile(r"\b(?:large|cross-cutting|many services|program|multi-phase|multiple repos(?:itories)?)\b")
_NEEDS_DECISION = re.compile(r"\b(?:product decision|choose between|ambiguous|tbd|to be decided|undecided)\b|\beither\b.{1,80}\bor\b")
_SPLIT = re.compile(r"\b(?:split|decompose)\b")
_INDEPENDENT = re.compile(r"\b(?:independent|separate directories|parallel(?:ize)?|disjoint)\b")
# Tier signals decide which implementer owns a slice. Complex terms win over mechanical ones,
# and a request with neither stays complex at a confidence below the refinement threshold.
_COMPLEX_WORK = re.compile(
    r"\b(?:concurren(?:t|cy)|race conditions?|deadlocks?|locking|auth(?:entication|orization)?|"
    r"(?:auth|access|refresh) tokens?|permissions?|payments?|billing|refunds?|money|currency|"
    r"migrations?|schema|data (?:shape|model)|public (?:api|contract)|breaking change|hot path|"
    r"latency|performance|security|encryption)\b"
)
_MECHANICAL_WORK = re.compile(
    r"\b(?:rename|repetitive|boilerplate|utils?|utilit(?:y|ies)|helpers?|unit tests?|add tests?|"
    r"test coverage|typos?|copy change|lint(?:ing)?|formatting|constants?)\b"
)
TIER_FLAGS = ("changes_data_shape", "changes_public_contract", "crosses_boundary")
_IRREVERSIBLE = re.compile(
    r"\b(?:merge|force[- ]push|history rewrite|rewrite history|deploy(?: to)? prod(?:uction)?|production deploy|"
    r"drop (?:table|database)|delete (?:data|rows|records|the database)|rotate (?:the )?secrets?|secret rotation|"
    r"shared[- ]environment migration|major (?:version )?bump)\b"
)
# Summaries are free text, so only unambiguous failure reports count; "shows the error
# message" describes behavior under test, not a failed run. Use ``status`` to be exact.
_FAILURE = re.compile(
    r"\b(?:[1-9]\d* (?:tests? )?(?:failed|failures?|errors?)|tests? failed|failed tests?|traceback|timed out|"
    r"exit (?:code|status) [1-9]\d*)\b"
)
_NO_FAILURE = re.compile(r"\b(?:0|no|zero) (?:tests? )?(?:failed|failures?|errors?)\b")
_TARGET_UNREACHED = re.compile(
    r"\b(?:connection refused|econnrefused|etimedout|could not connect)\b|\btimed out waiting\b[^\n]{0,60}\bwebserver\b",
    re.IGNORECASE,
)
_TESTS_RAN = re.compile(
    r"(?<![:.\w])(?<!port )[1-9]\d* (?:tests? )?(?:passed|passing|failed|failing|failures?)(?![:\w])|\bassertion ?error\b", re.IGNORECASE
)
_ACCEPTED_EVIDENCE = {"command", "test", "test-output", "artifact", "screenshot", "response", "file"}
_UNAVAILABLE = {"unavailable", "unreachable", "blocked"}
_FAILED = {"fail", "failed", "failing", "error"}


def _observed(value: Any) -> list[str]:
    if isinstance(value, Mapping):
        return [item for child in value.values() for item in _observed(child)]
    if isinstance(value, (list, tuple)):
        return [item for child in value for item in _observed(child)]
    return [] if value is None or isinstance(value, bool) else [str(value)]


def _request(context: DecisionContext) -> str:
    task = context.task
    values = [task.get(key, "") for key in ("request", "title", "description", "summary")]
    return " ".join(str(value) for value in values if value).strip()


def _supporting_text(context: DecisionContext) -> str:
    rest = {key: value for key, value in context.task.items() if key not in {"request", "title", "description", "summary"}}
    return " ".join(_observed(rest)).lower()


def _unquoted(text: str) -> str:
    return _QUOTED.sub(" ", text)


def _quoted(text: str) -> str:
    return " ".join(match.group() for match in _QUOTED.finditer(text))


def _groomed(context: DecisionContext) -> bool:
    if _acceptance_criteria(context) or any(context.task.get(key) for key in ("issue", "ticket", "issue_url", "ticket_url")):
        return True
    text = " ".join(_observed(context.task))
    return bool(_TICKET_REFERENCE.search(_NOT_A_TICKET.sub(" ", text)))


def _runs_on_autopilot(context: DecisionContext) -> str | None:
    own = _unquoted(_request(context)).lower()
    if _AUTOPILOT_MODE.search(own):
        return "The request names autopilot as its run mode."
    if _UNATTENDED.search(_UNATTENDED_NOUN.sub(" ", own)) and _groomed(context):
        return "The request asks for an unattended run of a groomed unit."
    return None


def _acceptance_criteria(context: DecisionContext) -> list[Any]:
    value = context.task.get("acceptance_criteria", ())
    if isinstance(value, str):
        return [value] if value.strip() else []
    return [item for item in value if str(item).strip()] if isinstance(value, (list, tuple)) else []


def _has_finish_condition(context: DecisionContext) -> bool:
    task = context.task
    return bool(task.get("finish_condition") or task.get("done") or task.get("done_means"))


def _int(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return int(value)
    match = re.search(r"\d+", str(value or "").replace(",", ""))
    return int(match.group()) if match else None


def _items(value: Any) -> list[Any]:
    if isinstance(value, (list, tuple)):
        return list(value)
    if isinstance(value, Mapping):
        return list(value)
    return [value] if value else []


@dataclass(frozen=True)
class Classification:
    label: str
    confidence: float
    scores: Mapping[str, float]
    signals: Mapping[str, tuple[str, ...]]

    @property
    def runner_up(self) -> str | None:
        ranked = [name for name in self.ranked() if name != self.label]
        return ranked[0] if ranked else None

    def ranked(self) -> list[str]:
        return sorted(self.scores, key=lambda name: (-self.scores[name], _PRIORITY[name]))

    def probabilities(self, limit: int = 5) -> dict[str, float]:
        total = sum(self.scores.values())
        if not total:
            return {"unclear": 1.0}
        return {name: round(self.scores[name] / total, 4) for name in self.ranked()[:limit]}


def score_classes(context: DecisionContext) -> Classification:
    """Score every task class from word-boundary signals and explain the winner."""

    request = _request(context)
    sources = (
        (_unquoted(request).lower(), 1.0),
        (_quoted(request).lower(), SUPPORT_WEIGHT),
        (_supporting_text(context), SUPPORT_WEIGHT),
    )
    scores: dict[str, float] = {}
    signals: dict[str, tuple[str, ...]] = {}
    for name, compiled in _COMPILED:
        total = 0.0
        matched: list[str] = []
        for regex, weight, _ in compiled:
            best = 0.0
            for text, source_weight in sources:
                found = regex.search(text) if text else None
                if found:
                    best = max(best, weight * source_weight)
                    if source_weight == 1.0 and found.group() not in matched:
                        matched.append(found.group())
            total += best
        if total:
            scores[name] = round(total, 4)
            signals[name] = tuple(matched)
    if not scores:
        return Classification("unclear", 0.5, {}, {})
    ranked = sorted(scores, key=lambda name: (-scores[name], _PRIORITY[name]))
    top = scores[ranked[0]]
    second = scores[ranked[1]] if len(ranked) > 1 else 0.0
    if top < 0.5:
        return Classification("unclear", 0.55, scores, signals)
    margin = (top - second) / top
    confidence = round(min(0.92, 0.6 + 0.2 * min(top, 2.0) / 2.0 + 0.12 * margin), 4)
    return Classification(ranked[0], confidence, scores, signals)


def classify_task(context: DecisionContext) -> str:
    return score_classes(context).label


def _signal_phrase(classification: Classification) -> str:
    terms = classification.signals.get(classification.label, ())
    if terms:
        return f"The request matches {classification.label} signals: {', '.join(repr(term) for term in terms[:4])}."
    return f"Supporting task fields match {classification.label} signals."


def select_playbook(context: DecisionContext) -> tuple[str, float, str]:
    playbook, confidence, rationale, _, _ = _route(context)
    return playbook, confidence, rationale


def _route(context: DecisionContext) -> tuple[str, float, str, Classification, str]:
    route = _matched_route(context)
    playbook, confidence, _, classification, source = route
    asks = [name for name in classification.ranked() if classification.scores[name] >= MULTI_ASK_SCORE]
    if source != "signals" or len(asks) < MULTI_ASK_CLASSES:
        return route
    rationale = f"The request asks for {len(asks)} kinds of work ({', '.join(asks)}), so no single route is evident."
    return playbook, min(confidence, MULTI_ASK_CONFIDENCE), rationale, classification, source


def _matched_route(context: DecisionContext) -> tuple[str, float, str, Classification, str]:
    request = _request(context).lower()
    classification = score_classes(context)
    if _USAGE.fullmatch(request.strip()):
        return "usage", 0.96, "The user explicitly asked for workflow usage help.", classification, "explicit"
    state = {str(key).lower(): value for key, value in context.current_state.items()}
    phase = str(state.get("phase", "")).lower()
    if phase == "blocked" or state.get("blockers"):
        return "blocker", 0.96, "The current state contains an unresolved blocker.", classification, "state"
    if phase == "paused":
        return "pause-safely", 0.94, "The current state is paused and needs a resumable stop.", classification, "state"
    if phase in {"qa", "verification"}:
        return "qa-verification", 0.92, "The current state is at behavioral verification.", classification, "state"
    if classification.label == "babysit":
        return "babysit", 0.9, _signal_phrase(classification), classification, "signals"
    if _OVERNIGHT.search(_OVERNIGHT_RUN_NOUN.sub(" ", request)):
        return "overnight", 0.96, "The request explicitly names an unattended handoff.", classification, "handoff"
    if _AUTOPILOT_FULL.search(request):
        return "autopilot-full", 0.93, "The request names independent work items for parallel execution.", classification, "handoff"
    autopilot = _runs_on_autopilot(context)
    if autopilot:
        return "autopilot-stack", 0.9, autopilot, classification, "handoff"
    if classification.label in PLAYBOOKS:
        if _CROSS_CUTTING.search(request) and classification.label in {"feature", "refactor"}:
            return "multi-phase-plan", 0.8, "The request describes cross-cutting work that needs a plan first.", classification, "signals"
        return classification.label, classification.confidence, _signal_phrase(classification), classification, "signals"
    if _CROSS_CUTTING.search(request):
        return "multi-phase-plan", 0.78, "The request describes cross-cutting work without a narrower route.", classification, "signals"
    if not _acceptance_criteria(context):
        return "intake", 0.78, "The request matches no route and has no acceptance criteria yet.", classification, "default"
    return "feature", 0.62, "The request has acceptance criteria but no stronger route signal.", classification, "default"


def evidence_refs(context: DecisionContext) -> tuple[str, ...]:
    return tuple(dict.fromkeys(item.ref for item in context.evidence))


def _evidence_state(item: Evidence) -> str:
    status = (item.status or "").strip().lower()
    if status in _UNAVAILABLE:
        return "unavailable"
    if status in _FAILED:
        return "failed"
    if status:
        return "passed"
    if item.output and _TARGET_UNREACHED.search(item.output) and not _TESTS_RAN.search(item.output):
        return "unavailable"
    if _FAILURE.search(_NO_FAILURE.sub(" ", item.summary.lower())):
        return "failed"
    return "passed"


def _usable_kind(item: Evidence) -> bool:
    return item.kind in _ACCEPTED_EVIDENCE or bool(item.output and not item.status)


def _criterion_index(item: Evidence, criteria: list[Any]) -> int | None:
    if item.criterion is None:
        return None
    number = _int(item.criterion) if str(item.criterion).strip().isdigit() else None
    if number is not None and 1 <= number <= len(criteria):
        return number - 1
    wanted = str(item.criterion).strip().lower()
    for index, criterion in enumerate(criteria):
        if str(criterion).strip().lower() == wanted:
            return index
    return None


def assess_evidence(context: DecisionContext) -> dict[str, Any]:
    """Map evidence onto acceptance criteria and flag failing or unavailable artifacts."""

    criteria = _acceptance_criteria(context)
    seen: set[str] = set()
    usable: list[Evidence] = []
    failed: list[str] = []
    unavailable: list[str] = []
    for item in context.evidence:
        if item.ref in seen:
            continue
        seen.add(item.ref)
        state = _evidence_state(item)
        if state == "failed":
            failed.append(item.ref)
        elif state == "unavailable":
            unavailable.append(item.ref)
        elif _usable_kind(item):
            usable.append(item)
    mapped = {index for item in usable if (index := _criterion_index(item, criteria)) is not None}
    unmapped = sum(1 for item in usable if _criterion_index(item, criteria) is None)
    # Artifacts without a criterion label cover the remaining criteria one-to-one; labelled
    # artifacts cover exactly the criterion they name.
    uncovered = [index for index in range(len(criteria)) if index not in mapped]
    uncovered = uncovered[unmapped:]
    return {
        "criteria_count": len(criteria),
        "usable": [item.ref for item in usable],
        "failed": failed,
        "unavailable": unavailable,
        "uncovered": [index + 1 for index in uncovered],
        "sufficient": bool(criteria) and bool(usable) and not failed and not unavailable and not uncovered,
    }


def verification_sufficient(context: DecisionContext) -> bool:
    return bool(assess_evidence(context)["sufficient"])


def judged_evidence(context: DecisionContext) -> list[tuple[int, Evidence, str | None]]:
    """``(position, entry, criterion text)`` for each entry with output and no status; the text
    is None when the entry covers no criterion. Coverage must match ``assess_evidence``: a label
    covers its criterion; the rest cover the remaining criteria in order."""

    criteria = _acceptance_criteria(context)
    seen: set[str] = set()
    usable: list[tuple[int, Evidence]] = []
    for position, item in enumerate(context.evidence):
        if item.ref in seen:
            continue
        seen.add(item.ref)
        if _evidence_state(item) == "passed" and _usable_kind(item):
            usable.append((position, item))
    mapped = {index for _, item in usable if (index := _criterion_index(item, criteria)) is not None}
    spare = iter(index for index in range(len(criteria)) if index not in mapped)
    found = []
    for position, item in usable:
        index = _criterion_index(item, criteria)
        if index is None:
            index = next(spare, None)
        if item.output and not item.status:
            found.append((position, item, None if index is None else str(criteria[index])))
    return found


def _common(
    context: DecisionContext,
    *,
    action: str,
    confidence: float,
    rationale: str,
    risks: tuple[str, ...] = (),
    required: tuple[str, ...] = (),
    alternatives: tuple[tuple[str, str], ...] = (),
    conditions: tuple[str, ...] = (),
    outputs: Mapping[str, Any] | None = None,
    probabilities: Mapping[str, float] | None = None,
) -> PolicyDraft:
    return PolicyDraft(
        action=action,
        confidence=confidence,
        rationale=rationale,
        risks=risks,
        required_evidence=required,
        alternatives=alternatives,
        change_conditions=conditions,
        outputs=outputs or {},
        probabilities=dict(probabilities) if probabilities else {action: confidence},
    )


def _runner_up_alternative(classification: Classification) -> tuple[tuple[str, str], ...]:
    runner_up = classification.runner_up
    if not runner_up:
        return ()
    terms = classification.signals.get(runner_up, ())
    detail = f" ({', '.join(repr(term) for term in terms[:3])})" if terms else ""
    return ((runner_up, f"The request also matches {runner_up} signals{detail}."),)


def _slice_conflicts(context: DecisionContext) -> list[str]:
    slices = context.task.get("slices")
    if not isinstance(slices, (list, tuple)):
        return []
    owners: dict[str, int] = {}
    shared: set[str] = set()
    for item in slices:
        if not isinstance(item, Mapping):
            continue
        for path in _items(item.get("files") or item.get("writable_files")):
            owners[str(path)] = owners.get(str(path), 0) + 1
            if owners[str(path)] > 1:
                shared.add(str(path))
    return sorted(shared)


def _slice_dependencies(context: DecisionContext) -> bool:
    slices = context.task.get("slices")
    if not isinstance(slices, (list, tuple)):
        return False
    return any(isinstance(item, Mapping) and _items(item.get("depends_on") or item.get("dependencies")) for item in slices)


def irreversible(text: str) -> bool:
    return bool(_IRREVERSIBLE.search(text.lower()))


def option_descriptions(context: DecisionContext, key: str) -> dict[str, str]:
    """Map each candidate option to the caller's description, or to itself."""

    described = context.task.get(key)
    described = described if isinstance(described, Mapping) else {}
    return {item: str(described.get(item) or item) for item in context.available_actions}


def _named_options(request: str, options: tuple[str, ...], *, basenames: bool = False) -> list[str]:
    text = request.lower()
    named = []
    for option in options:
        forms = {option.lower()}
        if basenames:
            forms.add(option.lower().rsplit("/", 1)[-1])
        if any(re.search(rf"(?<![\w./-]){re.escape(form)}(?![\w/-])", text) for form in forms):
            named.append(option)
    return named


def _open_choice(context: DecisionContext, *, noun: str, key: str, basenames: bool = False) -> PolicyDraft:
    options = context.available_actions
    descriptions = option_descriptions(context, key)
    unsafe = [item for item in options if irreversible(f"{item} {descriptions[item]}")]
    failed = {str(item) for item in _items(context.current_state.get(f"failed_{noun}s"))}
    uniform = {item: round(1.0 / len(options), 4) for item in options}
    base = {"options": list(options), "irreversible_options": unsafe}
    if len(options) == 1 and not unsafe:
        return _common(
            context,
            action=options[0],
            confidence=0.95,
            rationale=f"Only one {noun} is available.",
            outputs={**base, "signal": "single-option"},
        )
    named = _named_options(_request(context), options, basenames=basenames)
    if len(named) == 1 and named[0] not in unsafe:
        exact = named[0].lower() in _request(context).lower()
        return _common(
            context,
            action=named[0],
            confidence=0.95 if exact else 0.88,
            rationale=f"The request names the {noun} {named[0]!r}.",
            outputs={**base, "signal": "named"},
        )
    preferred = [item for item in options if item not in unsafe and item not in failed] or list(options)
    risks = (f"Irreversible {noun}s stay with the main session: {', '.join(unsafe)}.",) if unsafe else ()
    return _common(
        context,
        action=preferred[0],
        confidence=0.5,
        rationale=f"No explicit signal picks one {noun}; the fork layer or the main session chooses.",
        risks=risks,
        required=(f"the {noun} a step needs, from its intent",),
        alternatives=tuple((item, f"Candidate {noun}.") for item in preferred[1:3]),
        outputs={**base, "signal": "none", "failed": sorted(failed)},
        probabilities=uniform,
    )


def _tier_outputs(base: Mapping[str, Any], tier: str) -> dict[str, Any]:
    return {**base, "tier": tier, "role": TIER_ROLES[tier]}


def evaluate(context: DecisionContext) -> PolicyDraft:
    """Evaluate a context without importing a model adapter or making external calls."""

    decision_type = context.decision_type
    if decision_type not in DECISION_TYPES:
        raise ValueError(f"unknown decision type {decision_type!r}")

    if decision_type == "intake-analysis":
        criteria = _acceptance_criteria(context)
        classification = score_classes(context)
        label = classification.label
        if not _request(context):
            return _common(
                context,
                action="clarify",
                confidence=0.99,
                rationale="No request text was provided.",
                required=("a one-sentence request",),
                outputs={"classification": "unclear", "readiness": "needs-clarification"},
            )
        if label == "unclear":
            return _common(
                context,
                action="clarify",
                confidence=0.77,
                rationale="The request does not match a single known task class.",
                risks=("Routing before classification can select the wrong playbook.",),
                required=("task type or an investigation goal",),
                alternatives=(("investigate", "Use investigation when the user wants understanding."),),
                outputs={"classification": label, "readiness": "needs-clarification", "signals": {}},
                probabilities=classification.probabilities(),
            )
        if label == "investigation" and not criteria:
            return _common(
                context,
                action="investigate",
                confidence=classification.confidence,
                rationale=f"{_signal_phrase(classification)} Repository facts come before a ticket.",
                required=("a question the investigation must answer",),
                alternatives=(("ready-for-grooming", "Groom instead when the user already wants a code change."),),
                outputs={"classification": label, "readiness": "needs-investigation", "signals": dict(classification.signals)},
                probabilities=classification.probabilities(),
            )
        ready = bool(criteria) and _has_finish_condition(context)
        return _common(
            context,
            action="ready-for-implementation" if ready else "ready-for-grooming",
            confidence=0.86 if ready else 0.74,
            rationale=_signal_phrase(classification),
            risks=() if criteria else ("Acceptance criteria are not yet explicit.",),
            required=() if ready else tuple(
                item for item, present in (("acceptance criteria", criteria), ("a finish condition", _has_finish_condition(context))) if not present
            ),
            alternatives=(("investigate", "Use investigation if repository facts are still unknown."),) + _runner_up_alternative(classification),
            conditions=("Change to clarify if the acceptance criteria alter a public contract.",),
            outputs={"classification": label, "readiness": "ready" if ready else "needs-grooming", "signals": dict(classification.signals)},
            probabilities=classification.probabilities(),
        )


    if decision_type == "grooming":
        criteria = _acceptance_criteria(context)
        request = _request(context).lower()
        missing: list[str] = []
        if not request:
            missing.append("request summary")
        if not criteria:
            missing.append("acceptance criteria")
        if not _has_finish_condition(context):
            missing.append("finish condition")
        if missing:
            return _common(
                context,
                action="needs-information",
                confidence=0.98,
                rationale=f"The ticket is missing required readiness fields: {', '.join(missing)}.",
                risks=("Dispatching without a finish predicate makes completion unverifiable.",),
                required=tuple(missing),
                outputs={"missing": missing, "ready": False},
            )
        open_questions = _items(context.task.get("open_questions"))
        decision_text = " ".join([request, *(str(item).lower() for item in criteria)])
        decision_match = _NEEDS_DECISION.search(decision_text)
        if open_questions or decision_match:
            cause = f"{len(open_questions)} open question(s) are recorded" if open_questions else f"the ticket says {decision_match.group()!r}"
            return _common(
                context,
                action="needs-decision",
                confidence=0.9,
                rationale=f"The ticket contains an unresolved behavior choice: {cause}.",
                risks=("Choosing one reading would create an unapproved public contract.",),
                required=("a human decision recorded in the ticket",),
                outputs={"missing": [], "ready": False, "open_questions": open_questions},
            )
        parallel = bool(context.constraints.get("parallelizable")) or bool(_INDEPENDENT.search(request))
        estimated = _int(context.task.get("estimated_changed_lines"))
        too_large = estimated is not None and estimated > MAX_CHANGED_LINES
        split = len(criteria) > 4 or bool(_SPLIT.search(request)) or too_large
        if split:
            reason = (
                f"the estimate of {estimated} changed lines exceeds {MAX_CHANGED_LINES}" if too_large
                else f"{len(criteria)} acceptance criteria exceed one reviewable concern" if len(criteria) > 4
                else "the request asks for decomposition"
            )
            rationale = f"The ticket is specified, but {reason}."
        else:
            rationale = "The ticket has a request, explicit acceptance criteria, and a finish condition."
        return _common(
            context,
            action="split" if split else "ready",
            confidence=0.8,
            rationale=rationale,
            risks=("File ownership is still required before parallel dispatch.",) if parallel else (),
            required=("file-level ownership and a conflict matrix",) if parallel else (),
            alternatives=(("ready", "Keep the unit intact when splitting would not add an independent check."),) if split else (),
            outputs={"missing": [], "ready": not split, "parallel_candidate": parallel},
        )


    if decision_type == "playbook-selection":
        playbook, confidence, rationale, classification, source = _route(context)
        alternatives = [item for item in _runner_up_alternative(classification) if item[0] != playbook]
        if playbook != "intake" and not _acceptance_criteria(context):
            alternatives.append(("intake", "Use intake when the ticket has not passed readiness."))
        probabilities = classification.probabilities() if playbook == classification.label else {playbook: confidence}
        return _common(
            context,
            action=playbook,
            confidence=confidence,
            rationale=rationale,
            risks=("The router must validate this recommendation against the route table.",),
            required=("the matched playbook's finish predicate",),
            alternatives=tuple(alternatives),
            conditions=("Change route when the request adds a different finish condition.",),
            outputs={
                "classification": classification.label,
                "playbook": playbook,
                "route_source": source,
                "signals": dict(classification.signals),
            },
            probabilities=probabilities,
        )


    if decision_type == "decomposition":
        request = _request(context).lower()
        files = _items(context.task.get("files") or context.task.get("touched_files"))
        shared = [str(item) for item in _items(context.task.get("shared_files") or context.task.get("conflicts"))] + _slice_conflicts(context)
        shared = list(dict.fromkeys(shared))
        dependencies = _items(context.task.get("dependencies")) or _slice_dependencies(context)
        estimated = _int(context.task.get("estimated_changed_lines"))
        base = {"estimated_files": len(files), "shared_files": shared, "estimated_changed_lines": estimated}
        if estimated is not None and estimated > MAX_CHANGED_LINES:
            return _common(
                context,
                action="split",
                confidence=0.99,
                rationale=f"The estimate of {estimated} changed lines exceeds the {MAX_CHANGED_LINES}-line slice boundary.",
                risks=("A large slice weakens reviewability and independent verification.",),
                required=("slice list, file ownership, and conflict matrix",),
                outputs={**base, "parallelizable": False, "shared_file_conflict": bool(shared)},
            )
        if shared:
            return _common(
                context,
                action="sequence",
                confidence=0.95,
                rationale=f"Candidate slices share writable files ({', '.join(shared[:5])}), so they must be serialized.",
                risks=("Concurrent writers could corrupt the shared file.",),
                required=("a conflict matrix naming the shared files",),
                alternatives=(("parallelize", "Use only after file ownership becomes disjoint."),),
                outputs={**base, "parallelizable": False, "shared_file_conflict": True},
            )
        if dependencies:
            return _common(
                context,
                action="sequence",
                confidence=0.92,
                rationale="A slice declares a dependency on earlier output, so the slices run in order.",
                risks=("Parallel dispatch would start a lane before its input exists.",),
                required=("the dependency order in the wave schedule",),
                alternatives=(("parallelize", "Use once no slice reads another slice's output."),),
                outputs={**base, "parallelizable": False, "shared_file_conflict": False, "dependencies": True},
            )
        if _INDEPENDENT.search(request) or (isinstance(context.task.get("slices"), (list, tuple)) and len(context.task["slices"]) > 1):
            return _common(
                context,
                action="parallelize",
                confidence=0.84,
                rationale="The context names independent work with disjoint files and no declared dependency.",
                risks=("Parallelism is safe only with one worktree per slice.",),
                required=("one worktree and one owner per slice", "conflict matrix"),
                alternatives=(("sequence", "Serialize if a later slice reads an earlier output."),),
                outputs={**base, "parallelizable": True, "shared_file_conflict": False},
            )
        return _common(
            context,
            action="single-slice",
            confidence=0.72,
            rationale="No independent boundary, dependency, or shared-file conflict is evidenced.",
            risks=("Re-cut if the implementation grows beyond one independently verifiable concern.",),
            required=("a check that passes without a later slice",),
            alternatives=(("split", "Split only when each part has its own acceptance check."),),
            outputs={**base, "parallelizable": False, "shared_file_conflict": False},
        )

    if decision_type == "tier-selection":
        request = _request(context).lower()
        complex_terms = sorted({match.group(0) for match in _COMPLEX_WORK.finditer(request)})
        mechanical_terms = sorted({match.group(0) for match in _MECHANICAL_WORK.finditer(request)})
        flags = [name for name in TIER_FLAGS if context.task.get(name)]
        pattern = bool(context.task.get("pattern"))
        mismatch = bool(context.current_state.get("tier_mismatch"))
        base = {
            "complex_signals": complex_terms,
            "flags": flags,
            "mechanical_signals": mechanical_terms,
            "pattern": pattern,
            "tier_mismatch": mismatch,
        }
        base["slice_like"] = slice_like(str(context.task.get("request") or ""))
        if mismatch:
            return _common(
                context,
                action="complex",
                confidence=0.99,
                rationale="The mechanical owner reported tier-mismatch, so the slice moves to the complex tier.",
                required=("the tier-mismatch report and its evidence",),
                outputs=_tier_outputs(base, "complex"),
            )
        if flags:
            return _common(
                context,
                action="complex",
                confidence=0.95,
                rationale=f"The slice is flagged {', '.join(flags)}.",
                risks=("A contract, data-shape, or boundary change needs design judgment, not a pattern copy.",),
                outputs=_tier_outputs(base, "complex"),
            )
        if not base["slice_like"]:
            return _common(
                context,
                action="complex",
                confidence=0.6,
                rationale=NOT_A_SLICE,
                outputs=_tier_outputs(base, "complex"),
            )
        if complex_terms and pattern:
            return _common(
                context,
                action="complex",
                confidence=0.9,
                rationale=f"The request names complex-tier work ({', '.join(repr(term) for term in complex_terms[:3])}).",
                risks=("A mechanical owner would copy a pattern where the slice needs a design decision.",),
                alternatives=(("mechanical", "Use only when the named work follows an existing pattern unchanged."),),
                outputs=_tier_outputs(base, "complex"),
            )
        if mechanical_terms and pattern:
            return _common(
                context,
                action="mechanical",
                confidence=0.9,
                rationale=f"The request is mechanical work ({', '.join(repr(term) for term in mechanical_terms[:3])}) that follows a named pattern.",
                conditions=("Report tier-mismatch if the slice turns out to change a contract or data shape.",),
                outputs=_tier_outputs(base, "mechanical"),
            )
        if pattern:
            return _common(
                context,
                action="mechanical",
                confidence=0.8,
                rationale="The slice follows a named pattern and names no complex-tier work.",
                alternatives=(("complex", "Use if the named pattern does not cover the whole slice."),),
                conditions=("Report tier-mismatch if the slice turns out to change a contract or data shape.",),
                outputs=_tier_outputs(base, "mechanical"),
            )
        if complex_terms:
            return _common(
                context,
                action="complex",
                confidence=0.6,
                rationale=f"The request names complex-tier work ({', '.join(repr(term) for term in complex_terms[:3])}) in its text only; a model may confirm it, and none may lower it.",
                risks=("A mechanical owner would copy a pattern where the slice needs a design decision.",),
                alternatives=(("mechanical", "Use only when the named work follows an existing pattern unchanged."),),
                outputs=_tier_outputs(base, "complex"),
            )
        if mechanical_terms:
            return _common(
                context,
                action="mechanical",
                confidence=0.6,
                rationale=f"The request is mechanical work ({', '.join(repr(term) for term in mechanical_terms[:3])}), but no pattern is named.",
                required=("the pattern to follow, as file:line",),
                alternatives=(("complex", "Use if no existing file shows the pattern."),),
                outputs=_tier_outputs(base, "mechanical"),
            )
        return _common(
            context,
            action="complex",
            confidence=0.6,
            rationale="No pattern or mechanical signal is evidenced; an unclear tier is complex.",
            required=("the pattern to follow, or the reason none exists",),
            alternatives=(("mechanical", "Use once a named pattern covers the whole slice."),),
            outputs=_tier_outputs(base, "complex"),
        )

    if decision_type == "model-selection":
        from .model_selection import select_model

        return select_model(context)

    if decision_type == "seat-model":
        from .seat_model import select_seat

        return select_seat(context)

    if decision_type == "dispatch-readiness":
        criteria = _acceptance_criteria(context)
        dependencies = _items(context.task.get("dependencies"))
        files = context.task.get("writable_files") or context.task.get("files")
        missing = []
        if not context.task.get("brief"):
            missing.append("standalone slice brief")
        if not criteria:
            missing.append("acceptance checks")
        if not context.task.get("verification_command"):
            missing.append("verification command")
        if not files:
            missing.append("writable file list")
        if missing:
            return _common(
                context,
                action="hold",
                confidence=0.99,
                rationale=f"The dispatch brief is incomplete: {', '.join(missing)}.",
                risks=("An incomplete brief causes scope drift and unverifiable completion.",),
                required=tuple(missing),
                outputs={"ready": False, "missing": missing},
            )
        if dependencies and not context.current_state.get("dependencies_satisfied", False):
            return _common(
                context,
                action="serialize",
                confidence=0.94,
                rationale=f"Declared dependencies are not satisfied: {', '.join(str(item) for item in dependencies[:5])}.",
                risks=("Dispatching now would make the lane depend on unfinished work.",),
                required=("evidence that all declared dependencies are satisfied",),
                outputs={"ready": False, "missing": [], "dependencies_satisfied": False},
            )
        if context.task.get("shared_file_conflict"):
            return _common(
                context,
                action="serialize",
                confidence=0.97,
                rationale="The slice has a shared-file conflict with another lane.",
                required=("the predecessor lane's completion evidence",),
                outputs={"ready": False, "missing": [], "dependencies_satisfied": True},
            )
        role = context.task.get("role") if context.task.get("role") in ROLES else "implementer"
        return _common(
            context,
            action="dispatch",
            confidence=0.87,
            rationale="The slice brief, writable files, acceptance checks, and verification command are present.",
            outputs={"ready": True, "missing": [], "role": role},
            conditions=("Hold if the conflict matrix changes before dispatch.",),
        )


    if decision_type == "runtime-progress":
        state = context.current_state
        phase = str(state.get("phase", "")).lower()
        blockers = _items(state.get("blockers"))
        attempts = _int(state.get("attempts")) or 0
        identical = _int(state.get("identical_results")) or 0
        next_action = str(state.get("next_action") or "").lower()
        base = {"phase": phase, "attempts": attempts}
        fence: tuple[int, str] | None = None
        if state.get("credentials_missing") or state.get("credentials_expired"):
            fence = (4, "Credentials are missing or expired.")
        elif next_action and _IRREVERSIBLE.search(next_action):
            fence = (3, f"The next action {next_action!r} is irreversible.")
        elif state.get("unblock_exhausted") or attempts >= UNBLOCK_ATTEMPT_LIMIT or identical >= IDENTICAL_RESULT_LIMIT:
            fence = (1, "The bounded unblock loop is exhausted or repeating identical results.")
        elif state.get("contract_ambiguity"):
            fence = (2, "Two interpretations change acceptance criteria or a public contract.")
        if fence:
            return _common(
                context,
                action="escalate",
                confidence=0.97,
                rationale=f"FENCE {fence[0]}: {fence[1]}",
                required=("the fence dossier for the human",),
                outputs={**base, "stalled": bool(state.get("stalled")), "fence": fence[0]},
            )
        if blockers or phase == "blocked":
            return _common(
                context,
                action="block",
                confidence=0.96,
                rationale="The lane has a recorded blocker and cannot silently continue.",
                required=("exact blocker text and the bounded unblock attempt log",),
                alternatives=(("escalate", f"Escalate after {UNBLOCK_ATTEMPT_LIMIT} attempts or {IDENTICAL_RESULT_LIMIT} identical results."),),
                outputs={**base, "stalled": True},
            )
        if state.get("stalled"):
            return _common(
                context,
                action="retry",
                confidence=0.82,
                rationale="The lane is marked stalled without a completed side effect.",
                risks=("Retry only with a distinct hypothesis or route to unblocker.",),
                required=("a new hypothesis and one changed variable",),
                alternatives=(("block", "Route to the unblocker when no distinct hypothesis remains."),),
                outputs={**base, "stalled": True},
            )
        if phase == "paused":
            return _common(
                context,
                action="pause",
                confidence=0.98,
                rationale="The lane is already at a safe paused state.",
                outputs={**base, "stalled": False},
            )
        return _common(
            context,
            action="continue",
            confidence=0.75,
            rationale="The lane has no recorded blocker, stall, or fence condition.",
            required=("a commit, check delta, captured artifact, or completed unit",),
            outputs={**base, "stalled": False},
        )


    if decision_type == "verification":
        assessment = assess_evidence(context)
        outputs = {
            "sufficient": assessment["sufficient"],
            "criteria_count": assessment["criteria_count"],
            "evidence_count": len(evidence_refs(context)),
            "failing_evidence": assessment["failed"],
            "uncovered_criteria": assessment["uncovered"],
        }
        if assessment["unavailable"]:
            return _common(
                context,
                action="block",
                confidence=0.93,
                rationale=f"The verification target is unavailable: {', '.join(assessment['unavailable'][:3])}.",
                required=("a reachable verification target",),
                outputs=outputs,
            )
        if assessment["failed"]:
            return _common(
                context,
                action="request-evidence",
                confidence=0.97,
                rationale=f"Captured artifacts report failures: {', '.join(assessment['failed'][:3])}.",
                risks=("A failing artifact disproves the criterion it covers.",),
                required=tuple(f"a passing re-run of {ref}" for ref in assessment["failed"][:5]),
                outputs=outputs,
            )
        if not assessment["sufficient"]:
            uncovered = assessment["uncovered"]
            return _common(
                context,
                action="request-evidence",
                confidence=0.99,
                rationale=(
                    f"Acceptance criteria {', '.join(str(item) for item in uncovered)} have no captured artifact."
                    if uncovered
                    else "The supplied artifacts do not cover the acceptance criteria."
                ),
                risks=("A green test command alone does not prove behavior not exercised by that test.",),
                required=tuple(f"evidence for acceptance criterion {index}" for index in uncovered) or ("at least one captured artifact",),
                outputs=outputs,
            )
        judged = [item.ref for _, item, _ in judged_evidence(context)]
        if judged:
            return _common(
                context,
                action="request-evidence",
                confidence=0.6,
                rationale=f"{len(judged)} artifact(s) carry captured output and no status, so the output must be read against its criterion.",
                required=tuple(f"a reading of {ref} against its criterion" for ref in judged[:5]),
                outputs={**outputs, "judged_evidence": judged},
            )
        return _common(
            context,
            action="accept",
            confidence=0.79,
            rationale="Each acceptance criterion has a distinct passing artifact of an allowed kind.",
            outputs=outputs,
            conditions=("Reopen verification if an artifact does not assert the named predicate.",),
        )


    if decision_type == "skill-improvement":
        overrides = _int(context.current_state.get("human_overrides")) or 0
        repeated = bool(context.current_state.get("repeated_pattern", False))
        if repeated or overrides >= 3:
            return _common(
                context,
                action="propose-change",
                confidence=0.83,
                rationale=f"{'A repeated failure pattern' if repeated else f'{overrides} human overrides'} are recorded.",
                risks=("The proposal must be reviewed and applied explicitly; model output cannot rewrite the skill.",),
                required=("the affected decision IDs and final outcomes",),
                outputs={"override_count": overrides, "repeated_pattern": repeated},
            )
        return _common(
            context,
            action="collect-evidence",
            confidence=0.78,
            rationale="There is not yet enough outcome evidence to change a workflow rule.",
            required=("more decisions with recorded outcomes or overrides",),
            outputs={"override_count": overrides, "repeated_pattern": repeated},
        )

    if decision_type == "tool-selection":
        return _open_choice(context, noun="tool", key="tools")

    if decision_type == "file-selection":
        return _open_choice(context, noun="file", key="file_summaries", basenames=True)

    raise AssertionError(f"unhandled decision type {decision_type}")
