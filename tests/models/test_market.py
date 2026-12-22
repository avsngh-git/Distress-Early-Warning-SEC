"""Market value uses only the past and survives splits and scale slips."""

import numpy as np
import pandas as pd
import pytest

from src.models import market


def rows():
    return pd.DataFrame({"cik": [1], "scoring_date": pd.to_datetime(["2016-04-07"]),
                         "liabilities": 1e8, "net_income_ttm": -1e7, "cash": 5e6},
                        index=[7])


def prices(*items):
    return pd.DataFrame(items, columns=["cik", "date", "cusip", "price"]).assign(
        date=lambda x: pd.to_datetime(x["date"]))


COUNTS = pd.DataFrame({"cik": [1, 1], "shares": [5e7, 9e8],
                       "accepted": pd.to_datetime(["2016-03-01", "2016-04-07"])})
MOVES = pd.DataFrame({"volatility": [0.05], "return_1y": [-0.5]}, index=[7])


def test_only_earlier_filings_and_prices_count():
    p = prices((1, "2016-04-01", "A", 2.0), (1, "2016-04-07", "A", 50.0))
    out = market.market_inputs(rows(), p, COUNTS, MOVES).loc[7]
    assert out["log_market_value"] == pytest.approx(np.log(1e8))
    assert out["debt_to_market"] == pytest.approx(0.5)
    assert out["income_to_market"] == pytest.approx(-0.05)


def test_a_reverse_split_after_the_filing_does_not_change_the_value():
    p = prices((1, "2016-03-10", "A", 2.0), (1, "2016-03-20", "B", 20.0),
               (1, "2016-04-01", "B", 10.0))
    out = market.market_inputs(rows(), p, COUNTS, MOVES).loc[7]
    assert out["log_market_value"] == pytest.approx(np.log(5e7))
    # The same change before the filing is already in its share count.
    late = COUNTS.assign(accepted=pd.to_datetime(["2016-03-25", "2016-04-08"]))
    out = market.market_inputs(rows(), p, late, MOVES).loc[7]
    assert out["log_market_value"] == pytest.approx(np.log(5e8))


def test_counts_in_thousands_are_put_right():
    count = pd.Series([5e4, 5e6, 5e6, 5e14, 100.0])
    average = pd.Series([5.1e7, 4e6, np.nan, 4.9e8, 100.0])
    none = pd.Series(np.nan, index=count.index)
    assert market.right_scale(count, average, none).tolist()[:4] == [5.1e7, 5e6, 5e6, 4.9e8]
    assert np.isnan(market.right_scale(count, average, none)[4])
    # Both counts in thousands: only net income over earnings per share shows it.
    both, implied = pd.Series([9.4e4, 9.4e4]), pd.Series([1.0e8, 2.0e5])
    assert market.right_scale(both, both, implied).tolist() == [9.4e7, 9.4e4]
