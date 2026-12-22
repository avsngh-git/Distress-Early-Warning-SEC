"""Exploratory: which engineered inputs help gradient boosting catch more events?

Five groups, written down before the run (ANALYSIS_PLAN.md, 2026-12-22), each added to the model at
its fixed settings, then all together. Everything uses the scoring date's row, earlier rows of the
company, other companies on the same date, or label windows that had closed by then.
Usage: python -m src.models.features   Output: reports/validation/feature_groups.md
"""

import numpy as np
import pandas as pd

from src.ingest.common import ROOT, load_config
from src.models import errors
from src.models import evaluate as ev
from src.models.data import BASELINE, RED_FLAGS
from src.models.ladder import boosting, with_inputs
from src.models.run import Rolling, pct, points, table

OUT = ROOT / "reports/validation/feature_groups.md"
SCORES = ROOT / "data/marts/models/feature_scores.parquet"
INPUTS = [*BASELINE, *RED_FLAGS]
YEARS_CAP = 20  # years of cash for a company that burns none, and the cap on coverage
CHOOSE_BEFORE = pd.Timestamp("2019-01-01")


def over(a, b):
    return a / b.where(b > 0)


def year_ago(rows: pd.DataFrame, columns: list[str]) -> pd.DataFrame:
    """The same company's values one year earlier, on the index of `rows`."""
    last = rows[["cik", "scoring_date", *columns]].copy()
    last["scoring_date"] += pd.DateOffset(years=1)
    last = rows[["cik", "scoring_date"]].merge(last, how="left", on=["cik", "scoring_date"])
    return last.set_axis(rows.index)


def cash(rows):
    last = year_ago(rows, ["assets", "cash"])
    burn, interest = -rows["op_cash_ttm"], rows["interest_expense_ttm"]
    years = over(rows["cash"], burn).mask(burn <= 0, YEARS_CAP).clip(upper=YEARS_CAP)
    cover = over(rows["ebit_ttm"], interest).mask(interest <= 0, YEARS_CAP)
    return {"cash_ta": over(rows["cash"], rows["assets"]),
            "cash_cl": over(rows["cash"], rows["cur_liab"]),
            "ocf_ta": over(rows["op_cash_ttm"], rows["assets"]),
            "cash_years": years,
            "interest_cover": cover.clip(-YEARS_CAP, YEARS_CAP),
            "interest_ta": over(interest, rows["assets"]),
            "assets_change": over(rows["assets"], last["assets"]) - 1,
            "cash_change": over(rows["cash"], last["cash"]) - 1}


def trends(rows):
    ratios = ["tl_ta", "ni_ta", "wc_ta", "ebit_ta"]
    last = year_ago(rows, [*ratios, "revenue_ttm"])
    out = {f"{c}_1y": rows[c] - last[c] for c in ratios}
    out["sales_growth"] = over(rows["revenue_ttm"], last["revenue_ttm"]) - 1
    # Two scoring dates back is four to nine months; a longer gap means missed dates.
    old = rows.sort_values(["cik", "scoring_date"]).groupby("cik")[
        ["scoring_date", "assets", "tl_ta", "ni_ta", "wc_ta"]].shift(2).reindex(rows.index)
    near = (rows["scoring_date"] - old["scoring_date"]).dt.days <= 300
    for c in ("tl_ta", "ni_ta", "wc_ta"):
        out[f"{c}_6m"] = (rows[c] - old[c]).where(near)
    out["assets_6m"] = (over(rows["assets"], old["assets"]) - 1).where(near)
    return out


def flags(rows):
    last = year_ago(rows, ["going_concern", "negative_equity", "late_filing"])
    ordered = rows.sort_values(["cik", "scoring_date"])
    past = ordered.groupby("cik")["going_concern"].rolling(8, min_periods=1).mean()
    return {"late_streak": rows["late_streak"], "n_late_filing": rows["n_late_filing"],
            "n_amended_10k": rows["n_amended_10k"],
            "n_flags": rows[[*RED_FLAGS, "negative_equity"]].sum(axis=1),
            "going_concern_new": rows["going_concern"].gt(last["going_concern"])
            .astype(float).where(last["going_concern"].notna()),
            "negative_equity_new": rows["negative_equity"].gt(last["negative_equity"])
            .astype(float).where(last["negative_equity"].notna()),
            "late_new": rows["late_filing"].gt(last["late_filing"])
            .astype(float).where(last["late_filing"].notna()),
            "going_concern_share": past.droplevel(0).reindex(rows.index)}


def peers(rows):
    x = rows.assign(cash_ta=over(rows["cash"], rows["assets"]))
    group = x.groupby(["scoring_date", "ff12"])
    names = ["tl_ta", "ni_ta", "wc_ta", "re_ta", "cash_ta"]
    out = {f"{c}_vs_peers": x[c] - group[c].transform("median") for c in names}
    return out | {f"{c}_rank": group[c].rank(pct=True) for c in ("tl_ta", "ni_ta", "log_assets")}


def industry(rows):
    last = year_ago(rows, ["revenue_ttm"])
    x = rows.assign(growth=over(rows["revenue_ttm"], last["revenue_ttm"]) - 1,
                    loss=(rows["net_income_ttm"] < 0).astype(float))
    group = x.groupby(["scoring_date", "ff12"])
    # The label window of the row one year earlier has closed by this scoring date.
    rate = group["label_main"].mean().rename("industry_distress").reset_index()
    market = x.groupby("scoring_date")["label_main"].mean().rename("market_distress")
    rate = rate.merge(market.reset_index(), on="scoring_date")
    rate["scoring_date"] += pd.DateOffset(years=1)
    seen = x[["scoring_date", "ff12"]].merge(rate, how="left", on=["scoring_date", "ff12"])
    seen.index = rows.index
    return {"industry_distress": seen["industry_distress"],
            "market_distress": seen["market_distress"],
            "industry_growth": group["growth"].transform("median"),
            "industry_losses": group["loss"].transform("mean")}


GROUPS = {"cash": cash, "trends": trends, "flags": flags, "peers": peers, "industry": industry}


def build(rows: pd.DataFrame, group: str) -> pd.DataFrame:
    x = pd.DataFrame(GROUPS[group](rows), index=rows.index).astype(float)
    return x.replace([np.inf, -np.inf], np.nan)


def main() -> None:
    cfg = load_config()["models"]
    r = Rolling(cfg)
    rows = r.rows[r.rows["at_risk"]]
    built = {g: build(rows, g) for g in GROUPS}
    built["all"] = pd.concat(built.values(), axis=1)
    models = {"fixed": boosting(INPUTS)} | {g: with_inputs(x) for g, x in built.items()}
    scores = r.score(rows, models, jobs=3)
    pd.concat([rows.loc[scores.index, ["scoring_date", "cik"]], scores],
              axis=1).to_parquet(SCORES, index=False)

    early = rows.loc[scores.index, "scoring_date"] < CHOOSE_BEFORE
    parts = {"2015-2022": scores, "2015-2018": scores[early], "2019-2022": scores[~early]}
    caught = {k: r.caught(rows, s) for k, s in parts.items()}
    chosen = caught["2015-2018"][list(built)].mean().idxmax()
    body = []
    for name in models:
        row = [name, built[name].shape[1] if name in built else ""]
        for part in parts:
            c = caught[part]
            row.append(pct(c[name].mean()))
            if name != "fixed":
                diff, span, _ = r.compare(c, rows, name, "fixed")
                row[-1] += f"; {points(diff, span)}"
        body.append([*row, f"{ev.auc_by_date(rows, scores[name], 'label_main'):.3f}"])
    best = errors.best_rows(errors.scored_rows("boosting"))
    miss = best[~best["caught"]]
    low = set(miss.loc[errors.causes(miss).str.startswith("Some warning"), "cik"])
    whole = caught["2015-2022"]
    listed = {n: ev.review_list(rows, scores[n], cfg["capacity"], cfg["seed"]) for n in models}
    lines = ["# Engineered inputs on gradient boosting, 2015-2022", "",
             "Generated by `python -m src.models.features`. Exploratory; the vault was not read.",
             "Each cell is the share of events caught by a 2% list, then the difference from the",
             "fixed model in points with its 95% interval.", "",
             *table(["Inputs added", "How many", *parts, "AUC"], body),
             f"Chosen on 2015-2018: **{chosen}**. Its fair score is the 2019-2022 column.", "",
             *table(["Inputs added", "Events gained", "Events lost",
                     f"Of the {len(low)} low-ranked misses", "Listed rows that led to distress"],
                    [[n, int((whole[n] & ~whole["fixed"]).sum()),
                      int((whole["fixed"] & ~whole[n]).sum()),
                      int(whole.loc[whole.index.isin(low), n].sum()),
                      pct(rows.loc[s.index, "label_main"][s].mean())]
                     for n, s in listed.items()])]
    OUT.write_text("\n".join(lines))
    print("\n".join(lines))


if __name__ == "__main__":
    main()
