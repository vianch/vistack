"""What may leave this machine or be written to a file: text with credentials removed, cut to size."""

from __future__ import annotations

from functools import lru_cache
import re
from typing import Any, Collection, Iterable, Mapping


REDACTED = "[REDACTED]"
# "pass" alone is a test result; behind the name of an account or a service it is a password.
_SENSITIVE_KEY = re.compile(
    r"(token|secret|password|cookie|credential|private.?key|passwd|passphrase|pwd(?![a-z])|api[_-]?key|authorization|(?<![a-z])auth(?![a-z])"
    r"|(?:db|database|sql|pg|postgres|mongo|redis|ftp|ldap|mail|smtp|ssh|admin|root|user|login)[_-]?pass(?![a-z]))",
    re.I,
)
_WORKING_DIRECTORY_KEY = re.compile(r"(?:old)?pwd", re.I)
_DIRECTORY = re.compile(r"[\\\"']*(?:[/~]|\$(?:[({]|PWD)|[A-Za-z]:[\\/])")


# Under these keys each option of the fork sits beside its own description or odds. An option such
# as "src/auth/session.ts" only looks like the name of a credential there.
_BY_OPTION = frozenset({"criteria", "file_summaries", "probabilities", "tools"})


def safe_names(names: Iterable[str], known: Mapping[str, str] | None = None) -> dict[str, str]:
    """Each name with its credentials removed. Names that would then read alike are numbered in the
    order given, so a choice among them stays a choice; ``known`` holds the names already given."""

    known = known or {}
    safe = {name: known.get(name) or _scrubbed_name(name) for name in names}
    taken = {*known.values(), *(name for name, text in safe.items() if name == text)}
    numbers: dict[str, int] = {}
    for name, text in safe.items():
        if name == text or name in known:
            continue
        unique = text
        while unique in taken:
            numbers[text] = numbers.get(text, 1) + 1
            unique = f"{text} ({numbers[text]})"
        taken.add(unique)
        safe[name] = unique
    return safe


def redact(value: Any, *, max_string: int | None = 2400, names: Mapping[str, str] | None = None) -> Any:
    """Return a JSON-safe copy with credentials removed from its text, its keys, and every field a
    key names as one. An entry of ``names`` replaces the text or key it equals, so one option has
    one name everywhere."""

    return _redacted(value, max_string, names or {}, frozenset())


def _redacted(value: Any, max_string: int | None, names: Mapping[str, str], options: Collection[str]) -> Any:
    if value is None or isinstance(value, (bool, int, float)):
        return value
    if isinstance(value, Mapping):
        fields = {str(key): item for key, item in value.items()}
        found = {}
        for (key, item), name in zip(fields.items(), safe_names(fields, names).values()):
            if _is_credential_flag(key, item):
                found[name] = item
            elif key not in options and _names_credential(key, name, item):
                found[name] = REDACTED
            else:
                found[name] = _redacted(item, max_string, names, {*names, *names.values()} if key in _BY_OPTION else frozenset())
        return found
    if isinstance(value, (list, tuple)):
        return [_redacted(item, max_string, names, frozenset()) for item in value]
    text = value if isinstance(value, str) else str(value)
    text = names.get(text) or scrub_secrets(text)
    return text if max_string is None or len(text) <= max_string else text[:max_string] + "...[truncated]"


def _is_credential_flag(key: str, item: Any) -> bool:
    return key in ("credentials_missing", "credentials_expired") and isinstance(item, bool)


def _is_working_directory(key: str, value: Any) -> bool:
    return bool(_WORKING_DIRECTORY_KEY.fullmatch(key)) and isinstance(value, str) and bool(_DIRECTORY.match(value))


def _names_credential(key: str, name: str, item: Any) -> bool:
    """A key that carried its own credential, such as a command line, describes its value instead."""

    return bool(_SENSITIVE_KEY.search(key)) and REDACTED not in name and not _is_working_directory(key, item)


# A runner prints its verdict last, so the excerpt keeps the tail. 2,000 characters keep three
# excerpts inside Ollama's 6,000-character state.
OUTPUT_MAX_LINES = 60
OUTPUT_MAX_CHARS = 2000
TRIMMED = "...[earlier output trimmed]\n"

_TEST_COUNT = re.compile(r"\d{1,6}")
_TEST_COUNT_NOUN = re.compile(
    r"[ \t]+(?:passed|passing|failed|failing|failures?|errors?|skipped|pending|checks?|tests?|specs?|suites?|assertions?|warnings?)\b", re.I
)
_PHRASE_WORD = re.compile(r"[a-z]{2,}")
_PHRASE_NEXT_WORD = re.compile(r"[ \t]+[a-z]{2,}\b")
_REST_OF_LINE = re.compile(r"[^\n]*")


def _not_a_credential(match: re.Match[str]) -> bool:
    value, text, end = match.group("value"), match.string, match.end()
    if _is_working_directory(match.group("key"), value):
        return True
    if "\n" in match.group("gap"):
        return bool(_REST_OF_LINE.match(text, end).group().strip())
    if _TEST_COUNT.fullmatch(value):
        return bool(_TEST_COUNT_NOUN.match(text, end))
    return match.group("sep") == ":" and bool(_PHRASE_WORD.fullmatch(value)) and bool(_PHRASE_NEXT_WORD.match(text, end))


def _blank_value(match: re.Match[str]) -> str:
    value = match.group("value")
    quote = next((mark for mark in ('\\"', '"', "'") if value.startswith(mark)), "")
    closed = quote and len(value) > len(quote) and value.endswith(quote)
    return f"{match.group('head')}{quote}[REDACTED]{quote if closed else ''}"


def _blank_assigned(match: re.Match[str]) -> str:
    return match.group(0) if _not_a_credential(match) else _blank_value(match)


# A command can print a credential inside its own output, and that output goes to hosted models
# and to the history file. Key names are not enough there, so the text itself is scrubbed. Long
# hex strings (git SHAs, checksums) are left alone: they are not secrets, and only a sensitive
# key in front of one, ``secret=<hex>``, blanks it.
#
# This runs on text a repository or a command controls, so every pattern must finish in time
# close to linear in its length: no two alternatives of a repeated group may match the same
# backslash, and a run of word characters is entered once, at its start.
_SECRET_KEY = rf"(?<![\w-])(?:(?=[\w-]*{_SENSITIVE_KEY.pattern})[\w-]+|[\w-]*private[^\w\n-]key[\w-]*)"
_QUOTED_VALUE = (
    r'\\"(?:[^\\\n]|\\\\\\"|\\\\|\\[^"\\\n])*(?:\\"|\\?(?=\n)|\\?$)'
    r"|\"(?:[^\"\\\n]|\\.)*\"?"
    r"|'(?:[^'\\\n]|\\.)*'?"
)
_BARE_VALUE = r"[^\s\"',;&)}\]]+"
_NOT_REDACTED = r"(?!(?:\\?[\"'])?\[REDACTED\])"
# "authorization: required for admins" is a sentence; a scheme written in lower case is not.
_SENTENCE = (
    r"(?!(?:bearer|basic|digest|token|api-?key|hmac|negotiate|ntlm|oauth|signature|aws4)\b)"
    r"(?-i:[a-z]{2,}[ \t]+[a-z]{2,}(?:-[a-z]+)*(?![\w=-]))"
)
_CREDENTIAL_FLAG = r"--(?!no-)(?:[\w-]*[_-])?(?:password|passwd|passphrase|pwd|token|secret|cookie|credentials?|api[_-]?key|(?:access|private|secret)[_-]key)"
_AFTER_A_MENTION = (
    r"(?-i:a|an|and|are|as|at|be|before|but|by|can|cannot|does|fails|flag|for|from|has|if|in|instead|into|is|it|may|must|needs|not|on"
    r"|only|option|or|parameter|should|so|takes|that|the|then|to|unless|value|via|was|when|which|while|will|with|without)"
    r"[.,:;!?)\"'`]*(?:\s|$)"
)
_SECRET_PATTERNS = (
    (
        re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----[\s\S]*?(?:-----END [A-Z0-9 ]*PRIVATE KEY-----|\Z)"),
        "[REDACTED]",
    ),
    # The headers come before the provider shapes, which would leave their scheme or their tail.
    (re.compile(r"(?P<head>(?<![\w-])(?:set-)?cookie:[ \t]*)(?!\\?[\"'])(?=[^\s=;]{0,200}[=;])[^\n]+", re.I), r"\g<head>[REDACTED]"),
    (
        re.compile(
            rf"(?P<head>(?<![\w-])(?:proxy-)?authorization:[ \t]*)(?!{_SENTENCE})[a-z][\w-]*[ \t]+{_NOT_REDACTED}"
            rf"(?:[\w-]+=(?=[^\s=])[^\n]*|{_BARE_VALUE})",
            re.I,
        ),
        r"\g<head>[REDACTED]",
    ),
    (re.compile(r"(?<=[a-z0-9+.-])://[^\s/:@]*:[^\s/@]+@", re.I), "://[REDACTED]@"),
    # The first part ends where a new token could start, so a run of "eyJ-" is read once.
    (re.compile(r"(?<![A-Za-z0-9])eyJ(?:(?![_-]eyJ)[A-Za-z0-9_-]){8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]*"), "[REDACTED]"),
    (re.compile(r"\bBearer\s+[A-Za-z0-9._~+/=-]{16,}", re.I), "[REDACTED]"),
    (
        re.compile(r"\bBasic\s+(?:(?=[A-Za-z0-9+/]*[0-9+/])[A-Za-z0-9+/]{8,}={0,2}|[A-Za-z0-9+/]{8,}={1,2})"),
        "[REDACTED]",
    ),
    (re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"), "[REDACTED]"),
    (re.compile(r"\bgh[pousr]_[A-Za-z0-9]{36,}|\bgithub_pat_[A-Za-z0-9_]{22,}"), "[REDACTED]"),
    (re.compile(r"\bsk-[A-Za-z0-9_-]{20,}|\b(?:sk|pk|rk)_(?:live|test)_[A-Za-z0-9]{10,}|\bxox[abprs]-[A-Za-z0-9-]{10,}"), "[REDACTED]"),
    (re.compile(r"\bAIza[A-Za-z0-9_-]{35,}|\bnpm_[A-Za-z0-9]{36,}|\bhf_[A-Za-z0-9]{30,}"), "[REDACTED]"),
    (re.compile(r"(?P<hook>\bhooks\.slack\.com/(?:services|workflows|triggers)/)[A-Za-z0-9_/+-]+", re.I), r"\g<hook>[REDACTED]"),
    (
        re.compile(
            r"(?P<name>secret[ _-]?(?:access[ _-]?)?key\W{1,4}(?:\[[^\]\n]{0,24}\]\W{1,4})?(?:is\W{1,4})?)[A-Za-z0-9/+]{40}(?![A-Za-z0-9/+])", re.I
        ),
        r"\g<name>[REDACTED]",
    ),
    (
        re.compile(
            rf"(?P<head>(?P<key>{_SECRET_KEY})(?:\\?[\"'])?[ \t]*(?P<sep>[=:])(?P<gap>[ \t]*(?:\r?\n[ \t]*)?))"
            rf"{_NOT_REDACTED}(?P<value>{_QUOTED_VALUE}|(?:(?:Bearer|Basic|Digest|Token)[ \t]+)?{_BARE_VALUE})",
            re.I,
        ),
        _blank_assigned,
    ),
    (
        re.compile(
            rf"(?P<head>(?<![\w-]){_CREDENTIAL_FLAG}[ \t]+(?:\\\r?\n[ \t]*)?){_NOT_REDACTED}"
            rf"(?![-<>|]|\\\r?\n|{_AFTER_A_MENTION})(?P<value>{_QUOTED_VALUE}|{_BARE_VALUE})",
            re.I,
        ),
        _blank_value,
    ),
)


def scrub_secrets(text: str) -> str:
    """Replace secret-shaped substrings in command output with ``[REDACTED]``."""

    if len(text) < 5:
        return text
    for pattern, replacement in _SECRET_PATTERNS:
        text = pattern.sub(replacement, text)
    return text


_scrubbed_name = lru_cache(maxsize=1024)(scrub_secrets)


def trim_output(text: str, *, max_lines: int = OUTPUT_MAX_LINES, max_chars: int = OUTPUT_MAX_CHARS) -> str:
    lines = scrub_secrets(text).rstrip().splitlines()
    tail = "\n".join(lines[-max_lines:])
    if len(lines) <= max_lines and len(tail) <= max_chars:
        return tail
    return TRIMMED + tail[-max(1, max_chars - len(TRIMMED)) :]


def output_trimmed(text: str | None) -> bool:
    return bool(text) and text.startswith(TRIMMED)
