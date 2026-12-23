"""Runs the dbt panel on a few hand-made filings and checks the point-in-time rules."""

import json
import os
import subprocess
from datetime import date

import duckdb
import pytest

from src.panel.run import DBT, DBT_DIR, dbt_vars

# adsh, cik, sic, form, fp, period, accepted (US Eastern)
FILINGS = [
    ("q1-2019", 1, 3711, "10-Q", "Q1", "2019-03-31", "2019-05-01 16:00"),
    ("k-2019", 1, 3711, "10-K", "FY", "2019-12-31", "2020-02-20 16:00"),
    ("q1-2020", 1, 3711, "10-Q", "Q1", "2020-03-31", "2020-05-01 16:00"),
    ("q1-2020-a", 1, 3711, "10-Q/A", "Q1", "2020-03-31", "2020-05-10 16:00"),
    ("q2-2020", 1, 3711, "10-Q", "Q2", "2020-06-30", "2020-08-21 08:00"),  # on the date
    ("bank-k", 2, 6020, "10-K", "FY", "2019-12-31", "2020-02-20 16:00"),
    ("c3-k", 3, 2834, "10-K", "FY", "2019-12-31", "2020-03-01 16:00"),
    ("c3-q1", 3, 2834, "10-Q", "Q1", "2020-03-31", "2020-05-05 16:00"),
]
# adsh, tag, ddate, qtrs, value
VALUES = [
    ("q1-2019", "Revenues", "2019-03-31", 1, 20.0),
    ("q1-2019", "Assets", "2019-03-31", 0, 500.0),
    ("k-2019", "Revenues", "2019-12-31", 4, 100.0),
    ("k-2019", "Assets", "2019-12-31", 0, 600.0),
    ("k-2019", "LiabilitiesAndStockholdersEquity", "2019-12-31", 0, 600.0),
    ("k-2019", "StockholdersEquity", "2019-12-31", 0, 200.0),
    ("k-2019", "TemporaryEquityCarryingAmountAttributableToParent", "2019-12-31", 0, 50.0),
    ("q1-2020", "Revenues", "2020-03-31", 1, 30.0),
    ("q1-2020", "Revenues", "2019-03-31", 1, 21.0),  # restated comparative: not used
    ("q1-2020", "Assets", "2020-03-31", 0, 650.0),
    ("q1-2020-a", "Revenues", "2020-03-31", 1, 999.0),  # amendment: never used
    ("q1-2020-a", "Assets", "2020-03-31", 0, 999.0),
    ("q2-2020", "Assets", "2020-06-30", 0, 777.0),
    ("bank-k", "Assets", "2019-12-31", 0, 1.0),
    ("c3-k", "Revenues", "2019-12-31", 4, 40.0),
    ("c3-q1", "Revenues", "2020-03-31", 1, 12.0),
    ("c3-q1", "Revenues", "2019-03-31", 1, 9.0),  # no original prior 10-Q: comparative used
]


def write_staged(root):
    staged = root / "data" / "staged"
    for d in ("fsds_sub", "fsds_num"):
        (staged / d).mkdir(parents=True)
    con = duckdb.connect()
    con.execute("CREATE TABLE f (adsh TEXT, cik BIGINT, sic INT, form TEXT, fp TEXT, "
                "period DATE, accepted TIMESTAMP)")
    con.executemany("INSERT INTO f VALUES (?, ?, ?, ?, ?, ?, ?)", FILINGS)
    con.execute("CREATE TABLE v (adsh TEXT, tag TEXT, ddate DATE, qtrs INT, value DOUBLE)")
    con.executemany("INSERT INTO v VALUES (?, ?, ?, ?, ?)", VALUES)
    con.execute(f"""COPY (SELECT adsh, cik, 'CO ' || cik AS name, sic, 'US' AS countryba,
        '4-NON' AS afs, form, period, year(period) AS fy, fp, accepted::DATE AS filed, accepted
        FROM f) TO '{staged}/fsds_sub/2020q1.parquet'""")
    con.execute(f"""COPY (SELECT adsh, tag, 'us-gaap/2019' AS version, ddate, qtrs, 'USD' AS uom,
        NULL::TEXT AS segments, NULL::TEXT AS coreg, value FROM v)
        TO '{staged}/fsds_num/2020q1.parquet'""")
    con.execute(f"""COPY (SELECT cik, 'CO ' || cik AS company, form, accepted::DATE AS filing_date,
        adsh AS accession, '' AS filename FROM f) TO '{staged}/edgar_index.parquet'""")


@pytest.fixture(scope="module")
def panel(tmp_path_factory):
    root = tmp_path_factory.mktemp("project")
    write_staged(root)
    (root / "data" / "marts" / "panel").mkdir(parents=True)
    config = {"panel": {
        "scoring_days": ["04-07", "05-22", "08-21", "11-21"], "first_date": date(2020, 4, 7),
        "last_date": date(2020, 8, 21), "active_months": 15, "carry_forward_days": 365,
        "scale_error_threshold": 1_000_000, "scale_error_filer_status": ["1-LAF", "2-ACC"],
        "scale_review_fall": [300, 3000]}}
    env = {**os.environ, "PROJECT_ROOT": str(root), "DBT_SEND_ANONYMOUS_USAGE_STATS": "false"}
    result = subprocess.run(
        [str(DBT), "build", "--exclude", "tag:labels+",
         "--project-dir", str(DBT_DIR), "--profiles-dir", str(DBT_DIR),
         "--target-path", str(root / "target"), "--log-path", str(root / "logs"),
         "--vars", json.dumps(dbt_vars(config))],
        env=env, cwd=DBT_DIR, capture_output=True, text=True)
    assert result.returncode == 0, result.stdout[-4000:]
    rows = duckdb.sql(f"SELECT * FROM '{root}/data/marts/panel/panel.parquet'").df()
    return rows.set_index(["cik", rows["scoring_date"].astype(str)])


def test_ttm_uses_original_prior_quarter_not_restated_comparative(panel):
    row = panel.loc[(1, "2020-05-22")]
    assert row["revenue_ttm"] == 100 + 30 - 20
    assert not row["revenue_ttm_comparative"]


def test_before_the_10q_the_10k_full_year_is_used(panel):
    assert panel.loc[(1, "2020-04-07"), "revenue_ttm"] == 100


def test_amendments_are_never_used(panel):
    assert panel.loc[(1, "2020-05-22"), "assets"] == 650


def test_filing_accepted_on_the_scoring_date_is_not_used(panel):
    row = panel.loc[(1, "2020-08-21")]
    assert row["assets"] == 650
    assert row["latest_form"] == "10-Q" and row["fiscal_quarter"] == "Q1"


def test_comparative_fallback_is_flagged(panel):
    row = panel.loc[(3, "2020-05-22")]
    assert row["revenue_ttm"] == 40 + 12 - 9
    assert row["revenue_ttm_comparative"]


def test_derived_liabilities_subtract_temporary_equity(panel):
    row = panel.loc[(1, "2020-04-07")]
    assert row["liabilities"] == 600 - 200 - 50
    assert row["liabilities_derived"]


def test_carried_value_is_flagged(panel):
    row = panel.loc[(1, "2020-05-22")]
    assert row["liabilities"] == 350 and row["liabilities_carried"]
    assert not row["assets_carried"]


def test_financial_companies_are_outside_the_universe(panel):
    assert not panel.loc[(2, "2020-04-07"), "in_universe"]
    assert panel.loc[(1, "2020-04-07"), "in_universe"]
    assert panel.loc[(3, "2020-04-07"), "ff12_name"] == "Hlth"
