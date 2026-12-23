"""Which label filings still need a reading."""

import pandas as pd

from src.labels.prepare import CONFIRMED, unread_first


def queue(rows):
    f = pd.DataFrame(rows, columns=["cik", "accession", "filing_date", "verdict"])
    return unread_first(f, CONFIRMED)["accession"].tolist()


def test_reads_past_a_subsidiary_bankruptcy():
    assert queue([(1, "a", "2015-01-01", "subsidiary"), (1, "b", "2016-01-01", None)]) == ["b"]


def test_stops_at_a_confirmed_bankruptcy():
    assert queue([(1, "a", "2015-01-01", "own"), (1, "b", "2016-01-01", None)]) == []


def test_queues_only_the_earliest_unread_filing():
    assert queue([(1, "b", "2016-01-01", None), (1, "a", "2015-01-01", None),
                  (2, "c", "2017-01-01", None)]) == ["a", "c"]
