"""Which playbook a request belongs to: word signals per class, and the state and handoffs that
outrank them."""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
import re
from typing import Mapping

from .draft import acceptance_criteria, observed_text, request_text
from .pull_requests import HELD_BACK, NAMED_PULL_REQUEST, SHIP, SHIPPING, as_words
from .schema import MAX_CHOICE_OPTIONS, PLAYBOOKS, DecisionContext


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
    ("pr-stack", ((r"stack(?:ed)? prs?", 2.0), (r"gh stack", 2.0), (r"split (?:the |this |my )?(?:branch|pr|diff)", 2.0), (r"(?:open|raise|create) (?:a |the )?(?:draft )?(?:pr|pull request)", 1.5), (SHIP, 1.4))),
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
    (name, tuple((re.compile(rf"\b(?:{pattern})\b"), weight) for pattern, weight in signals))
    for name, signals in CLASS_SIGNALS
)
_PRIORITY = {name: index for index, (name, _) in enumerate(CLASS_SIGNALS)}
ROUTER = Path(__file__).resolve().parents[1] / "skills" / "vistack" / "SKILL.md"
_ROUTE_ROW = re.compile(r"^\| `([a-z0-9-]+)` \| (.+?) \|\s*$", re.M)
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
_NOT_A_TICKET = re.compile(r"\[image #\d+\]|\b(?:prs?|pull requests?)\s*(?:#\s*)?\d+\b", re.IGNORECASE)
_TICKET_REFERENCE = re.compile(
    r"(?i:\b(?:issues?|tickets?)\s*(?:#\s*)?\d+\b|/issues/\d+\b)|(?<![\w#&/])#\d+\b"
    r"|\b(?!(?:UTF|SHA|ISO|RFC|GPT|MD|HTTP|TLS|SSL|ES|COVID|IPV)-)[A-Z][A-Z0-9]{1,9}-\d+\b"
)
_QUOTED = re.compile(r"```.*?(?:```|\Z)|`[^`\n]*`|\"[^\"]*\"|“[^”]*”", re.DOTALL)
_CROSS_CUTTING = re.compile(r"\b(?:large|cross-cutting|many services|program|multi-phase|multiple repos(?:itories)?)\b")


def _supporting_text(context: DecisionContext) -> str:
    rest = {key: value for key, value in context.task.items() if key not in {"request", "title", "description", "summary"}}
    return " ".join(observed_text(rest)).lower()


def _unquoted(text: str) -> str:
    return _QUOTED.sub(" ", text)


def _quoted(text: str) -> str:
    return " ".join(match.group() for match in _QUOTED.finditer(text))


def _groomed(context: DecisionContext) -> bool:
    if acceptance_criteria(context) or any(context.task.get(key) for key in ("issue", "ticket", "issue_url", "ticket_url")):
        return True
    text = " ".join(observed_text(context.task))
    return bool(_TICKET_REFERENCE.search(_NOT_A_TICKET.sub(" ", text)))


def _own_words(context: DecisionContext) -> str:
    return as_words(_unquoted(request_text(context)).lower())


def _names_pull_request(context: DecisionContext) -> bool:
    return bool(NAMED_PULL_REQUEST.search(_own_words(context)))


def held_back(context: DecisionContext, playbook: str) -> bool:
    """Whether ``playbook`` would ship a pull request against a refusal or a condition."""

    return playbook == "pr-stack" and bool(HELD_BACK.search(request_text(context).lower()))


def _runs_on_autopilot(context: DecisionContext) -> str | None:
    own = _unquoted(request_text(context)).lower()
    if _AUTOPILOT_MODE.search(own):
        return "The request names autopilot as its run mode."
    if _UNATTENDED.search(_UNATTENDED_NOUN.sub(" ", own)) and _groomed(context):
        return "The request asks for an unattended run of a groomed unit."
    return None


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

    request = request_text(context)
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
        for regex, weight in compiled:
            best = 0.0
            for text, source_weight in sources:
                found = regex.search(as_words(text) if regex.pattern == SHIPPING.pattern else text) if text else None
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


def signal_phrase(classification: Classification) -> str:
    terms = classification.signals.get(classification.label, ())
    if terms:
        return f"The request matches {classification.label} signals: {', '.join(repr(term) for term in terms[:4])}."
    return f"Supporting task fields match {classification.label} signals."


def runner_up_alternative(classification: Classification) -> tuple[tuple[str, str], ...]:
    runner_up = classification.runner_up
    if not runner_up:
        return ()
    terms = classification.signals.get(runner_up, ())
    detail = f" ({', '.join(repr(term) for term in terms[:3])})" if terms else ""
    return ((runner_up, f"The request also matches {runner_up} signals{detail}."),)


def select_playbook(context: DecisionContext) -> tuple[str, float, str]:
    playbook, confidence, rationale, _, _ = route(context)
    return playbook, confidence, rationale


def route(context: DecisionContext) -> tuple[str, float, str, Classification, str]:
    matched = _matched_route(context)
    playbook, confidence, _, classification, source = matched
    if held_back(context, playbook):
        rationale = "The request points at shipping a pull request but carries a refusal or a condition, so it is read first."
        return playbook, min(confidence, MULTI_ASK_CONFIDENCE), rationale, classification, source
    asks = [name for name in classification.ranked() if classification.scores[name] >= MULTI_ASK_SCORE]
    if source != "signals" or len(asks) < MULTI_ASK_CLASSES:
        return matched
    rationale = f"The request asks for {len(asks)} kinds of work ({', '.join(asks)}), so no single route is evident."
    return playbook, min(confidence, MULTI_ASK_CONFIDENCE), rationale, classification, source


def _matched_route(context: DecisionContext) -> tuple[str, float, str, Classification, str]:
    request = request_text(context).lower()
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
        return "babysit", 0.9, signal_phrase(classification), classification, "signals"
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
        return classification.label, classification.confidence, signal_phrase(classification), classification, "signals"
    if _CROSS_CUTTING.search(request):
        return "multi-phase-plan", 0.78, "The request describes cross-cutting work without a narrower route.", classification, "signals"
    if not acceptance_criteria(context):
        if _names_pull_request(context):
            rationale = "The request names an existing pull request but no route, so what to do with it is open."
            return "intake", 0.6, rationale, classification, "default"
        return "intake", 0.78, "The request matches no route and has no acceptance criteria yet.", classification, "default"
    return "feature", 0.62, "The request has acceptance criteria but no stronger route signal.", classification, "default"


@lru_cache(maxsize=1)
def route_descriptions() -> dict[str, str]:
    """Each playbook's "Match when" text from the router's route table, the one home of it."""

    try:
        text = ROUTER.read_text(encoding="utf-8")
    except OSError:
        return {}
    _, found, rest = text.partition("| Playbook | Match when |")
    return {match.group(1): match.group(2).strip() for match in _ROUTE_ROW.finditer(rest.split("\n\n", 1)[0])} if found else {}


def candidate_playbooks(context: DecisionContext) -> tuple[str, ...]:
    """Keep each choice question within Laya's documented option budget, its exit included."""

    if context.available_actions:
        candidates = [item for item in context.available_actions if item in PLAYBOOKS]
    else:
        candidates = []
    if not candidates:
        selected, _, _ = select_playbook(context)
        family = {
            "intake": ("intake", "investigation", "feature", "bug-fix", "refactor", "prototype"),
            "investigation": ("investigation", "prototype", "multi-phase-plan", "intake"),
            "bug-fix": ("bug-fix", "blocker", "qa-verification", "investigation", "intake"),
            "feature": ("feature", "design-implementation", "prototype", "multi-phase-plan", "intake"),
            "refactor": ("refactor", "multi-phase-plan", "prototype", "intake"),
            "maintenance": ("maintenance", "refactor", "bug-fix", "investigation", "intake"),
            "crash-hunt": ("crash-hunt", "bug-fix", "investigation", "intake"),
            "perf-issue": ("perf-issue", "prototype", "investigation", "feature", "multi-phase-plan"),
            "pr-stack": ("pr-stack", "qa-verification", "babysit"),
            "babysit": ("babysit", "session-pickup", "pause-safely", "blocker"),
            "session-pickup": ("session-pickup", "babysit", "pause-safely"),
            "improve": ("improve", "authoring-skill", "investigation", "intake"),
        }
        # The runner-up classes carry real signal from the request; the family adds the
        # routes a human most often corrects toward.
        ranked = [item for item in score_classes(context).ranked()[:3] if item in PLAYBOOKS]
        routes = family.get(selected, (selected, "intake", "investigation", "multi-phase-plan"))
        if selected == "intake" and _names_pull_request(context):
            routes = ("intake", "pr-stack", "babysit", "qa-verification")
        candidates = [selected, *ranked, *routes]
    return tuple(dict.fromkeys(item for item in candidates if item in PLAYBOOKS))[: MAX_CHOICE_OPTIONS - 1]
