"""Why is a company on the list? The main model's score split over groups of inputs.

Shapley values for trees add up to the score in log-odds, so they can be summed within a group.
Each date is refitted as in the rolling test, and the refit must give the stored scores.
"""

import numpy as np
import pandas as pd
import xgboost as xgb

from src.models import evaluate as ev
from src.models.data import BASELINE, RED_FLAGS, Prep
from src.models.ladder import XGB_FIXED, xgb_booster
from src.models.run import pct, table
from src.prices.features import price_inputs

GROUPS = {
    "losses": ["ni_ta", "ebit_ta", "ni_ta_missing", "ebit_ta_missing"],
    "accumulated losses": ["re_ta", "re_ta_missing"],
    "high debts": ["tl_ta", "tl_ta_missing"],
    "short-term liquidity": ["wc_ta", "wc_ta_missing"],
    "sales level": ["sales_ta", "sales_ta_missing"],
    "company size": ["log_assets"],
    "old or filled-in accounts": ["days_since_last_filing", "any_carried", "any_comparative"],
    "industry": [f"ff12_{g}" for g in range(1, 11)],
    "time of year": ["fiscal_Q1", "fiscal_Q2", "fiscal_Q3"],
    "share price level": ["log_price"],
    "share price fall": ["price_to_high", "return_3m", "return_1y"],
    "volatile share price": ["volatility"],
    "changed share identifier": ["new_cusip"],
    "share price data": ["price_age", "price_days", "has_price"],
    "restatement": ["restatement"], "auditor resigned": ["auditor_resignation"],
    "auditor dismissed": ["auditor_dismissal"], "late filing": ["late_filing"],
    "amended 10-K": ["amended_10k"], "going-concern doubt": ["going_concern"]}
PEERS = {"tl_ta": "Liabilities / assets", "ni_ta": "Net income / assets",
         "wc_ta": "Working capital / assets", "re_ta": "Retained earnings / assets"}
SEEDS, TOP = 5, 3


def contributions(columns, train, test, y, device) -> tuple[np.ndarray, pd.DataFrame]:
    """The model's score, and its Shapley values averaged over seeds, one column per input."""
    score, parts = np.zeros(len(test)), np.zeros((len(test), len(columns) + 1))
    for seed in range(SEEDS):
        model = xgb_booster(columns, XGB_FIXED, seed, device).fit(train[columns], y)
        score += model.predict_proba(test[columns])[:, 1] / SEEDS
        parts += model.get_booster().predict(
            xgb.DMatrix(test[columns]), pred_contribs=True) / SEEDS
    return score, pd.DataFrame(parts[:, :-1], columns=columns, index=test.index)


def grouped(parts: pd.DataFrame) -> pd.DataFrame:
    return pd.DataFrame({name: parts[[c for c in columns if c in parts]].sum(axis=1)
                         for name, columns in GROUPS.items()})


def top(values: np.ndarray) -> list[str]:
    """The names of the groups with the largest positive amounts, at most TOP of them."""
    names, order = np.array(list(GROUPS)), np.argsort(-values, axis=1)[:, :TOP]
    return ["; ".join(names[k] for k in best if v[k] > 0)
            for best, v in zip(order, values, strict=True)]


def flags_on_file(rows: pd.DataFrame) -> list[str]:
    """The red flags of each row, as facts from its filings."""
    names = {column: name for name, (column, *more) in GROUPS.items() if column in RED_FLAGS}
    return ["; ".join(names[f] for f in RED_FLAGS if r[f] == 1) for _, r in rows.iterrows()]


def peer_percentiles(listed: pd.DataFrame, panel: pd.DataFrame) -> pd.DataFrame:
    """Share of same-industry companies one year earlier with a lower value, 0 to 100."""
    out = pd.DataFrame(np.nan, index=listed.index, columns=[f"{c}_peers" for c in PEERS])
    groups = dict(list(panel.groupby(["scoring_date", "ff12"])))
    for (date, industry), rows in listed.groupby(["scoring_date", "ff12"]):
        peers = groups.get((date - pd.DateOffset(years=1), industry))
        if peers is None:
            continue
        for c in PEERS:
            past = np.sort(peers[c].dropna().to_numpy())
            if len(past):
                place = 100 * np.searchsorted(past, rows[c].to_numpy()) / len(past)
                out.loc[rows.index, f"{c}_peers"] = np.where(rows[c].isna(), np.nan, place)
    return out


def build(panel: pd.DataFrame, rows: pd.DataFrame, cfg: dict, window_days: int) -> pd.DataFrame:
    """One row per listed company and date: score, reasons and place among peers.

    `panel` holds every at-risk row before the vault, `rows` the scored ones."""
    prices = price_inputs(panel)
    own = [*BASELINE, *RED_FLAGS]
    assert sorted(c for g in GROUPS.values() for c in g) == sorted([*own, *prices.columns])
    listed = rows[ev.review_list(rows, rows["score"], cfg["capacity"], cfg["seed"])]
    out = []
    for date, wanted in listed.groupby("scoring_date"):
        past = panel[ev.training_rows(panel, date, window_days)]
        now = panel[(panel["scoring_date"] == date) & panel["cik"].isin(wanted["cik"])]
        prep = Prep(past, tuple(cfg["clip"]))
        train = prep(past)[own].join(prices).astype("float32")
        test = prep(now)[own].join(prices).astype("float32")
        y = past["label_main"].to_numpy().astype(int)
        for has, columns in ((True, [*own, *prices.columns]), (False, own)):
            some = test[(test["has_price"] == 1) == has]
            if some.empty:
                continue
            score, parts = contributions(columns, train, some, y, cfg["device"])
            here = wanted.set_index("cik").loc[now.loc[some.index, "cik"]].reset_index()
            out.append(pd.concat(
                [here[["scoring_date", "cik", "name", "ff12", "label_main", "score", *PEERS,
                       *RED_FLAGS]].rename(columns=lambda c: f"has_{c}" if c in RED_FLAGS else c),
                 grouped(parts).reset_index(drop=True)], axis=1).assign(refit=score))
    out = pd.concat(out, ignore_index=True)
    gap = (out["score"] - out["refit"]).abs().max()
    print(f"Largest gap between refit and stored scores: {gap:.1e}")
    assert gap < 1e-3 and len(out) == len(listed)
    values = out[list(GROUPS)]
    out["reasons"] = top(values.to_numpy())
    # Against the average company on the same list: what sets this one apart?
    out["apart"] = top((values - values.groupby(out["scoring_date"]).transform("mean")).to_numpy())
    flags = out[[f"has_{f}" for f in RED_FLAGS]].set_axis(RED_FLAGS, axis=1)
    out["flags"] = flags_on_file(flags)
    out = pd.concat([out, peer_percentiles(out, panel)], axis=1)
    return out.sort_values(["scoring_date", "score"], ascending=[True, False], ignore_index=True)


def report(why: pd.DataFrame) -> list[str]:
    last, failed = why["scoring_date"].max(), why["label_main"].astype(bool)
    given = why["reasons"].str.split("; ").explode().value_counts() / len(why)
    apart = why["apart"].str.split("; ").explode().value_counts() / len(why)

    def sets(column):
        found = why[column].str.split("; ").map(lambda r: "; ".join(sorted(r))).value_counts()
        return [f"{len(found):,}", f"{found.index[0]} ({pct(found.iloc[0] / len(why))})"]

    def place(v):
        return "n/a" if pd.isna(v) else f"{v:.0f}"
    best = why[why["scoring_date"] == last].head(10)
    return ["## Reasons for each name, 2015-2022", "",
            f"`data/marts/policy/reasons.parquet` holds {len(why):,} listed company-dates, each "
            f"with the {TOP} groups of inputs that raise its score most. Amounts are in log-odds "
            "against the model's average. They explain the score, not the failure.", "",
            *table(["Reason", f"Among the top {TOP}", f"Among the top {TOP}, against the list",
                    "Mean effect, company failed", "Mean effect, did not"],
                   [[name, pct(given.get(name, 0)), pct(apart.get(name, 0)),
                     f"{why.loc[failed, name].mean():+.2f}",
                     f"{why.loc[~failed, name].mean():+.2f}"]
                    for name in given.index.union(apart.index, sort=False) if name]),
            "\"Against the list\" subtracts the average company listed on the same date.", "",
            *table(["Reasons compare a company with", "Different sets", "Most common set"],
                   [["the model's average", *sets("reasons")],
                    ["the other companies on the list", *sets("apart")]]),
            f"{pct((why['flags'] != '').mean())} of listings have at least one red flag on "
            "file.", "",
            f"The ten highest scores on {last:%d %B %Y}. Percentiles compare a company with its "
            "industry one year earlier: 95 means a higher value than 95% of them.", "",
            *table(["Rank", "Score", "What sets it apart on the list", "Red flags on file",
                     *[f"{n}, percentile" for n in PEERS.values()]],
                   [[i, pct(r["score"]), r["apart"], r["flags"] or "none",
                     *[place(r[f"{c}_peers"]) for c in PEERS]]
                    for i, (_, r) in enumerate(best.iterrows(), 1)])]
