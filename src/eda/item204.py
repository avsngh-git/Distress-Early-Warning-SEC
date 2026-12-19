"""Rule-based triage of Item 2.04 8-Ks: credit distress, or routine debt events?

Item 2.04 covers any event that accelerates or increases an obligation. That includes early
redemptions, refinancings and merger-triggered repurchase rights, which are not distress.
A first pass for counting labels; module 5 owns the final rules.
"""

import html
import re
from pathlib import Path

HEADING = re.compile(r"item\s*(\d\.\d\d)", re.I)
TITLE = re.compile(
    r"triggering events? that accelerates?.{0,160}?(off[- ]balance[- ]sheet arrangement|"
    r"financial obligation)s?", re.I)
# Contract boilerplate and denials that mention default without one having happened.
NOT_A_DEFAULT = re.compile(
    r"\b(no|not|without|absence of|any|neither|if an?|upon an?|such as an?)\s+(\w+\s+){0,3}?"
    r"(events? of )?defaults?\b|"
    r"\b(customary|certain|specified|following|other|for|include|contains?)\s+(\w+\s+){0,2}?"
    r"events of default\b|\bupon the company.s default\b", re.I)
DISTRESS = re.compile(
    r"event of default|notices? of (event of )?default|default notice|in default|defaulted|"
    r"(constitut|declar|alleg|occurr)\w* .{0,40}default|"
    r"fail(ed|ure) to (make|pay|repay|comply|meet)|"
    r"did not (make|pay|repay)|unable to (pay|repay|make)|forbear|foreclos|chapter (7|11)|"
    r"bankruptcy petition|reservation of rights|borrowing base deficiency|demand(ed|ing)? "
    r"(for )?(immediate )?(re)?payment", re.I)
# An actual default outweighs any amount of redemption wording around it.
ACTUAL = re.compile(
    r"notice of (event of )?default|event of default (has |had |currently )?(occurred|exists)",
    re.I)
ROUTINE = re.compile(
    r"redemption|redeem|fundamental change|change (of|in) control|tender offer|make-whole|"
    r"right to (require|convert)|refinanc|prepa(y|id)|satisf\w+ and discharg|"
    r"consummation of the merger|conversion (rate|right|period)", re.I)


def read_text(path: Path) -> str:
    raw = path.read_text("utf-8", "replace")
    raw = re.sub(r"(?is)<(script|style|ix:header).*?</\1>", " ", raw)
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", raw))).strip()


def sections(text: str) -> dict[str, str]:
    """Longest block of text under each item heading."""
    marks = [(m.start(), m[1]) for m in HEADING.finditer(text)]
    ends = [start for start, _ in marks[1:]] + [len(text)]
    out: dict[str, str] = {}
    for (start, item), end in zip(marks, ends, strict=False):
        if end - start > len(out.get(item, "")):
            out[item] = text[start:end]
    return out


def item204_text(text: str) -> str:
    """Text under Item 2.04, plus the items it refers to when it is only a cross-reference."""
    parts = sections(text)
    section = parts.get("2.04", "")
    referred = [parts[i] for i in dict.fromkeys(HEADING.findall(section[10:])) if i in parts]
    if len(TITLE.sub(" ", section)) < 600:
        section = " ".join([section, *referred]) if referred else text
    return TITLE.sub(" ", section)


def classify(text: str, items: str) -> str:
    if "1.03" in items:
        return "bankruptcy"
    body = item204_text(text)
    body = NOT_A_DEFAULT.sub(" ", body)
    distress = len(DISTRESS.findall(body))
    routine = len(ROUTINE.findall(body))
    if ACTUAL.search(body) or (distress and distress >= routine):
        return "default"
    if routine:
        return "routine"
    return "unclear"
