"""Curves count competing exits, stop at the cut-off and agree with known answers."""

import numpy as np
import pandas as pd
import pytest
from scipy.stats import CensoredData, ecdf

from src.models import survival as s


def test_without_censoring_the_curve_is_the_plain_share():
    curve = s.incidence(np.array([10, 20, 30, 9999]), np.array([1, 2, 1, 0]))
    assert curve[9].tolist() == [1, 0, 0, 0]
    assert curve[25] == pytest.approx([0.5, 0.25, 0.25, 0])
    assert curve[-1] == pytest.approx([0.25, 0.5, 0.25, 0])


def test_censored_example_by_hand():
    # Day 5: 1 of 4 fails. One is censored on day 7. Day 9: 1 of 2 merges. Day 12: the last fails.
    curve = s.incidence(np.array([5, 7, 9, 12]), np.array([1, 0, 2, 1]))
    assert curve[12] == pytest.approx([0, 0.25 + 0.75 * 0.5, 0.75 * 0.5, 0])


def test_one_kind_of_event_matches_scipy_kaplan_meier():
    rng = np.random.default_rng(0)
    time, cause = rng.integers(1, 1500, 400), (rng.random(400) < 0.4).astype(int)
    known = ecdf(CensoredData(uncensored=time[cause == 1], right=time[cause == 0]))
    curve = s.incidence(time, cause)
    for day in (100, 700, 1400):
        assert curve[day, 1] == pytest.approx(known.cdf.evaluate(day))


def test_weights_act_like_repeated_rows():
    time, cause = np.array([5, 7, 9, 12]), np.array([1, 0, 2, 1])
    twice = np.repeat(np.arange(4), [2, 1, 0, 3])
    weighted = s.incidence(time, cause, np.array([2.0, 1.0, 0.0, 3.0]))
    assert weighted == pytest.approx(s.incidence(time[twice], cause[twice]))


def test_first_outcome_wins_and_nothing_after_the_cut_off_counts():
    rows = pd.DataFrame({
        "scoring_date": pd.Timestamp("2022-01-01"),
        "first_main_date": pd.to_datetime(["2022-02-01", "2022-06-01", "2023-01-01", None]),
        "exit_date": pd.to_datetime(["2022-02-01", "2022-03-01", None, "2023-05-01"]),
        "exit_type": ["merger", "going_dark", None, "merger"]})
    out = s.outcomes(rows, pd.Timestamp("2023-01-01"))
    assert out["cause"].tolist() == [s.DISTRESS, s.DARK, 0, 0]
    assert out["time"].tolist() == [31, 59, 365, 365]
