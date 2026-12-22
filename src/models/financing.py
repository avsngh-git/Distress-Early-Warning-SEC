"""Exploratory: do signs of new borrowing and share sales catch more very small companies?

Rules written before the run (ANALYSIS_PLAN.md, 2026-12-22). Fixed settings, no tuning.
Usage: python -m src.models.financing   Output: reports/validation/financing.md
"""

import duckdb
import numpy as np
import pandas as pd

from src.ingest.common import ROOT, STAGED, load_config
from src.models import evaluate as ev
from src.models.features import CHOOSE_BEFORE, over
from src.models.ladder import with_prices
from src.models.run import Rolling, pct, points, table
from src.prices.features import price_inputs

OUT = ROOT / "reports/validation/financing.md"
SCORES = ROOT / "data/marts/models/financing_scores.parquet"
SMALL = 1e7  # assets in dollars
ITEMS = {"n_agreement": "1.01", "n_new_debt": "2.03", "n_share_sale": "3.02"}
# The value of a tag in one filing, zero if it is not there.
SUMS = {"notes": ["ConvertibleNotesPayableCurrent", "ConvertibleNotesPayableNoncurrent"],
        "debt": ["ConvertibleDebtCurrent", "ConvertibleDebtNoncurrent"],
        "derivatives": ["DerivativeLiabilitiesCurrent", "DerivativeLiabilitiesNoncurrent"]}
TOTALS = ["ConvertibleNotesPayable", "ConvertibleDebt", "DerivativeLiabilities"]
SHARES = ["CommonStockSharesOutstanding", "CommonStockSharesIssued"]


def filings_8k() -> pd.DataFrame:
    return duckdb.sql(f"""
        SELECT cik, filing_date::TIMESTAMP AS filed, coalesce(items, '') AS items
        FROM '{STAGED}/submissions_filings.parquet' WHERE form IN ('8-K', '8-K/A')
    """).df()


def balances() -> pd.DataFrame:
    """Convertible notes, derivative liabilities and share count per 10-K or 10-Q. A balance that
    is not reported counts as zero; a share count that is not reported is missing. Convertible
    notes and convertible debt are two names for one balance, so the larger is taken."""
    tags = [t for group in SUMS.values() for t in group] + TOTALS + SHARES
    columns = ", ".join(f"arg_max(value, ddate) FILTER (tag = '{t}') AS {t}" for t in tags)
    summed = {k: " + ".join(f"coalesce({t}, 0)" for t in group) for k, group in SUMS.items()}
    names = ", ".join(f"'{t}'" for t in tags)
    return duckdb.sql(f"""
        WITH s AS (SELECT adsh, cik, accepted FROM '{STAGED}/fsds_sub/*.parquet'
                   WHERE form IN ('10-K', '10-Q', '10-K/A', '10-Q/A')),
             n AS (SELECT adsh, {columns} FROM '{STAGED}/fsds_num/*.parquet'
                   WHERE tag IN ({names}) AND qtrs = 0 AND segments IS NULL AND coreg IS NULL
                   GROUP BY adsh)
        SELECT cik, accepted,
               greatest({summed["notes"]}, {summed["debt"]},
                        coalesce(ConvertibleNotesPayable, 0), coalesce(ConvertibleDebt, 0))
                   AS convertible,
               greatest({summed["derivatives"]}, coalesce(DerivativeLiabilities, 0)) AS derivative,
               coalesce({SHARES[0]}, {SHARES[1]}) AS shares
        FROM s LEFT JOIN n USING (adsh)
    """).df()


def financing_inputs(rows: pd.DataFrame, events: pd.DataFrame | None = None,
                     books: pd.DataFrame | None = None) -> pd.DataFrame:
    """The signals on the index of `rows`, from filings before each scoring date only."""
    events = filings_8k() if events is None else events
    books = balances() if books is None else books
    r = pd.DataFrame({"row": rows.index, "cik": rows["cik"].to_numpy(),
                      "day": rows["scoring_date"].to_numpy().astype("datetime64[ns]")})
    e = r.merge(events, on="cik")
    e = e[(e["filed"] < e["day"]) & (e["filed"] >= e["day"] - pd.Timedelta(days=365))]
    out = pd.DataFrame({"n_8k": e.groupby("row").size()})
    for name, item in ITEMS.items():
        out[name] = e[e["items"].str.contains(item, regex=False)].groupby("row").size()
    out = out.reindex(rows.index).fillna(0.0)

    books = books.astype({"accepted": "datetime64[ns]"}).sort_values("accepted")

    def latest(back: int) -> pd.DataFrame:
        want = r.assign(day=r["day"] - pd.Timedelta(days=back)).sort_values("day")
        got = pd.merge_asof(want, books, left_on="day", right_on="accepted", by="cik",
                            allow_exact_matches=False, tolerance=pd.Timedelta(days=200))
        return got.set_index("row").reindex(rows.index)
    now, before = latest(0), latest(365)
    for name in ("convertible", "derivative"):
        out[f"{name}_ta"] = over(now[name], rows["assets"])
    out["share_growth"] = np.log(over(now["shares"], before["shares"]).where(now["shares"] > 0))
    return out.astype(float).replace([np.inf, -np.inf], np.nan)


def main() -> None:
    cfg = load_config()["models"]
    r = Rolling(cfg)
    rows = r.rows[r.rows["at_risk"]]
    prices, extra = price_inputs(rows), financing_inputs(rows)
    scores = r.score(rows, {"main": with_prices(prices),
                            "filing_count": with_prices(prices, extra[["n_8k"]]),
                            "financing": with_prices(prices, extra)}, jobs=3)
    pd.concat([rows.loc[scores.index, ["scoring_date", "cik"]], scores],
              axis=1).to_parquet(SCORES, index=False)

    early = rows.loc[scores.index, "scoring_date"] < CHOOSE_BEFORE
    small = rows["assets"] < SMALL
    kind = rows["first_main_type"]
    parts = {
        "**All, 2015-2022**": r.caught(rows, scores),
        "2015-2018": r.caught(rows, scores[early]), "2019-2022": r.caught(rows, scores[~early]),
        "**Assets under $10m**": r.caught(rows, scores, keep=small),
        "Assets of $10m or more": r.caught(rows, scores, keep=~small),
        "Bankruptcies": r.caught(rows, scores, keep=kind.eq("bankruptcy") | ~rows["label_main"]),
        "Defaults": r.caught(rows, scores, keep=kind.eq("default") | ~rows["label_main"]),
        "Under $10m, own 2% list": r.caught(rows[small], scores[small.reindex(scores.index)])}
    body = []
    for name, c in parts.items():
        body.append([name, len(c), *[pct(c[m].mean()) for m in scores],
                     points(*r.compare(c, rows, "financing", "main")[:2]),
                     points(*r.compare(c, rows, "financing", "filing_count")[:2])])
    quality = []
    for m in scores:
        listed = ev.review_list(rows, scores[m], cfg["capacity"], cfg["seed"])
        tiny = small.reindex(listed.index)
        quality.append([m, pct(rows.loc[listed.index, "label_main"][listed].mean()),
                        int((listed & tiny).sum()),
                        f"{ev.auc_by_date(rows, scores[m], 'label_main'):.3f}",
                        f"{ev.auc_by_date(rows[small], scores.loc[tiny, m], 'label_main'):.3f}"])
    lines = ["# Signs of new borrowing and share sales, 2015-2022", "",
             "Generated by `python -m src.models.financing`. Exploratory; the vault was not read.",
             "Cells are events caught by a 2% list; differences are in points (95% interval).", "",
             *table(["Events", "Number", "Main model", "Plus number of 8-Ks", "Plus financing",
                     "Financing minus main", "Financing minus 8-K count"], body),
             *table(["Model", "Listed rows that led to distress", "Listed rows under $10m", "AUC",
                     "AUC under $10m"], quality)]
    OUT.write_text("\n".join(lines))
    print("\n".join(lines))


if __name__ == "__main__":
    main()
