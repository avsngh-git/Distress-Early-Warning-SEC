"""Pairs, passages and win rates of the language model pilot."""

import numpy as np
import pandas as pd

from src.models import llm_pilot as lp


def test_match_takes_the_closest_score_once():
    rows = pd.DataFrame({"scoring_date": pd.Timestamp("2016-04-07"), "cik": range(5),
                         "label_main": [True, True, False, False, False],
                         "score": [0.5, 0.5, 0.49, 0.45, 0.01], "rank": 0.1})
    d = lp.match(rows, 2, 1)
    quiet = d[~d["failed"]]["cik"].tolist()
    assert sorted(quiet) == [2, 3] and quiet[0] == 2
    assert set(d[d["failed"]]["cik"]) == {0, 1}


def test_passages_are_picked_and_capped():
    text = "x " * 2000 + "An event of default has occurred. " + "y " * 2000
    assert "event of default has occurred" in lp.passages(text)
    assert len(lp.passages("The loan is in default. " * 5000)) < lp.CHARS + 200
    assert lp.passages("Sales rose.") == ""


def test_wins_counts_ties_half():
    assert lp.wins(np.array([1, -1, 0, 0]))[0] == 0.5
    assert lp.wins(np.ones(20))[1] == 1


def test_learned_weights_are_held_out():
    x = np.random.default_rng(0).normal(size=(200, 2)) + [1.0, 0]
    assert 0.7 < (lp.learned(x) > 0).mean() < 0.95
