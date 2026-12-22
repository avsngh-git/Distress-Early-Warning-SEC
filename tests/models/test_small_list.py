"""The two ways of adding reviews use the same number of them on every date."""

import numpy as np
import pandas as pd

from src.models.small_list import review_lists


def test_both_options_review_equally_many():
    n = 400
    rng = np.random.default_rng(1)
    dates = pd.to_datetime(["2015-04-07", "2015-05-22"])
    rows = pd.DataFrame({"scoring_date": np.repeat(dates, n // 2),
                         "assets": np.where(rng.random(n) < 0.5, 1e6, 1e9)})
    score = pd.Series(rng.random(n) + (rows["assets"] > 1e7))  # small ones never make the main list
    x = review_lists(rows, score, {"capacity": 0.02, "small_capacity": 0.02,
                                   "small_assets": 1e7, "seed": 7})
    per_date = x.groupby(rows["scoring_date"]).sum()
    assert (per_date["main"] == 4).all() and (per_date["two_lists"] > 4).all()
    assert (per_date["two_lists"] == per_date["longer"]).all()
    assert x["longer"][x["main"]].all() and x["two_lists"][x["main"]].all()
    assert (rows["assets"][x["two_lists"] & ~x["main"]] < 1e7).all()
