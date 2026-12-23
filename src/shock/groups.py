"""Who was a client on a cut date, and which companies they are compared with.

The cut is 3 May: 2024 is the ban, 2022 and 2023 are ordinary years treated the same way. Only
what was filed before the cut decides a group, except that audit firms which took on BF Borgers
clients after the ban are left out of the comparison in every year.
"""

import duckdb
import numpy as np
import pandas as pd

from src.ingest.common import ROOT, STAGED
from src.models.vault import BAN, BORGERS

PANEL = ROOT / "data" / "marts" / "panel" / "panel.parquet"
LABELS = ROOT / "data" / "marts" / "labels" / "labels.parquet"
FORM_AP = f"{STAGED}/pcaob_form_ap.parquet"


def cohort(cut: str, scoring_date: str, largest_firm: int, form_ap=FORM_AP, panel=PANEL,
           labels=LABELS) -> pd.DataFrame:
    """Companies in the universe on the scoring date just before the cut, with their audit firm.
    `client` marks BF Borgers clients, `pool` the companies they may be compared with."""
    return duckdb.sql(f"""
        WITH ap AS (SELECT * FROM '{form_ap}'
                    WHERE issuer_cik IS NOT NULL AND audit_report_type LIKE 'Issuer%'),
        latest AS (
            SELECT issuer_cik AS cik, firm_id FROM ap WHERE filing_date < TIMESTAMP '{cut}'
            QUALIFY row_number() OVER (PARTITION BY issuer_cik
                                       ORDER BY audit_report_date DESC, filing_date DESC) = 1),
        size AS (SELECT firm_id, count(*) AS firm_issuers FROM latest GROUP BY 1),
        at_ban AS (
            SELECT issuer_cik, firm_id FROM ap WHERE filing_date < TIMESTAMP '{BAN}'
            QUALIFY row_number() OVER (PARTITION BY issuer_cik
                                       ORDER BY audit_report_date DESC, filing_date DESC) = 1),
        took AS (
            SELECT DISTINCT firm_id FROM ap WHERE audit_report_date >= DATE '{BAN}'
              AND issuer_cik IN (SELECT issuer_cik FROM at_ban WHERE firm_id = {BORGERS}))
        SELECT * FROM (
        SELECT p.cik, a.firm_id, s.firm_issuers, p.ff12, p.assets, p.revenue_ttm, p.net_income_ttm,
               p.liabilities, p.equity, p.days_since_last_filing, l.at_risk, l.going_concern,
               a.firm_id = {BORGERS} AS client,
               a.firm_id <> {BORGERS} AND s.firm_issuers <= {largest_firm}
                   AND p.afs IN ('4-NON', '5-SML')
                   AND a.firm_id NOT IN (SELECT firm_id FROM took WHERE firm_id IS NOT NULL)
                   AND p.cik NOT IN (SELECT issuer_cik FROM ap WHERE firm_id = {BORGERS}) AS pool
        FROM '{panel}' p JOIN latest a USING (cik) JOIN size s USING (firm_id)
        JOIN '{labels}' l ON l.cik = p.cik AND l.scoring_date = p.scoring_date
        WHERE p.in_universe AND p.scoring_date = DATE '{scoring_date}' AND NOT l.deregistered
          AND NOT l.exited)
        WHERE client OR pool ORDER BY cik""").df()


def match(banned: pd.DataFrame, pool: pd.DataFrame, neighbours: int) -> pd.DataFrame:
    """For each banned company the `neighbours` pool companies of its industry closest in log
    assets, used again if needed. One row per pair; companies without assets are not matched."""
    pairs = []
    pool = pool[(pool["assets"] > 0) & pool["ff12"].notna()]
    banned = banned[(banned["assets"] > 0) & banned["ff12"].notna()]
    groups = {k: (g["cik"].to_numpy(), np.log(g["assets"].to_numpy(float)))
              for k, g in pool.groupby("ff12")}
    for r in banned.itertuples():
        if r.ff12 not in groups:
            continue
        cik, size = groups[r.ff12]
        near = np.argsort(np.abs(size - np.log(r.assets)), kind="stable")[:neighbours]
        pairs += [(r.cik, c, 1 / len(near)) for c in cik[near]]
    return pd.DataFrame(pairs, columns=["cik", "other", "weight"])


def gap(pairs: pd.DataFrame, value: pd.Series) -> dict:
    """Mean of `value` (by cik) for the matched companies, for their comparison companies, and the
    gap. Its standard error treats matched sets as independent, so it only scales the ranking."""
    p = pairs.assign(own=pairs["cik"].map(value), other=pairs["other"].map(value)).dropna()
    if p.empty:
        return {"n": 0, "own": np.nan, "other": np.nan, "gap": np.nan, "se": np.nan}
    p["weight"] /= p.groupby("cik")["weight"].transform("sum")
    sets = p.assign(o=p["other"] * p["weight"]).groupby("cik").agg(own=("own", "first"),
                                                                   other=("o", "sum"))
    d = sets["own"] - sets["other"]
    return {"n": len(sets), "own": sets["own"].mean(), "other": sets["other"].mean(),
            "gap": d.mean(), "se": d.std(ddof=1) / np.sqrt(len(d)) if len(d) > 1 else np.nan}


def pretend_bans(companies: pd.DataFrame, value: pd.Series, neighbours: int,
                 fewest: int) -> pd.DataFrame:
    """The same gap when each comparison firm with at least `fewest` clients is taken as the banned
    one: its clients against matched clients of the other comparison firms."""
    pool = companies[companies["pool"]]
    out = []
    for firm, own in pool.groupby("firm_id"):
        if len(own) >= fewest:
            out.append({"firm_id": firm,
                        **gap(match(own, pool[pool["firm_id"] != firm], neighbours), value)})
    return pd.DataFrame(out)


def rank_p(real: float, pretend: pd.Series) -> float:
    """Two-sided randomization p-value: how often a pretend ban is at least as extreme."""
    pretend = pretend.fillna(0)  # a firm with no gap at all has 0 / 0 after scaling
    return (1 + (pretend.abs() >= abs(real)).sum()) / (1 + len(pretend))
