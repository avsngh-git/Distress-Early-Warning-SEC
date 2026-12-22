"""Financing signals come only from filings before the scoring date."""

import numpy as np
import pandas as pd

from src.models.financing import financing_inputs


def test_only_earlier_filings_count():
    rows = pd.DataFrame({"cik": [1, 2], "scoring_date": pd.Timestamp("2016-04-07"),
                         "assets": [200.0, 50.0]}, index=[5, 6])
    events = pd.DataFrame({"cik": 1, "items": ["1.01,2.03", "3.02", "2.03", "2.03"],
                           "filed": pd.to_datetime(["2015-06-01", "2016-04-06", "2016-04-07",
                                                    "2015-01-01"])})
    books = pd.DataFrame({"cik": 1, "convertible": [10.0, 50.0, 999.0], "derivative": 0.0,
                          "shares": [100.0, 200.0, 999.0],
                          "accepted": pd.to_datetime(["2015-03-30", "2016-03-30", "2016-04-08"])})
    out = financing_inputs(rows, events, books)
    counts = out.loc[5, ["n_8k", "n_agreement", "n_new_debt", "n_share_sale"]]
    assert counts.tolist() == [2, 1, 1, 1]
    assert out.loc[5, "convertible_ta"] == 0.25
    assert np.isclose(out.loc[5, "share_growth"], np.log(2))
    assert out.loc[6, "n_8k"] == 0 and np.isnan(out.loc[6, "share_growth"])
