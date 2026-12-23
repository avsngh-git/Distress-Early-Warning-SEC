"""Exploratory: does the market value of the shares help the main model?

Market value is the last price before the scoring date times the share count in the latest original
10-K or 10-Q accepted before it. The rule was written before the run (ANALYSIS_PLAN.md, 2026-12-22).
Usage: python -m src.models.market   Output: reports/validation/market_value.md
"""

import duckdb
import numpy as np
import pandas as pd

from src.ingest.common import ROOT, STAGED, load_config
from src.models import evaluate as ev
from src.models.features import CHOOSE_BEFORE
from src.models.ladder import xgb_with_prices
from src.models.run import Rolling, pct, points, table
from src.prices.features import price_inputs
from src.prices.match import OUT as PRICES

OUT = ROOT / "reports/validation/market_value.md"
SCORES = ROOT / "data/marts/models/market_scores.parquet"
ORIGINAL = "('10-K', '10-KT', '10-Q', '10-QT')"
AVERAGE = ["WeightedAverageNumberOfSharesOutstandingBasic",
           "WeightedAverageNumberOfShareOutstandingBasicAndDiluted"]
CLASSES = "^ClassOfStock=(CommonClass[A-Z]|CommonStock|NonvotingCommonStock);$"
FEWEST, MOST = 1e4, 5e10  # shares
NAMES = ["log_market_value", "debt_to_market", "income_to_market", "cash_to_market",
         "distance_to_default"]


def share_counts() -> pd.DataFrame:
    """Common shares per original 10-K or 10-Q: the balance sheet total, else the sum over share
    classes, else shares issued, else the average of the shortest period reported. Net income over
    earnings per share, then the company's last four filings, give a second opinion on the scale.
    """
    average = ", ".join(f"'{t}'" for t in AVERAGE)
    found = duckdb.sql(f"""
        WITH s AS (SELECT adsh, cik, accepted FROM '{STAGED}/fsds_sub/*.parquet'
                   WHERE form IN {ORIGINAL} AND accepted IS NOT NULL),
             n AS (SELECT adsh, tag, ddate, qtrs, segments, value
                   FROM '{STAGED}/fsds_num/*.parquet'
                   WHERE tag IN ('CommonStockSharesOutstanding', 'CommonStockSharesIssued',
                                 {average})
                     AND uom = 'shares' AND coreg IS NULL AND value > 0 AND qtrs IN (0, 1, 2, 3, 4)
                     AND (segments IS NULL OR regexp_matches(
                          segments, '{CLASSES}'))),
             total AS (SELECT adsh,
                   arg_max(value, ddate) FILTER (tag = 'CommonStockSharesOutstanding') AS balance,
                   arg_max(value, ddate) FILTER (tag = 'CommonStockSharesIssued') AS issued,
                   arg_max(value, (ddate, -qtrs)) FILTER (tag IN ({average})) AS average
                   FROM n WHERE segments IS NULL GROUP BY adsh),
             classes AS (SELECT adsh, arg_max(value, ddate) AS value FROM (
                   SELECT adsh, ddate, sum(value) AS value FROM (
                       SELECT adsh, ddate, segments, max(value) AS value FROM n
                       WHERE segments IS NOT NULL AND tag = 'CommonStockSharesOutstanding'
                       GROUP BY ALL) GROUP BY ALL) GROUP BY adsh),
             earned AS (SELECT adsh, arg_max(abs(income / eps), (ddate, -qtrs)) AS implied FROM (
                   SELECT adsh, ddate, qtrs,
                          max(value) FILTER (tag = 'NetIncomeLoss') AS income,
                          max(value) FILTER (tag != 'NetIncomeLoss') AS eps
                   FROM '{STAGED}/fsds_num/*.parquet'
                   WHERE tag IN ('NetIncomeLoss', 'EarningsPerShareBasic',
                                 'EarningsPerShareBasicAndDiluted')
                     AND segments IS NULL AND coreg IS NULL AND qtrs BETWEEN 1 AND 4
                   GROUP BY ALL) WHERE abs(eps) >= 0.02 AND income != 0 GROUP BY adsh)
        SELECT cik, accepted, balance, classes.value AS classes, issued, average, implied
        FROM s LEFT JOIN total USING (adsh) LEFT JOIN classes USING (adsh)
        LEFT JOIN earned USING (adsh)
    """).df()
    found["shares"] = right_scale(
        found["balance"].fillna(found["classes"]).fillna(found["issued"]).fillna(found["average"]),
        found["average"], found["implied"])
    found = found.dropna(subset=["shares"]).sort_values(["cik", "accepted"])
    usual = found.groupby("cik")["shares"].transform(
        lambda x: x.shift().rolling(4, min_periods=1).median())
    found["shares"] = rescale(found["shares"], usual)
    return found[["cik", "accepted", "shares"]]


def rescale(count: pd.Series, reference: pd.Series) -> pd.Series:
    """Counts that are about 1,000 or 1,000,000 times off the reference, brought to its scale."""
    off = np.log10(reference / count)
    power = (3 * (off / 3).round()).clip(-6, 6)
    return count.where(~((power != 0) & ((off - power).abs() < 0.35)), count * 10 ** power)


def right_scale(count: pd.Series, average: pd.Series, implied: pd.Series) -> pd.Series:
    """Some filings give share counts 1,000 or 1,000,000 times too low or high. A count that is off
    by about that much from net income / earnings per share is rescaled. Without that figure it is
    held against the average: the larger is right unless no company has that many shares. A count
    that is still impossible, or a subsidiary's handful of shares, is dropped."""
    count = rescale(count, implied)
    gap = np.log10(count / average).abs()
    slip = implied.isna() & (((gap - 3).abs() < 0.3) | ((gap - 6).abs() < 0.3))
    larger, smaller = np.maximum(count, average), np.minimum(count, average)
    count = count.where(~slip, larger.where(larger <= MOST, smaller))
    return count.where(count.between(FEWEST, MOST))


def split_factor(r: pd.DataFrame, prices: pd.DataFrame) -> pd.Series:
    """What undoes a share split between the filing and the last price. A reverse split brings a
    new CUSIP, so if the priced CUSIP first appears after the filing, the jump between the old
    CUSIP's last price and the new one's first is taken out. `r` needs row, cik, cusip, accepted."""
    first = prices.sort_values("date").groupby(["cik", "cusip"], as_index=False).first()
    r = r.merge(first.rename(columns={"date": "start", "price": "after"}), on=["cik", "cusip"])
    r = r[r["start"] > r["accepted"]].sort_values("start")
    old = prices.rename(columns={"cusip": "old", "price": "before"}).sort_values("date")
    got = pd.merge_asof(r, old, left_on="start", right_on="date", by="cik",
                        allow_exact_matches=False, tolerance=pd.Timedelta(days=45))
    return (got.set_index("row")["before"] / got.set_index("row")["after"]).dropna()


def market_inputs(rows: pd.DataFrame, prices: pd.DataFrame | None = None,
                  counts: pd.DataFrame | None = None, moves: pd.DataFrame | None = None,
                  fresh: int = 90) -> pd.DataFrame:
    """NAMES on the index of `rows`, from prices and filings before each scoring date only."""
    if prices is None:
        prices = pd.read_parquet(PRICES, columns=["cik", "date", "cusip", "price"])
    counts = share_counts() if counts is None else counts
    moves = price_inputs(rows, prices) if moves is None else moves
    prices = prices.astype({"date": "datetime64[ns]"}).sort_values("date")
    counts = counts.astype({"accepted": "datetime64[ns]"}).sort_values("accepted")
    r = pd.DataFrame({"row": rows.index, "cik": rows["cik"].to_numpy(),
                      "day": rows["scoring_date"].to_numpy().astype("datetime64[ns]")})
    r = pd.merge_asof(r.sort_values("day"), counts, left_on="day", right_on="accepted", by="cik",
                      allow_exact_matches=False, tolerance=pd.Timedelta(days=400))
    r = pd.merge_asof(r, prices, left_on="day", right_on="date", by="cik",
                      allow_exact_matches=False, tolerance=pd.Timedelta(days=fresh))
    r = r.dropna(subset=["shares", "price"])
    factor = split_factor(r[["row", "cik", "cusip", "accepted"]], prices)
    r = r.set_index("row")
    value = (r["shares"] * r["price"] * factor.reindex(r.index).fillna(1)).reindex(rows.index)

    debt = rows["liabilities"].where(rows["liabilities"] >= 0)
    whole = value + debt
    out = pd.DataFrame({"log_market_value": np.log(value), "debt_to_market": debt / whole,
                        "income_to_market": rows["net_income_ttm"] / whole,
                        "cash_to_market": rows["cash"] / whole})
    # Bharath and Shumway (2008), their simple version of Merton's distance to default.
    equity_sd = moves["volatility"] * np.sqrt(365)
    sd = (value * equity_sd + debt * (0.05 + 0.25 * equity_sd)) / whole
    out["distance_to_default"] = (np.log(whole / debt) + moves["return_1y"] - sd ** 2 / 2) / sd
    return out[NAMES].astype(float).replace([np.inf, -np.inf], np.nan)


def main() -> None:
    cfg = load_config()["models"]
    r = Rolling(cfg)
    rows = r.rows[r.rows["at_risk"]]
    prices = price_inputs(rows)
    extra = market_inputs(rows, moves=prices)
    device = cfg["device"]
    scores = r.score(rows, {
        "main": xgb_with_prices(prices, device=device),
        "market": xgb_with_prices(prices.join(extra), device=device)}, jobs=3)
    pd.concat([rows.loc[scores.index, ["scoring_date", "cik"]], scores],
              axis=1).to_parquet(SCORES, index=False)

    early = rows.loc[scores.index, "scoring_date"] < CHOOSE_BEFORE
    small = rows["assets"] < cfg["small_assets"]
    kind, hit = rows["first_main_type"], ~rows["label_main"]
    known = extra["log_market_value"].notna()
    parts = {
        "**All, 2015-2022**": r.caught(rows, scores),
        "2015-2018": r.caught(rows, scores[early]), "2019-2022": r.caught(rows, scores[~early]),
        "Market value known": r.caught(rows, scores, keep=known),
        "Assets under $10m": r.caught(rows, scores, keep=small),
        "Assets of $10m or more": r.caught(rows, scores, keep=~small),
        "Bankruptcies": r.caught(rows, scores, keep=kind.eq("bankruptcy") | hit),
        "Defaults": r.caught(rows, scores, keep=kind.eq("default") | hit),
        **{f"{100 * c:g}% list": r.caught(rows, scores, capacity=c)
           for c in cfg["capacity_curve"] if c != cfg["capacity"]}}
    body = [[name, len(c), pct(c["main"].mean()), pct(c["market"].mean()),
             points(*r.compare(c, rows, "market", "main")[:2])] for name, c in parts.items()]
    quality = []
    for m in scores:
        listed = ev.review_list(rows, scores[m], cfg["capacity"], cfg["seed"])
        quality.append([m, pct(rows.loc[listed[listed].index, "label_main"].mean()),
                        f"{ev.events(rows, listed, 'label_main')['warning'].median():.0f}",
                        f"{ev.auc_by_date(rows, scores[m], 'label_main'):.3f}"])
    low = r.compare(parts["**All, 2015-2022**"], rows, "market", "main")[1][0]
    tested = known.reindex(scores.index)
    before = tested[rows.loc[scores.index, "label_main"]].mean()
    lines = ["# Market value of the shares, 2015-2022", "",
             "Generated by `python -m src.models.market`. Exploratory; the vault was not read.",
             f"Market value is known for {pct(tested.mean())} of company-dates and {pct(before)}",
             "of those before an event.",
             "Cells are events caught by a 2% list; differences are in points (95% interval).", "",
             *table(["Events", "Number", "Main model", "Plus market value", "Difference"], body),
             "By the rule in the plan, market value is "
             f"**{'added to' if low > 0 else 'not added to'}** the main model.", "",
             *table(["Model", "Listed rows that led to distress", "Median warning, days", "AUC"],
                    quality)]
    OUT.write_text("\n".join(lines))
    print("\n".join(lines))


if __name__ == "__main__":
    main()
