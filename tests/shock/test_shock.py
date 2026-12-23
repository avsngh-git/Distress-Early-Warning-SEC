import numpy as np
import pandas as pd

from src.shock import groups, outcomes

D, CUT, END = pd.Timestamp, pd.Timestamp("2024-05-03"), pd.Timestamp("2025-05-03")


def company(filed, ended=pd.NaT, merged=pd.NaT):
    """`filed`: (form, period, filing day). Fiscal year ends in December."""
    r = pd.DataFrame(filed, columns=["form", "period", "filed"])
    r[["period", "filed"]] = r[["period", "filed"]].apply(pd.to_datetime)
    return outcomes.one_company(r, r["filed"], ended, merged, CUT, END, 30)


OLD = [("10-K", "2023-12-31", "2024-03-30")]
YEAR = [*OLD, ("10-Q", "2024-03-31", "2024-05-15"), ("10-Q", "2024-06-30", "2024-08-14"),
        ("10-Q", "2024-09-30", "2024-11-14"), ("10-K", "2024-12-31", "2025-03-31")]


def test_on_time_late_and_stopped():
    assert company(YEAR)["late"] == 0 and company(YEAR)["stopped"] == 0
    slow = [*YEAR[:1], ("10-Q", "2024-03-31", "2024-06-20"), *YEAR[2:]]
    assert company(slow)["late"] == 1  # 36 days after 15 May
    gone = company(OLD)
    assert gone["late"] == 1 and gone["stopped"] == 1


def test_a_merger_is_not_a_stop_and_ends_the_duties():
    out = company(OLD, merged=D("2024-06-01"))
    assert out["stopped"] == 0 and out["merged"] == 1 and np.isnan(out["late"])
    buyer = company(YEAR, merged=D("2024-06-01"))  # it kept reporting
    assert buyer["merged"] == 0 and buyer["late"] == 0


def test_form_15_counts_unless_reports_go_on():
    assert company(YEAR[:3], ended=D("2024-09-01"))["stopped"] == 1
    assert company(YEAR, ended=D("2024-06-01"))["stopped"] == 0


def test_matches_stay_in_the_industry_and_the_gap_is_weighted():
    banned = pd.DataFrame({"cik": [1, 2], "ff12": [6, 6], "assets": [10.0, np.nan]})
    pool = pd.DataFrame({"cik": [3, 4, 5, 6], "ff12": [6, 6, 6, 3],
                         "assets": [11.0, 20.0, 1000.0, 10.0]})
    pairs = groups.match(banned, pool, 2)
    assert list(pairs["cik"]) == [1, 1] and set(pairs["other"]) == {3, 4}
    g = groups.gap(pairs, pd.Series({1: 1.0, 3: 0.0, 4: 1.0}))
    assert g["n"] == 1 and g["gap"] == 0.5


def test_rank_p_counts_both_directions():
    assert groups.rank_p(0.3, pd.Series([0.1, -0.4, 0.2])) == 0.5


def test_a_pretend_ban_without_any_gap_still_counts():
    assert groups.rank_p(0.3, pd.Series([np.nan, 0.4, 0.1])) == 0.5
