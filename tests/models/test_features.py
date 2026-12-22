"""Engineered inputs must not change when the future changes."""

import numpy as np
import pandas as pd
import pytest

from src.models import data, features


def panel():
    dates = [f"{y}-{d}" for y in (2014, 2015, 2016) for d in ("04-07", "05-22", "08-21", "11-21")]
    rows = pd.DataFrame([(pd.Timestamp(d), c) for d in dates for c in range(20)],
                        columns=["scoring_date", "cik"])
    rng = np.random.default_rng(0)
    for c in ("assets", "cash", "cur_liab", "op_cash_ttm", "interest_expense_ttm", "ebit_ttm",
              "revenue_ttm", "net_income_ttm", "tl_ta", "ni_ta", "wc_ta", "ebit_ta", "re_ta",
              "log_assets", "late_streak", "n_late_filing", "n_amended_10k"):
        rows[c] = rng.normal(1, 0.3, len(rows))
    for c in (*data.RED_FLAGS, "negative_equity"):
        rows[c] = rng.integers(2, size=len(rows)).astype(float)
    rows["ff12"] = rows["cik"] % 3
    rows["label_main"] = rng.random(len(rows)) < 0.3
    return rows


@pytest.mark.parametrize("group", features.GROUPS)
def test_inputs_ignore_the_future(group):
    rows = panel()
    now = pd.Timestamp("2015-08-21")
    before = features.build(rows, group)
    changed = rows.copy()
    later = changed["scoring_date"] > now
    numbers = changed.select_dtypes("number").columns.drop(["cik", "ff12"])
    changed.loc[later, numbers] = 9.0
    # Labels are known only once their 365-day window has closed.
    open_window = changed["scoring_date"] + pd.Timedelta(days=365) > now
    changed.loc[open_window, "label_main"] = ~changed.loc[open_window, "label_main"]
    after = features.build(changed, group)
    pd.testing.assert_frame_equal(before[~later], after[~later])
