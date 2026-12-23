"""Exploratory: catch more events at companies without a price, and compare similar-sized ones.

Rules written before the run (ANALYSIS_PLAN.md, 2026-12-22). Fixed settings, no tuning.
Usage: python -m src.models.unpriced   Output: reports/validation/unpriced_and_size.md
"""

import numpy as np
import pandas as pd

from src.ingest.common import ROOT, load_config
from src.models import evaluate as ev
from src.models.data import BASELINE, RED_FLAGS
from src.models.features import CHOOSE_BEFORE, over
from src.models.ladder import boosting, with_inputs
from src.models.run import Rolling, pct, points, table
from src.prices.features import price_inputs

OUT = ROOT / "reports/validation/unpriced_and_size.md"
SCORES = ROOT / "data/marts/models/unpriced_scores.parquet"
INPUTS = [*BASELINE, *RED_FLAGS]
MOVES = ["return_3m", "return_1y", "volatility", "price_to_high"]
MIN_PEERS = 10
LABELS = {"older": "Prices up to a year old", "fallback": "Old model where there is no price",
          "own_model": "Separate model where there is no price",
          "peer_prices": "Price moves of industry peers", "own_list": "Separate 2% lists",
          "size_rank": "Rank among similar-sized companies",
          "size_model": "Separate model for the smallest third"}


def peer_prices(rows: pd.DataFrame, extra: pd.DataFrame) -> pd.DataFrame:
    """Median price moves of the company's industry on the date."""
    x = extra[MOVES].assign(date=rows["scoring_date"], ff=rows["ff12"],
                            sic=rows["sic"].astype(str).str.zfill(4).str[:2])
    near, wide = x.groupby(["date", "sic"])[MOVES], x.groupby(["date", "ff"])[MOVES]
    out = near.transform("median").where(near.transform("count") >= MIN_PEERS)
    return out.fillna(wide.transform("median")).add_prefix("peer_")


def size_ranks(rows: pd.DataFrame, extra: pd.DataFrame) -> pd.DataFrame:
    """Percentile among the companies of the same size tenth on the date."""
    x = pd.concat([rows[["tl_ta", "ni_ta", "wc_ta", "re_ta"]], extra[MOVES]], axis=1)
    x["cash_ta"] = over(rows["cash"], rows["assets"])
    tenth = np.ceil(10 * rows.groupby("scoring_date")["log_assets"].rank(pct=True)).fillna(0)
    return x.groupby([rows["scoring_date"], tenth]).rank(pct=True).add_prefix("size_rank_")


def split_model(model, group: pd.Series):
    """Fit `model` separately on the rows in `group` and on the rest."""
    def score(train, test, y):
        a, b = group.reindex(train.index).to_numpy(), group.reindex(test.index).to_numpy()
        out = np.empty(len(test))
        for side in (True, False):
            if (b == side).any():
                out[b == side] = model(train[a == side], test[b == side], y[a == side])
        return out
    return score


def main() -> None:
    cfg = load_config()["models"]
    r = Rolling(cfg)
    rows = r.rows[r.rows["at_risk"]]
    extra = price_inputs(rows)
    unpriced = extra["has_price"] == 0
    small = rows.groupby("scoring_date")["log_assets"].rank(pct=True) <= 1 / 3
    with_prices = with_inputs(extra)
    scores = r.score(rows, {
        "fixed": boosting(INPUTS), "reference": with_prices,
        "older": with_inputs(price_inputs(rows, fresh=365)),
        "own_model": split_model(with_prices, unpriced),
        "peer_prices": with_inputs(pd.concat([extra, peer_prices(rows, extra)], axis=1)),
        "size_rank": with_inputs(pd.concat([extra, size_ranks(rows, extra)], axis=1)),
        "size_model": split_model(with_prices, small)}, jobs=3)
    none = unpriced.reindex(scores.index)
    scores["own_model"] = scores["reference"].where(~none, scores["own_model"])
    scores["fallback"] = scores["reference"].where(~none, scores["fixed"])
    scores["own_list"] = scores["reference"].groupby(
        [rows.loc[scores.index, "scoring_date"], none]).rank(pct=True)
    pd.concat([rows.loc[scores.index, ["scoring_date", "cik"]], none.rename("unpriced"), scores],
              axis=1).to_parquet(SCORES, index=False)

    early = rows.loc[scores.index, "scoring_date"] < CHOOSE_BEFORE
    parts = {"All": r.caught(rows, scores), "2015-2018": r.caught(rows, scores[early]),
             "2019-2022": r.caught(rows, scores[~early]),
             "No price": r.caught(rows, scores, keep=none),
             "With a price": r.caught(rows, scores, keep=~none),
             "Smallest third": r.caught(rows, scores, keep=small)}
    body = []
    for name in ["fixed", "reference", *LABELS]:
        row = [{"fixed": "Without prices", "reference": "**With prices (reference)**",
                **LABELS}[name]]
        for c in parts.values():
            row.append(pct(c[name].mean()))
            if name in LABELS:
                row[-1] += f"; {points(*r.compare(c, rows, name, 'reference')[:2])}"
        listed = ev.review_list(rows, scores[name], cfg["capacity"], cfg["seed"])
        body.append([*row, pct(rows.loc[listed.index, "label_main"][listed].mean()),
                     int((listed & none).sum())])
    lines = ["# Companies without a price, and similar-sized companies, 2015-2022", "",
             "Generated by `python -m src.models.unpriced`. Exploratory; the vault was not read.",
             f"{pct(none.mean())} of company-dates have no price in the 90 days before. Cells are",
             "events caught by a 2% list, then the difference from the reference in points.", "",
             *table(["Change", *[f"{k} ({len(c)})" for k, c in parts.items()],
                     "Listed rows that led to distress", "Listed rows without a price"], body)]
    OUT.write_text("\n".join(lines))
    print("\n".join(lines))


if __name__ == "__main__":
    main()
