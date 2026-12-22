"""The doubt rule, and inputs that use only filings before the scoring date."""

import pandas as pd
import pytest

from src.models import last_inputs as li


@pytest.mark.parametrize("text, verdict", [
    ("These conditions raise substantial doubt about its ability to continue as a going concern.",
     "stated"),
    ("Failure to borrow could raise substantial doubt about our ability to continue as a going "
     "concern.", "none"),
    ("Management evaluates whether conditions raise substantial doubt about the ability to "
     "continue as a going concern.", "none"),
    ("Losses raise substantial doubt about our ability to continue as a going concern. "
     "Management's plans alleviate the substantial doubt.", "removed"),
    ("Management's plans do not alleviate the substantial doubt about our ability to continue as "
     "a going concern.", "stated"),
    ("The Company does not have a source of revenue sufficient to cover its costs giving "
     "substantial doubt for it to continue as a going concern.", "stated"),
    ("The update requires certain disclosures when substantial doubt is alleviated by plans.",
     "none"),
    ("We concluded that substantial doubt about our ability to continue does not exist.",
     "removed"),
    ("There is substantial doubt about our ability to continue as a going concern unless we "
     "obtain capital.", "stated"),
    ("In accordance with ASU 2014-15, the Company has determined that there is substantial doubt "
     "about its ability to continue as a going concern.", "stated"),
    ("Revenue rose.", "none")])
def test_doubt(text, verdict):
    assert li.doubt(text)[0] == verdict


def rows(flag):
    return pd.DataFrame({"cik": [1], "scoring_date": pd.to_datetime(["2016-08-21"]),
                         "going_concern": [flag]}, index=[7])


def filed(*items):
    return pd.DataFrame(items, columns=["cik", "filed", "accession", "quarterly", "verdict"]
                        ).assign(filed=lambda x: pd.to_datetime(x["filed"]))


def test_latest_report_decides():
    annual, quarter = (1, "2016-03-01", "a", False, "none"), (1, "2016-08-10", "b", True, "stated")
    same_day = (1, "2016-08-21", "c", True, "removed")
    assert li.doubt_inputs(rows(False), filed(annual, quarter, same_day)).loc[7].tolist() == [1, 0]
    assert li.doubt_inputs(rows(True), filed(annual, same_day)).loc[7].tolist() == [1, 0]
    clean = (1, "2016-08-10", "b", True, "none")
    assert li.doubt_inputs(rows(True), filed(annual, clean)).loc[7].tolist() == [0, 0]


def test_news_counts_one_year_back():
    events = pd.DataFrame({"cik": 1, "accession": list("abcd"),
                           "items": ["3.01,9.01", "5.02", "3.01", "3.01"],
                           "filed": pd.to_datetime(["2016-08-20", "2016-01-01", "2016-08-21",
                                                    "2015-08-01"])})
    out = li.news_inputs(rows(False), events).loc[7]
    assert out["n_listing_warning"] == 1 and out["n_people"] == 1 and out["n_write_down"] == 0
