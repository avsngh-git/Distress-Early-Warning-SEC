"""Join panel and labels into the modelling table. The vault never leaves this file.

Rows with a scoring date on or after `models.vault_start` are filtered in the SQL, so nothing
downstream can score them by accident.
"""

import duckdb
import numpy as np
import pandas as pd

from src.ingest.common import ROOT, load_config

PANEL = ROOT / "data" / "marts" / "panel" / "panel.parquet"
LABELS = ROOT / "data" / "marts" / "labels" / "labels.parquet"

RED_FLAGS = ["restatement", "auditor_resignation", "auditor_dismissal", "late_filing",
             "amended_10k", "going_concern"]
# The ratios of the baseline block, in the order they are reported.
RATIOS = ["ni_ta", "tl_ta", "wc_ta", "re_ta", "ebit_ta", "sales_ta"]
# Extra inputs of the published scores.
EXTRA = ["be_tl", "cl_ca", "fu_tl", "chin"]
CONTINUOUS = [*RATIOS, "log_assets", "days_since_last_filing", *EXTRA]


def load(panel=PANEL, labels=LABELS, vault_start=None) -> pd.DataFrame:
    """Universe rows before the vault, with labels, red flags and net income a year earlier."""
    vault_start = vault_start or load_config()["models"]["vault_start"]
    rows = duckdb.sql(f"""
        SELECT p.*, l.* EXCLUDE (scoring_date, cik, in_universe),
               before.net_income_ttm AS net_income_ttm_last_year
        FROM '{panel}' p
        JOIN (SELECT *, false AS in_universe FROM '{labels}') l USING (scoring_date, cik)
        LEFT JOIN '{panel}' before
            ON before.cik = p.cik
           AND before.scoring_date = (p.scoring_date - INTERVAL 1 YEAR)::DATE
        WHERE p.in_universe AND (l.at_risk OR l.at_risk_second)
          AND p.scoring_date < DATE '{vault_start}'
        ORDER BY p.scoring_date, p.cik""").df()
    for column in ("scoring_date", "first_main_date", "first_second_date", "exit_date"):
        rows[column] = pd.to_datetime(rows[column])
    assert (rows["scoring_date"] < pd.Timestamp(vault_start)).all()
    return rows


def _over(numerator: pd.Series, denominator: pd.Series) -> pd.Series:
    return numerator / denominator.where(denominator > 0)


def add_features(rows: pd.DataFrame) -> pd.DataFrame:
    """Raw ratios and flags. Clipping and median fills need the training period: see Prep."""
    r, x = rows, rows.copy()
    ta = r["assets"]
    x["ni_ta"] = _over(r["net_income_ttm"], ta)
    x["tl_ta"] = _over(r["liabilities"], ta)
    x["wc_ta"] = _over(r["working_capital"], ta)
    x["re_ta"] = _over(r["retained"], ta)
    x["ebit_ta"] = _over(r["ebit_ttm"], ta)
    x["sales_ta"] = _over(r["revenue_ttm"], ta)
    x["log_assets"] = np.log(ta.where(ta > 0))
    x["be_tl"] = _over(r["equity"], r["liabilities"])
    x["cl_ca"] = _over(r["cur_liab"], r["cur_assets"])
    x["fu_tl"] = _over(r["pretax_income_ttm"] + r["dna_ttm"], r["liabilities"])
    ni, last = r["net_income_ttm"], r["net_income_ttm_last_year"]
    x["chin"] = _over(ni - last, ni.abs() + last.abs())
    x["intwo"] = ((ni < 0) & (last < 0)).astype(float)
    x["oeneg"] = (r["liabilities"] > ta).astype(float)

    items = ["assets", "net_income_ttm", "liabilities", "working_capital", "retained", "ebit_ttm",
             "revenue_ttm"]
    x["any_carried"] = r[[f"{i}_carried" for i in items]].any(axis=1).astype(float)
    x["any_comparative"] = r[["net_income_ttm_comparative", "revenue_ttm_comparative",
                              "op_income_ttm_comparative"]].any(axis=1).astype(float)
    for flag in RED_FLAGS[:-1]:
        x[flag] = (r[f"n_{flag}"] > 0).astype(float)
    x["going_concern"] = r["going_concern"].astype(float)
    x["negative_equity"] = (r["equity"] <= 0).astype(float)
    x["ff12"] = r["ff12"].fillna(12).astype(int)
    return x.copy()


class Prep:
    """Clip to the training 1st and 99th percentiles, then fill with the training median."""

    def __init__(self, train: pd.DataFrame, clip=(0.01, 0.99)):
        self.bounds = train[CONTINUOUS].quantile(list(clip))
        self.medians = train[CONTINUOUS].clip(*self.bounds.to_numpy(), axis=1).median()

    def __call__(self, rows: pd.DataFrame) -> pd.DataFrame:
        low, high = self.bounds.to_numpy()
        x = rows[CONTINUOUS].clip(low, high, axis=1).fillna(self.medians)
        for ratio in RATIOS:
            x[f"{ratio}_missing"] = rows[ratio].isna().astype(float)
        for column in ("any_carried", "any_comparative", "intwo", "oeneg", *RED_FLAGS):
            x[column] = rows[column]
        for group in [g for g in range(1, 12) if g != 11]:  # 12 (Other) is the reference
            x[f"ff12_{group}"] = (rows["ff12"] == group).astype(float)
        for quarter in ("Q1", "Q2", "Q3"):  # the 10-K is the reference
            x[f"fiscal_{quarter}"] = (rows["fiscal_quarter"] == quarter).astype(float)
        return x


BASELINE = [*RATIOS, "log_assets", "days_since_last_filing",
            *[f"{r}_missing" for r in RATIOS], "any_carried", "any_comparative",
            *[f"ff12_{g}" for g in range(1, 11)], "fiscal_Q1", "fiscal_Q2", "fiscal_Q3"]
ALTMAN = ["wc_ta", "re_ta", "ebit_ta", "be_tl"]
OHLSON = ["log_assets", "tl_ta", "wc_ta", "cl_ca", "oeneg", "ni_ta", "fu_tl", "intwo", "chin"]
