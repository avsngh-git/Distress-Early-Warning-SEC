"""Peer and size comparisons stay within one date, and split models use only their own rows."""

import numpy as np
import pandas as pd

from src.models import ladder
from src.models import unpriced as u


def frame():
    n = 40
    rows = pd.DataFrame({"scoring_date": pd.to_datetime(["2015-04-07"] * 20 + ["2015-05-22"] * 20),
                         "ff12": 1, "sic": 2834, "log_assets": np.arange(n, dtype=float),
                         "cash": 1.0, "assets": np.arange(1, n + 1, dtype=float),
                         **{c: np.arange(n, dtype=float) for c in ("tl_ta", "ni_ta", "wc_ta",
                                                                   "re_ta")}})
    return rows, pd.DataFrame({c: np.arange(n, dtype=float) for c in u.MOVES})


def test_later_dates_do_not_change_earlier_values():
    rows, extra = frame()
    first = rows["scoring_date"] == "2015-04-07"
    for build in (u.peer_prices, u.size_ranks):
        whole = build(rows, extra)[first]
        pd.testing.assert_frame_equal(whole, build(rows[first], extra[first]))


def test_split_model_trains_on_its_own_side():
    group = pd.Series([True, True, False, False])
    x = pd.DataFrame({"a": range(4)})
    model = u.split_model(lambda train, test, y: np.full(len(test), y.mean()), group)
    assert model(x, x, np.array([1, 1, 0, 0])).tolist() == [1, 1, 0, 0]


def test_main_model_ignores_prices_where_there_are_none(monkeypatch):
    monkeypatch.setattr(ladder, "with_inputs", lambda x: lambda a, b, y: np.full(len(b), 0.9))
    monkeypatch.setattr(ladder, "boosting", lambda x: lambda a, b, y: np.full(len(b), 0.1))
    rows = pd.DataFrame({"a": range(2)})
    score = ladder.with_prices(pd.DataFrame({"has_price": [1.0, 0.0]}))
    assert score(rows, rows, None).tolist() == [0.9, 0.1]


def test_xgboost_main_model_ignores_prices_where_there_are_none():
    rng = np.random.default_rng(0)
    plain = [*ladder.BASELINE, *ladder.RED_FLAGS]
    rows = pd.DataFrame(rng.random((300, len(plain))), columns=plain)
    y = (rng.random(300) < 0.3).astype(int)
    prices = pd.DataFrame({"has_price": [1.0] * 150 + [0.0] * 150, "price": rng.random(300)})
    moved = prices.assign(price=np.where(prices["has_price"] == 0, 99.0, prices["price"]))
    train, test = rows[:200], rows[200:]
    a, b = (ladder.xgb_with_prices(p, seeds=1)(train, test, y[:200]) for p in (prices, moved))
    np.testing.assert_allclose(a, ladder.xgb_booster(plain, ladder.XGB_FIXED, 0).fit(
        train.astype("float32"), y[:200]).predict_proba(test.astype("float32"))[:, 1])
    np.testing.assert_allclose(a, b)
