"""What a request says about a pull request: asking to ship it, holding that back, or only
naming it. ``routing`` reads these."""

from __future__ import annotations

import re


# A pull request link, with the "PR" or "PR:" that may introduce it.
_LINK = re.compile(r"(\b(?:prs?|pull requests?):? +)?<?https?://[^\s<>]{1,200}?/pull/\d+(?:[/#?][^\s,;!)>]*)?>?")


def as_words(text: str) -> str:
    """Reduce each pull request link to words, so no pattern has to know about links."""

    return _LINK.sub(lambda link: link[1].rstrip(": ") if link[1] else "this pr", text)


# The lookahead keeps "the PR list page" on its own route.
_PR = r"(?:prs?|pull requests?)(?=\s*(?:$|[.,;:!?)#\d]|https?:)|\s+(?:to|ready|merge|merged|mergeable|through|as|and|so|for|until|now|please|today|is)\b)"
_OWN_PR = rf"(?:my|our|this|the) (?:[\w-]+ )?{_PR}"
# Under pause and resume (1.5): run control outranks shipping, which may push.
SHIP = "|".join((
    rf"(?:take|carry|get|drive|bring) {_OWN_PR}.{{0,30}}\b(?:merge|mergeable|ready[- ](?:to|for)[- ]merge)",
    rf"(?:address|fix|resolve|handle|deal with|respond to|reply to)\b.{{0,40}}\b(?:review|reviewers?|comments|feedback|approvals?)\b.{{0,20}}\bon (?:my|our) (?:open )?{_PR}",
    rf"(?:get|request) (?:more )?(?:reviewers?|approvals?)\b.{{0,30}}\bon (?:my|our) (?:open )?{_PR}",
    rf"(?:mark|flip|move) {_OWN_PR} (?:as |to )?ready(?! (?:state|status|badge|flag|label))|(?:my|our) {_PR}.{{0,40}}\b(?:mark|flip|move) it (?:as |to )?ready",
    rf"(?:push|shepherd) {_OWN_PR} through",
))
SHIPPING = re.compile(rf"\b(?:{SHIP})\b")
# A refusal or a condition anywhere: no sharp answer may ship against the operator's word.
HELD_BACK = re.compile(
    r"\b(?:\w+n['’]t|(?:do|does|did|is|are|was|were|ca|wo|should|would|could|has|have|had|must|need|ai)nt"
    r"|not|never|cannot|no need|until|unless|if|once|after|yet|wait|hold off|before (?:you|we|i))\b"
)
NAMED_PULL_REQUEST = re.compile(
    r"\b(?:(?:my|our|the|this|that|their) (?:[\w-]+ )?(?:prs?|pull requests?)|(?:prs?|pull requests?) ?#? ?\d+)\b"
)
