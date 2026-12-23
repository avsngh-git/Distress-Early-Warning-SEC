"""Rules that read filing texts: auditor changes (8-K Item 4.01) and going-concern opinions.

Each rule returns a category and the sentence that decided it, so every call can be checked
by reading one line.
"""

import re

from src.eda.item204 import read_text, sections

__all__ = ["auditor_change", "going_concern", "read_text"]

SENTENCE = re.compile(r"[^.;]*(?:[.;]|$)")

# Item 4.01: who ended the engagement.
RESIGN = re.compile(
    r"\bresign(ed|ation|s)?\b|declin(ed|es|ing) to stand for re-?(election|appointment)|"
    r"(decided|elected|determined|informed [^.]{0,80}?that it would) not to stand for "
    r"re-?(election|appointment)|will not stand for re-?(election|appointment)|"
    r"(notified|informed|advised) [^.]{0,120}?(that it|of its decision) (would|will|to) "
    r"(cease|no longer|not continue)|ceased (its )?(client|auditor)[- ]relationship",
    re.I,
)
DISMISS = re.compile(
    r"\bdismiss(ed|al|ing)?\b|\bterminat(ed|ion) (the )?(engagement|services|relationship)|"
    r"approved (the )?(engagement|appointment) of [^.]{0,150}?(to )?replace|"
    r"\bdecided to (change|replace)|\bwas (replaced|removed)\b",
    re.I,
)
# The audit practice joined another firm: no decision by either side about this client.
FIRM_MERGER = re.compile(
    r"(practice|firm|partners)[^.]{0,120}?(merg|combin|join|acquir|integrat)|"
    r"(merg|combin|acquisition|acquired)[^.]{0,120}?(practice|accounting firm|audit firm)",
    re.I,
)


def _first_sentence(text: str, pattern: re.Pattern) -> str | None:
    for s in SENTENCE.findall(text):
        if pattern.search(s):
            return s.strip()[:400]
    return None


def item401_text(text: str) -> str:
    parts = sections(text)
    return parts.get("4.01") or text


def auditor_change(text: str) -> tuple[str, str | None]:
    """'resignation', 'dismissal', 'firm_merger' or 'unclear', and the deciding sentence.

    A firm merger outranks both, because the former firm usually "resigns" when its
    practice moves; neither side then chose to end the audit.
    """
    body = item401_text(text)[:8000]
    merger = _first_sentence(body, FIRM_MERGER)
    if merger:
        return "firm_merger", merger
    resign = _first_sentence(body, RESIGN)
    dismiss = _first_sentence(body, DISMISS)
    if resign and (not dismiss or body.find(resign) <= body.find(dismiss)):
        return "resignation", resign
    if dismiss:
        return "dismissal", dismiss
    return "unclear", None


# Going concern, in the auditor's report only (risk factors and notes also use the phrase).
REPORT_HEADING = re.compile(
    r"report of (the )?independent (registered )?(public )?(certified )?(public )?"
    r"(account(ing|ants?)( firm)?|auditors?)|independent auditors?['’]?s?['’]? report", re.I)
DOUBT = re.compile(
    r"(raise|raises|raised|indicate|indicates|create|creates)[^.]{0,80}?substantial doubt"
    r"[^.]{0,160}?going concern|substantial doubt[^.]{0,160}?ability to continue as a going "
    r"concern", re.I)
NOT_DOUBT = re.compile(
    r"alleviat|no longer|not raise|does not|did not|has been resolved|whether", re.I)
REPORT_SPAN = 12000  # characters read after each report heading
# Elsewhere in the 10-K the company may say its auditor raised the doubt ("our auditors have
# expressed substantial doubt"), often when the report itself is filed as an image or exhibit.
AUDITOR_SAYS = re.compile(
    r"(auditor|accountant|accounting firm)s?\W{0,3}[^.;]{0,200}?\b(raised|expressed|included|"
    r"includes|contains|contained|issued|stated|indicated|indicate)\b[^.;]{0,250}?"
    r"(substantial doubt|going concern)", re.I)
HEDGE = re.compile(
    r"\b(may|might|could|would|if|unless|whether|prior|previous|in the event)\b", re.I)


def report_sections(text: str) -> list[str]:
    return [text[m.start():m.start() + REPORT_SPAN] for m in REPORT_HEADING.finditer(text)]


def going_concern(text: str) -> tuple[str, str | None]:
    """'going_concern', 'no_report_doubt' (phrase elsewhere only) or 'no_report'.

    The auditor states the doubt in its own paragraph ("raise substantial doubt about its
    ability to continue as a going concern"), or the company says the auditor did. A
    sentence saying the doubt was alleviated, or a hedged one ("may express"), does not count.
    """
    reports = report_sections(text)
    for report in reports:
        for s in SENTENCE.findall(report):
            if DOUBT.search(s) and not NOT_DOUBT.search(s):
                return "going_concern", s.strip()[:400]
    for s in SENTENCE.findall(text):
        if AUDITOR_SAYS.search(s) and not HEDGE.search(s) and not NOT_DOUBT.search(s):
            return "going_concern", s.strip()[:400]
    return ("no_report_doubt" if reports else "no_report"), None
