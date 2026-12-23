import json
import zipfile
from datetime import date, datetime

import duckdb
import pytest

from src.ingest import stage

SUB = (
    "adsh\tcik\tname\tsic\tperiod\tfiled\taccepted\tprevrpt\n"
    '0001-12-1\t42\tJOE"S CO\t3711\t20111231\t20120301\t2012-03-01 17:31:00.0\t0\n'
)
NUM = (
    "adsh\ttag\tversion\tddate\tqtrs\tuom\tsegments\tcoreg\tvalue\tfootnote\n"
    "0001-12-1\tAssets\tus-gaap/2011\t20111231\t0\tUSD\t\t\t1234.5000\t\n"
    "0001-12-1\tLiabilities\tus-gaap/2011\t20111231\t0\tUSD\t\t\t\t\n"
)
TAG = "tag\tversion\tcustom\tabstract\nAssets\tus-gaap/2011\t0\t0\n"
PRE = "adsh\treport\tline\tstmt\tinpth\n0001-12-1\t2\t1\tBS\t0\n"


def fsds_zip(path, **files):
    with zipfile.ZipFile(path, "w") as z:
        for name, text in {"sub": SUB, "num": NUM, "tag": TAG, "pre": PRE, **files}.items():
            z.writestr(f"{name}.txt", text)
    return path


def test_fsds_types_and_quote_characters(tmp_path):
    stage.stage_fsds_quarter(stage.connect(), fsds_zip(tmp_path / "2012q1.zip"), tmp_path)
    row = duckdb.sql(
        f"SELECT name, sic, period, accepted, source_quarter FROM '{tmp_path}/fsds_sub/*.parquet'"
    ).fetchall()
    assert row == [('JOE"S CO', 3711, date(2011, 12, 31), datetime(2012, 3, 1, 17, 31), "2012q1")]
    values = duckdb.sql(
        f"SELECT value FROM '{tmp_path}/fsds_num/*.parquet' ORDER BY tag"
    ).fetchall()
    assert values == [(1234.5,), (None,)]


def test_fsds_quoted_field_may_contain_tabs_and_quotes(tmp_path):
    segments = '"Id=A ""B""\tL + 6%\t;"'
    row = f"0001-12-1\tDebt\tus-gaap/2022\t20210930\t0\tUSD\t{segments}\t\t87175000.0\t\n"
    path = fsds_zip(tmp_path / "2022q4.zip", num=NUM + row)
    stage.stage_fsds_quarter(stage.connect(), path, tmp_path)
    assert duckdb.sql(
        f"SELECT segments, value FROM '{tmp_path}/fsds_num/*.parquet' WHERE tag = 'Debt'"
    ).fetchall() == [('Id=A "B"\tL + 6%\t;', 87175000.0)]


def test_fsds_bad_value_stops_the_run(tmp_path):
    bad = fsds_zip(tmp_path / "2012q1.zip", num=NUM.replace("1234.5000", "n/a"))
    with pytest.raises(duckdb.Error):
        stage.stage_fsds_quarter(stage.connect(), bad, tmp_path)
    assert not (tmp_path / "fsds_num" / "2012q1.parquet").exists()


def test_master_index_keeps_only_listed_forms():
    lines = [
        "CIK|Company Name|Form Type|Date Filed|Filename\n",
        "1000|A CO|8-K|2012-01-03|edgar/data/1000/x.txt\n",
        "1000|A CO|4|2012-01-03|edgar/data/1000/y.txt\n",
    ]
    assert list(stage.parse_master_index(lines, {"8-K"})) == [
        (1000, "A CO", "8-K", "2012-01-03", "edgar/data/1000/x.txt")
    ]


def test_submissions_include_overflow_files(tmp_path, monkeypatch):
    def block(accession, form, items):
        return {
            "accessionNumber": [accession, "other"], "form": [form, "4"],
            "filingDate": ["2012-01-03"] * 2, "reportDate": ["2012-01-01", ""],
            "acceptanceDateTime": ["2012-01-03T17:00:00.000Z"] * 2, "items": [items, ""],
            "primaryDocument": ["d.htm"] * 2,
        }

    raw, staged = tmp_path / "raw", tmp_path / "staged"
    (raw / "submissions").mkdir(parents=True)
    main = {
        "name": "A CO", "sic": "3711",
        "filings": {"recent": block("a1", "8-K", "1.03"), "files": [{"name": "x"}]},
    }
    with zipfile.ZipFile(raw / "submissions" / "submissions.zip", "w") as z:
        z.writestr("CIK0000000042.json", json.dumps(main))
        z.writestr("CIK0000000042-submissions-001.json", json.dumps(block("a0", "10-K", "")))
        z.writestr("placeholder.txt", "")
    monkeypatch.setattr(stage, "RAW", raw)
    monkeypatch.setattr(stage, "STAGED", staged)
    stage.stage_submissions(stage.connect(), {"forms": ["8-K", "10-K"]})
    rows = duckdb.sql(
        f"SELECT cik, accession, items FROM '{staged}/submissions_filings.parquet' ORDER BY 2"
    ).fetchall()
    assert rows == [(42, "a0", ""), (42, "a1", "1.03")]
    assert duckdb.sql(
        f"SELECT cik, name FROM '{staged}/submissions_companies.parquet'"
    ).fetchall() == [(42, "A CO")]


def test_sic_table():
    page = "<tr><th>x</th></tr><tr><td>100</td><td>Office A</td><td>CROPS &amp; MORE</td></tr>"
    assert stage.parse_sic_codes(page) == [(100, "Office A", "CROPS & MORE")]
