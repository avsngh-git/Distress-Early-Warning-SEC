"""Parse every Form 25-NSE into one row: issuer, security, rule paragraph, acceptance time.

Rule 12d2-2(b) is a removal forced by the exchange (a delisting label). 12d2-2(a) covers
redemptions, maturities and completed mergers (a merger signal). The rule is structured
data in the form, so no text reading is needed. A Form 25-NSE is listed under both the
exchange and the issuer: the issuer comes from the <issuer> block.
"""

import re
from pathlib import Path

import pandas as pd

ISSUER_CIK = re.compile(r"<issuer>.*?<cik>\s*(\d+)\s*</cik>", re.S)
SECURITY = re.compile(r"<descriptionClassSecurity>(.*?)</descriptionClassSecurity>", re.S)
RULE = re.compile(r"<ruleProvision>.*?12d2-2\s*(\([a-d]\))", re.S)
ACCEPTED = re.compile(r"<ACCEPTANCE-DATETIME>(\d{14})")
FILED = re.compile(r"FILED AS OF DATE:\s*(\d{8})")
# A class of common equity. Warrants, rights, units, preferred and debt are other classes.
COMMON = re.compile(r"common|ordinary|class [a-c]\b|shares|stock|depositary", re.I)
NOT_COMMON = re.compile(
    r"^\W*(redeemable\s+)?(warrant|right|unit|preferred|preference)|notes?\s+due|debenture|"
    r"\bnotes?\b.*\bdue\b|\bbonds?\b|depositary shares,? each representing a .*preferred",
    re.I,
)


def is_common(security: str) -> bool:
    return bool(COMMON.search(security)) and not NOT_COMMON.search(security)


def parse(text: str) -> dict:
    def get(pattern):
        m = pattern.search(text)
        return m[1].strip() if m else None

    security = re.sub(r"\s+", " ", get(SECURITY) or "")
    return {
        "issuer_cik": int(get(ISSUER_CIK)) if get(ISSUER_CIK) else None,
        "security": security,
        "rule": get(RULE),
        "is_common": is_common(security),
        # The SEC header's acceptance time is US Eastern.
        "accepted_et": pd.to_datetime(get(ACCEPTED), format="%Y%m%d%H%M%S")
        if get(ACCEPTED) else None,
        "filed": pd.to_datetime(get(FILED), format="%Y%m%d").date() if get(FILED) else None,
    }


def parse_folder(folder: Path) -> pd.DataFrame:
    rows = [{"accession": p.stem, **parse(p.read_text("latin-1"))}
            for p in sorted(folder.glob("*.txt"))]
    return pd.DataFrame(rows)
