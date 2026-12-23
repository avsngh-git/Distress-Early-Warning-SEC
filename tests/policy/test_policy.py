"""The break-even arithmetic, how reviews in a band are counted, and the reasons."""

import numpy as np
import pandas as pd

from src.models import evaluate as ev
from src.policy import confirm, reasons
from src.policy.rest import rested_list
from src.policy.run import band, break_even, capture, precision, show

DATES = pd.to_datetime(["2015-04-07", "2015-05-22"])


def example():
    """Two dates of 100 companies; company k has rank k. 2 and 5 fail and are labelled twice."""
    rows = pd.DataFrame({"scoring_date": np.repeat(DATES, 100), "cik": np.tile(np.arange(100), 2)})
    return rows.assign(score=1 - rows["cik"] / 100, label_main=rows["cik"].isin([2, 5]))


def test_whole_list_counts_repeats_once():
    part = band(example(), 0, 0.10, seed=1)
    assert len(part) == 20
    assert part["every"].sum() == 4 and part["once"].sum() == 2
    assert (part.loc[part["once"] == 1, "scoring_date"] == DATES[0]).all()


def test_band_leaves_out_failures_the_shorter_list_caught():
    rows = example()
    # Company 2 slips into the band on the second date; the shorter list had it on the first.
    rows.loc[(rows["cik"] == 2) & (rows["scoring_date"] == DATES[1]), "score"] = 0.945
    part = band(rows, 0.04, 0.08, seed=1)
    assert set(part.loc[part["every"] == 1, "cik"]) == {2, 5}
    assert set(part.loc[part["once"] == 1, "cik"]) == {5} and part["once"].sum() == 1


def test_new_failures_in_bands_add_up_to_the_whole_list():
    rng = np.random.default_rng(3)
    rows = example().assign(score=rng.random(200), label_main=np.tile(rng.random(100) < 0.3, 2))
    whole = band(rows, 0, 0.5, seed=1)["once"].sum()
    parts = [band(rows, a, b, seed=1)["once"].sum() for a, b in ((0, .1), (.1, .3), (.3, .5))]
    assert sum(parts) == whole
    failed = rows.loc[rows["label_main"], "cik"].nunique()
    caught = capture(rows, 0.5, {"seed": 1, "bootstrap_draws": 50})[0]
    assert np.isclose(caught, whole / failed)


def test_break_even():
    assert break_even(0.1) == 10 and break_even(0.1, 0.5) == 20 and break_even(0) == np.inf
    assert show((0.1, 0.05, 0.2)) == "10.0 (5.0 to 20.0)"
    assert show((0.1, 0.0, 0.2)) == "10.0 (5.0 to no limit)"


def test_interval_holds_the_estimate():
    p = precision(band(example(), 0, 0.10, seed=1), draws=500, seed=1)
    assert np.isclose(p["every"][0], 0.2) and np.isclose(p["once"][0], 0.1)
    assert all(low <= mid <= high for mid, low, high in p.values())


def test_shapley_values_add_up_to_the_score():
    rng = np.random.default_rng(0)
    x = pd.DataFrame({"ni_ta": rng.normal(size=800), "log_price": rng.normal(size=800)})
    y = (rng.random(800) < 1 / (1 + np.exp(2 + 2 * x["ni_ta"]))).to_numpy().astype(int)
    score, parts = reasons.contributions(list(x), x, x, y, "cpu")
    # Exact in log-odds for one seed, close for the average of five: the rest is one constant.
    rest = np.log(score / (1 - score)) - parts.sum(axis=1)
    assert rest.std() < 0.05
    assert np.allclose(reasons.grouped(parts).sum(axis=1), parts.sum(axis=1))


def test_peers_come_from_one_year_earlier():
    dates = pd.to_datetime(["2015-04-07", "2016-04-07"])
    panel = pd.DataFrame({"scoring_date": np.repeat(dates, 4), "ff12": 1,
                          **{c: [1., 2, 3, 4, 50, 60, 70, 80] for c in reasons.PEERS}})
    listed = panel.iloc[[4]].assign(tl_ta=2.5, ni_ta=np.nan)
    out = reasons.peer_percentiles(listed, panel).iloc[0]
    assert out["tl_ta_peers"] == 50 and np.isnan(out["ni_ta_peers"]) and out["wc_ta_peers"] == 100


def test_rest_gives_the_place_to_the_next_company():
    rows = example()
    assert (rested_list(rows, 0.1, 0, 1) == ev.review_list(rows, rows["score"], 0.1, 1)).all()
    on = rows[rested_list(rows, 0.1, 1, 1)].groupby("scoring_date")["cik"].agg(set)
    assert on.iloc[0] == set(range(10)) and on.iloc[1] == set(range(10, 20))


def test_a_resting_company_returns_when_its_risk_jumps():
    rows = example().assign(score=lambda r: r["score"] / 10)
    rows.loc[(rows["cik"] == 4) & (rows["scoring_date"] == DATES[1]), "score"] = 0.5
    second = rows[rested_list(rows, 0.1, 3, 1, jump=2) & (rows["scoring_date"] == DATES[1])]
    assert set(second["cik"]) == {4, *range(10, 19)}


def test_flags_are_named_as_facts():
    flags = pd.DataFrame(0.0, index=[0, 1], columns=reasons.RED_FLAGS)
    flags.loc[1, ["late_filing", "going_concern"]] = 1
    assert reasons.flags_on_file(flags) == ["", "late filing; going-concern doubt"]


def test_both_lists_are_judged_on_the_same_known_failures():
    rows = example().assign(first_main_date=pd.Timestamp("2015-09-01"))
    rows.loc[rows["cik"] == 5, "first_main_date"] = pd.Timestamp("2016-01-01")
    cfg = {"capacity": 0.1, "seed": 1, "bootstrap_draws": 50}
    r = confirm.compare(rows, pd.Timestamp("2015-12-31"), cfg)
    assert list(r["caught"].index) == [2]  # company 5 fails after the last known day
    assert r["caught"].all(axis=None) and r["difference"] == 0


def test_verdict_needs_the_whole_interval():
    assert "works" in confirm.verdict((0.01, 0.1)) and "harm" in confirm.verdict((-0.1, -0.01))
    assert "not confirmed" in confirm.verdict((-0.01, 0.1))
