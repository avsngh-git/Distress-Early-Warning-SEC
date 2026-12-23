"""Matching prices to companies, and keeping price inputs in the past."""

import numpy as np
import pandas as pd

from src.prices.features import price_inputs
from src.prices.match import by_ticker, key, match


def test_both_spellings_agree():
    assert key("Acme Holdings, Inc.") == key("ACME HLDGS INC COM (DE)")
    assert key("Halcon Resources Corp") == key("HALCON RES CORP COM NEW")


def test_match_follows_the_issuer_code_and_skips_unclear_names():
    names = pd.DataFrame({"cik": [1, 2, 3],
                          "key": ["ACME ENERGY", "ACME ENTMT NORTH", "ACME ENTMT SOUTH"]})
    found = match(pd.DataFrame({
        "cusip": ["AAAAAA100", "AAAAAA209", "BBBBBB100"],
        "description": ["ACME ENERGY INC", "SOMETHING ELSE",
                        "ACME ENTERTAINMENT INC COMMON S"]}), names)
    assert found.to_dict() == {"AAAAAA100": 1, "AAAAAA209": 1}


def test_price_inputs_use_only_earlier_prices():
    days = pd.date_range("2014-01-01", "2015-06-30", freq="7D")
    prices = pd.DataFrame({"cik": 1, "date": days, "cusip": "AAAAAA100",
                           "price": np.linspace(20, 5, len(days))})
    rows = pd.DataFrame({"cik": [1, 2], "scoring_date": pd.Timestamp("2015-04-07")}, index=[7, 9])
    before = price_inputs(rows, prices)
    changed = prices.assign(price=prices["price"].where(prices["date"] < "2015-04-07", 99.0))
    pd.testing.assert_frame_equal(before, price_inputs(rows, changed))
    assert before.loc[7, "return_1y"] < 0 and before.loc[7, "price_to_high"] < 1
    assert before.loc[9, "has_price"] == 0 and np.isnan(before.loc[9, "log_price"])


def test_returns_do_not_cross_a_reverse_split():
    prices = pd.DataFrame({"cik": 1, "date": pd.to_datetime(["2014-06-01", "2015-04-01"]),
                           "cusip": ["AAAAAA100", "AAAAAA209"], "price": [0.5, 10.0]})
    rows = pd.DataFrame({"cik": [1], "scoring_date": [pd.Timestamp("2015-04-07")]})
    out = price_inputs(rows, prices).iloc[0]
    assert np.isnan(out["return_1y"]) and out["price_to_high"] == 1 and out["new_cusip"] == 1


def test_ticker_needs_a_like_name_and_the_right_years():
    names = pd.DataFrame({"cik": [1, 2, 3], "key": ["QUIKSILVER", "HERTZ GLOBAL", "HERTZ GLOBAL"]})
    tickers = pd.DataFrame({"cik": [1, 2, 3], "symbol": ["ZQK", "HTZ", "HTZ"],
                            "first": pd.to_datetime(["2012-01-01", "2012-01-01", "2016-08-01"]),
                            "last": pd.to_datetime(["2015-09-01", "2014-05-01", "2022-10-01"])})
    s = pd.DataFrame({"cusip": ["A", "B", "C", "D"], "symbol": ["ZQK", "HTZ", "HTZ", "ZQK"],
                      "description": ["QUICKSILVER,INC.", "HERTZ GLOBAL HOLDINGS INC COM",
                                      "HERTZ GLOBAL HOLDINGS INC COM", "OTHER CO"],
                      "min": pd.to_datetime(["2012-04-02", "2012-04-02", "2016-07-05",
                                             "2013-01-01"]),
                      "max": pd.to_datetime(["2015-09-15", "2014-06-01", "2021-07-01",
                                             "2013-02-01"])})
    assert by_ticker(s, tickers, names).to_dict() == {"A": 1, "B": 2, "C": 3}
