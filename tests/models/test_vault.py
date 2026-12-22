"""The final test runs once, and its BF Borgers clients follow the plan's definition."""

import pandas as pd
import pytest

from src.models import vault


def test_clients_are_those_whose_latest_report_before_the_ban_was_signed_by_the_firm(tmp_path):
    d = pd.DataFrame([
        (1, 5041, "2024-03-01", "2024-03-10"),
        (2, 5041, "2023-03-01", "2023-03-10"), (2, 7, "2024-03-01", "2024-03-10"),
        (3, 7, "2024-03-01", "2024-03-10"), (3, 5041, "2024-04-30", "2024-05-20"),
        (4, 7, "2022-03-01", "2022-03-10"), (4, 5041, "2023-03-01", "2023-03-10")],
        columns=["issuer_cik", "firm_id", "audit_report_date", "filing_date"])
    d["audit_report_date"] = pd.to_datetime(d["audit_report_date"])
    d["filing_date"] = pd.to_datetime(d["filing_date"])
    d["audit_report_type"] = "Issuer, other than Employee Benefit Plan or Investment Company"
    d.to_parquet(tmp_path / "ap.parquet")
    assert vault.borgers_clients(tmp_path / "ap.parquet") == {1, 4}


def test_it_does_not_open_twice(tmp_path, monkeypatch):
    (tmp_path / "vault.md").write_text("done")
    monkeypatch.setattr(vault, "REPORT", tmp_path / "vault.md")
    with pytest.raises(SystemExit, match="once"):
        vault.main("open")
