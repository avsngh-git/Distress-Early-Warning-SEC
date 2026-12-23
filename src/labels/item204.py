"""Item 2.04 filings prepared for blind reading: the relevant text, with names and dates masked.

Each filing gets a random reading id, because the accession number gives away the filer
and the year. The readers (Claude in the project thread, and a person for about 100 of
them) see only the id and the masked excerpt. Verdicts are joined back by id.

Definition of distress (notebook 01, section 12, agreed): the company missed a payment,
broke a loan term, or was forced to repay because its condition got worse. Mergers,
voluntary repayments, refinancings and asset sales do not count.
"""

import hashlib
import re

from src.eda.item204 import TITLE, item204_text

EXCERPT_CHARS = 3500
REREAD_CHARS = 12000  # second reading of excerpts that showed no trigger

MONTHS = (r"(jan(uary)?|feb(ruary)?|mar(ch)?|apr(il)?|may|june?|july?|aug(ust)?|"
          r"sep(t(ember)?)?|oct(ober)?|nov(ember)?|dec(ember)?)\.?")
DATE = re.compile(
    rf"\b{MONTHS}\s+\d{{1,2}}(st|nd|rd|th)?,?\s+(19|20)\d\d\b|"
    rf"\b\d{{1,2}}\s+{MONTHS},?\s+(19|20)\d\d\b|"
    rf"\b{MONTHS},?\s+(19|20)\d\d\b|"
    r"\b\d{1,2}/\d{1,2}/(19|20)?\d\d\b|\b(19|20)\d\d-\d\d-\d\d\b", re.I)
YEAR = re.compile(r"\b(19|20)\d\d\b")
DAY = re.compile(rf"\b{MONTHS}\s+\d{{1,2}}(st|nd|rd|th)?\b", re.I)
# Organisations named in the text: lenders, trustees, counterparties, the filer itself.
SUFFIX = (r"(inc|incorporated|corp|corporation|co|company|llc|l\.l\.c|lp|l\.p|llp|ltd|limited|"
          r"plc|n\.a|bank|trust|holdings?|group|partners|capital|fund|ag|s\.a|n\.v|b\.v)\b\.?")
ENTITY = re.compile(rf"\b(?:[A-Z][\w&'\-]*\.?,?\s+){{1,6}}(?i:{SUFFIX})")
GENERIC = re.compile(r"^((the|this|such|our|its|each|said|any|a|an)\s+)+\S+$", re.I)
CAPWORD = re.compile(r"^[A-Z][A-Za-z&'\-]{2,}$")
COMMON_WORDS = {
    "the", "and", "company", "corporation", "inc", "group", "holdings", "international",
    "american", "national", "general", "united", "first", "global", "energy", "capital",
    "resources", "technologies", "technology", "systems", "services", "pharmaceuticals",
    "financial", "industries", "partners", "trust", "bank", "new", "north", "south",
}


def reading_id(accession: str, salt: str = "item204") -> str:
    return hashlib.sha256(f"{salt}:{accession}".encode()).hexdigest()[:10]


def name_patterns(names: list[str]) -> list[re.Pattern]:
    """Each filer name in full, without its legal suffix, and its distinctive first word."""
    out: set[str] = set()
    for name in names:
        name = re.sub(r"\s+", " ", re.sub(r"[/\\]\w+[/\\]?$", "", name or "")).strip()
        if not name:
            continue
        out.add(name)
        core = re.sub(rf"[,\s]+{SUFFIX}\s*$", "", name, flags=re.I).strip()
        if len(core) >= 3:
            out.add(core)
        first = core.split(" ")[0].strip(",.")
        if len(first) >= 4 and first.lower() not in COMMON_WORDS:
            out.add(first)
    return [re.compile(rf"\b{re.escape(n)}\b", re.I) for n in sorted(out, key=len, reverse=True)]


def _entity(m: re.Match) -> str:
    """A named organisation becomes [PARTY]; "the Company" and lowercase words stay."""
    words = m[0].split()
    if GENERIC.match(m[0].strip()) or not words[-1][0].isupper():
        return m[0]
    return "[COMPANY]" if "[COMPANY]" in m[0] else "[PARTY]"


def mask(text: str, names: list[str]) -> str:
    for p in name_patterns(names):
        text = p.sub("[COMPANY]", text)
    text = ENTITY.sub(_entity, text)
    text = DATE.sub("[DATE]", text)
    text = DAY.sub("[DATE]", text)
    text = YEAR.sub("[YEAR]", text)
    return re.sub(r"(\[(COMPANY|PARTY)\][\s,]*){2,}", r"\1", text)


DEFINED = re.compile(r"\[(?:PARTY|COMPANY)\][,\s]*\(\s*(?:the\s+|collectively,?\s+)?[“\"']"
                     r"([^”\"']{2,40})[”\"']")
ROLES = re.compile(
    r"^(company|borrowers?|lenders?|agent|administrative agent|collateral agent|trustee|"
    r"holders?|purchasers?|investors?|issuer|guarantors?|parent|seller|buyer|bank|"
    r"note ?holders?|debtors?|subsidiar(y|ies)|registrant|we|us|our)$", re.I)
FIRST_ITEM = re.compile(r"\bitem\s*\d\.\d\d\b", re.I)


def mask_defined_terms(text: str) -> str:
    """Short names a filing defines for a masked party, such as [PARTY] ("Obsidian")."""
    for term in {m[1].strip() for m in DEFINED.finditer(text)}:
        if not ROLES.match(term) and len(term) >= 2:
            text = re.sub(rf"\b{re.escape(term)}\b", "[PARTY]", text)
    return text


def section_text(text: str) -> str:
    """Item 2.04 with the items it refers to; without a usable section, the text from the
    first item heading on, so the cover page does not fill the excerpt."""
    body = item204_text(text)
    if len(body) >= len(text) * 0.9:
        m = FIRST_ITEM.search(text)
        body = text[m.start():] if m else text
    return TITLE.sub(" ", body)


def excerpt(text: str, names: list[str], chars: int = EXCERPT_CHARS,
            whole: bool = False) -> str:
    """The Item 2.04 section (with the items it refers to), masked and cut to length.
    With whole=True, the whole filing from its first item heading on."""
    if whole:
        m = FIRST_ITEM.search(text)
        body = TITLE.sub(" ", text[m.start():] if m else text)
    else:
        body = section_text(text)
    body = re.sub(r"\s+", " ", body).strip()
    return mask_defined_terms(mask(body, names))[:chars]
