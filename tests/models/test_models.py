"""The rules that keep the rolling tests honest, on hand-made rows."""

import duckdb
import numpy as np
import pandas as pd
import pytest

from src.models import data, evaluate, ladder, tune


def make_rows(dates, companies=100):
    rows = pd.DataFrame([(pd.Timestamp(d), c) for d in dates for c in range(companies)],
                        columns=["scoring_date", "cik"])
    rows["label_main"] = False
    rows["first_main_date"] = pd.NaT
    return rows


def test_training_windows_have_closed():
    rows = make_rows(["2014-04-06", "2014-04-07", "2014-04-08", "2015-04-07"], 1)
    used = evaluate.training_rows(rows, pd.Timestamp("2015-04-07"), 365)
    assert list(used) == [True, True, False, False]


def test_review_list_never_exceeds_capacity():
    rows = make_rows(["2015-04-07", "2015-05-22"], 149)
    score = pd.Series(np.arange(len(rows), dtype=float))
    listed = evaluate.review_list(rows, score, 0.02)
    assert listed.groupby(rows["scoring_date"]).sum().tolist() == [2, 2]
    assert listed[[147, 148, 296, 297]].all()
    # A constant score gives a random list of the same size, not the first rows of the table.
    assert evaluate.review_list(rows, score * 0, 0.02).sum() == 4


def test_each_event_counts_once_with_earliest_warning():
    rows = make_rows(["2015-04-07", "2015-05-22"], 3)
    rows.loc[rows["cik"].isin([0, 1]), ["label_main"]] = True
    rows.loc[rows["cik"].isin([0, 1]), "first_main_date"] = pd.Timestamp("2015-06-01")
    listed = (rows["cik"] == 0) | (rows["cik"] == 2)
    found = evaluate.events(rows, listed, "label_main")
    assert found["caught"].tolist() == [True, False]
    assert found.loc[0, "warning"] == 55


def test_bootstrap_uses_the_same_draws():
    caught = pd.DataFrame({"a": [1, 0, 1, 0], "b": [1, 0, 1, 0]}, dtype=float)
    draws = evaluate.bootstrap(caught, 4, 200, 1)
    assert (draws["a"] == draws["b"]).all()


def test_prep_learns_from_training_rows_only():
    train = pd.DataFrame({c: np.linspace(0, 1, 101) for c in data.CONTINUOUS})
    test = pd.DataFrame({c: [50.0, np.nan] for c in data.CONTINUOUS})
    for frame in (train, test):
        for column in ("any_carried", "any_comparative", "intwo", "oeneg", *data.RED_FLAGS):
            frame[column] = 0.0
        frame["ff12"], frame["fiscal_quarter"] = 12, "FY"
    out = data.Prep(train)(test)
    assert out["ni_ta"].tolist() == pytest.approx([0.99, 0.5])
    assert out["ni_ta_missing"].tolist() == [0.0, 1.0]


def test_vault_rows_are_never_loaded(tmp_path):
    items = ["assets", "net_income_ttm"]
    duckdb.sql(f"""COPY (SELECT d::DATE AS scoring_date, 1 AS cik, true AS in_universe,
        {', '.join(f'1.0 AS {i}' for i in items)}
        FROM (VALUES ('2022-11-21'), ('2023-04-07'), ('2024-04-07')) t(d))
        TO '{tmp_path}/panel.parquet'""")
    duckdb.sql(f"""COPY (SELECT scoring_date, cik, in_universe, true AS at_risk,
        true AS at_risk_second, NULL::DATE AS first_main_date, NULL::DATE AS first_second_date,
        NULL::DATE AS exit_date FROM '{tmp_path}/panel.parquet') TO '{tmp_path}/labels.parquet'""")
    rows = data.load(tmp_path / "panel.parquet", tmp_path / "labels.parquet", "2023-01-01")
    assert rows["scoring_date"].dt.year.tolist() == [2022]


def test_published_scores_point_the_right_way():
    good = {"wc_ta": .4, "re_ta": .5, "ebit_ta": .2, "be_tl": 2, "log_assets": 20, "tl_ta": .3,
            "cl_ca": .5, "oeneg": 0, "ni_ta": .1, "fu_tl": .5, "intwo": 0, "chin": .1}
    bad = {**good, "wc_ta": -.5, "re_ta": -3, "ebit_ta": -.4, "be_tl": -.2, "tl_ta": 1.3,
           "cl_ca": 3, "ni_ta": -.5, "fu_tl": -.3, "intwo": 1}
    x = pd.DataFrame([good, bad])
    for model in (ladder.altman_published, ladder.ohlson_published):
        safe, risky = model(None, x, None)
        assert risky > safe
    assert ladder.altman_published(None, x, None)[0] == pytest.approx(-7.698)


def test_tuning_uses_only_closed_validation_windows():
    dates = [pd.Timestamp(d) for d in ("2014-04-07", "2014-05-22", "2015-04-07")]
    assert tune.eligible(dates, pd.Timestamp("2015-04-07"), 365) == dates[:1]
    trials = pd.DataFrame({"date": [dates[0]] * 3 + [dates[1]] * 2, "setting": [0, 1, 2, 0, 1],
                           "trees": 200, "ap": [0.9, 0.1, 0.8, 0.0, 1.0],
                           "events": [1, 1, 1, 9, 9]})
    assert tune.mean_quality(trials, dates[:1])[200].idxmax() == 0  # the later date prefers 1
    assert tune.mean_quality(trials, dates)[200].idxmax() == 1
    assert tune.mean_quality(trials, dates)[200][2] == pytest.approx(-0.1)  # same dates only


def test_settings_survive_the_trip_through_the_unit_cube():
    assert tune.decode(tune.encode(tune.FIXED)) == pytest.approx(tune.FIXED)
    for corner in (np.zeros(7), np.ones(7)):
        assert tune.encode(tune.decode(corner)) == pytest.approx(corner)


def test_search_moves_towards_better_settings():
    seen = np.random.default_rng(3).random((40, 7))
    quality = -((seen[:, 0] - 0.8) ** 2)
    picked = tune.propose(seen, quality, 5, 1)
    assert picked.shape == (5, 7)
    assert abs(picked[0, 0] - 0.8) < 0.2


def test_old_rows_lose_weight():
    dates = pd.Series(pd.to_datetime(["2013-04-07", "2015-04-07"]))
    now = pd.Timestamp("2015-04-07")
    weight = tune.recency_weights(dates, now, 1.0)
    assert weight.mean() == pytest.approx(1) and weight[1] / weight[0] == pytest.approx(4, rel=0.01)
    assert (tune.recency_weights(dates, now, 0.0) == 1).all()


def test_each_miss_gets_the_first_reason_that_applies():
    from src.models.errors import causes
    row = {"rank": 0.2, "missing": 0, "assets": 1e9, "going_concern": 0, "equity": 1.0,
           "late_filing": 0}
    misses = pd.DataFrame([row | change for change in (
        {"rank": 0.03, "missing": 4}, {"missing": 2, "assets": 1e6}, {"assets": 1e6}, {},
        {"going_concern": 1})])
    first = [reason.split()[0] for reason in causes(misses)]
    assert first == ["Near", "Two", "Assets", "No", "Some"]
