"""What happened to each company in the year after a cut date, from filings up to its end only.

- late: a 10-K or 10-Q that fell due was not filed within 30 days of its due date.
- stopped: no 10-K or 10-Q in the year, or a Form 15 or revocation, without a merger.
Due dates follow the calendar of the company's own last report before the cut: 45 days after the
end of a quarter, 90 after the end of its fiscal year.
"""

import duckdb
import pandas as pd

from src.ingest.common import ROOT, STAGED

FORM_25 = ROOT / "data" / "marts" / "labels" / "form25.parquet"
REPORTS = "('10-K', '10-KT', '10-Q', '10-QT')"
NEAR = 20  # days a report's period may differ from the expected quarter end


def filings(ciks, start, end) -> dict[str, pd.DataFrame]:
    ids = pd.DataFrame({"cik": list(ciks)})
    con = duckdb.connect()
    con.register("ids", ids)
    span = f"BETWEEN DATE '{start:%Y-%m-%d}' AND DATE '{end:%Y-%m-%d}'"
    out = {
        "reports": con.sql(f"""
            SELECT DISTINCT cik, form, report_date AS period, filing_date AS filed
            FROM '{STAGED}/submissions_filings.parquet' JOIN ids USING (cik)
            WHERE form IN {REPORTS} AND report_date IS NOT NULL AND filing_date {span}""").df(),
        "index": con.sql(f"""
            SELECT DISTINCT cik, filing_date AS filed FROM '{STAGED}/edgar_index.parquet'
            JOIN ids USING (cik) WHERE form IN {REPORTS} AND filing_date {span}""").df(),
        "ends": con.sql(f"""
            SELECT cik, min(filing_date) AS filed FROM '{STAGED}/edgar_index.parquet'
            JOIN ids USING (cik) WHERE form IN ('15-12B', '15-12G', '15-15D', 'REVOKED')
              AND filing_date {span} GROUP BY cik""").df(),
        "mergers": con.sql(f"""
            SELECT cik, max(filed) AS filed FROM (
                SELECT issuer_cik AS cik, filed FROM '{FORM_25}' WHERE rule = '(a)' AND is_common
                UNION ALL SELECT cik, filing_date FROM '{STAGED}/submissions_filings.parquet'
                WHERE form = '8-K' AND items LIKE '%2.01%'
                  AND (items LIKE '%5.01%' OR items LIKE '%3.01%'))
            JOIN ids USING (cik) WHERE filed {span} GROUP BY cik""").df()}
    for frame in out.values():
        for column in {"period", "filed"} & set(frame.columns):
            frame[column] = pd.to_datetime(frame[column])
    return out


def expected(last_period: pd.Timestamp, year_end: int, cut, end, grace: int) -> list[tuple]:
    """(period, last day in time) of the reports whose grace period ends in (cut, end]."""
    out = []
    for k in range(1, 9):
        period = (last_period + pd.DateOffset(months=3 * k)) + pd.offsets.MonthEnd(0)
        limit = period + pd.Timedelta(days=(90 if period.month == year_end else 45) + grace)
        if cut < limit <= end:
            out.append((period, limit))
    return out


def one_company(reports, seen, ended, merged, cut, end, grace) -> dict:
    """`reports` (period, filed, form), `seen` filing days of any 10-K or 10-Q, `ended` the day of a
    Form 15 or revocation after the cut, `merged` the day of a merger signal; NaT if none."""
    after = seen[seen > cut]
    if pd.notna(merged) and (after > merged + pd.Timedelta(days=30)).any():
        merged = pd.NaT  # it kept reporting, so it was the buyer or an ordinary delisting
    if pd.notna(ended) and (after > ended).any():
        ended = pd.NaT  # one class of securities, not the company
    stopped = pd.isna(merged) and (len(after) == 0 or pd.notna(ended))
    out = {"stopped": float(stopped), "merged": float(pd.notna(merged)), "late": float("nan")}
    before = reports[reports["filed"] <= cut]
    if before.empty:
        return out
    # Quarter ends of 52/53-week years are moved to the nearest month end.
    last = before["period"].max() - pd.Timedelta(days=15) + pd.offsets.MonthEnd(1)
    years = before[before["form"].isin(["10-K", "10-KT"])]
    if years.empty:
        return out
    year_end = (years["period"].max() - pd.Timedelta(days=15) + pd.offsets.MonthEnd(1)).month
    gone = min([d for d in (merged, ended) if pd.notna(d)], default=pd.Timestamp.max)
    due = [(p, d) for p, d in expected(last, year_end, cut, end, grace) if d <= gone]
    if not due:
        return out
    out["late"] = float(any(
        not ((reports["period"] - p).abs().dt.days.le(NEAR) & (reports["filed"] <= d)).any()
        for p, d in due))
    return out


def outcomes(ciks, cut, days: int, grace: int) -> pd.DataFrame:
    """One row per company, for the `days` after the cut."""
    cut = pd.Timestamp(cut)
    end = cut + pd.Timedelta(days=days)
    f = filings(ciks, cut - pd.Timedelta(days=900), end)
    recent = f["mergers"][f["mergers"]["filed"] > cut - pd.Timedelta(days=90)]
    merged = recent.set_index("cik")["filed"]
    ends = f["ends"][f["ends"]["filed"] > cut].set_index("cik")["filed"]
    reports, seen = dict(list(f["reports"].groupby("cik"))), dict(list(f["index"].groupby("cik")))
    none = f["reports"].iloc[:0]
    return pd.DataFrame(
        {c: one_company(reports.get(c, none), seen[c]["filed"] if c in seen else none["filed"],
                        ends.get(c, pd.NaT), merged.get(c, pd.NaT), cut, end, grace)
         for c in ciks}).T.rename_axis("cik")


def new_auditor(ciks, cut, days: int, firm: int) -> pd.Series:
    """Did another firm sign an audit report within `days` of the cut?"""
    cut = pd.Timestamp(cut)
    found = duckdb.sql(f"""
        SELECT DISTINCT issuer_cik AS cik FROM '{STAGED}/pcaob_form_ap.parquet'
        WHERE audit_report_type LIKE 'Issuer%' AND firm_id <> {firm}
          AND audit_report_date > DATE '{cut:%Y-%m-%d}'
          AND filing_date <= TIMESTAMP '{cut + pd.Timedelta(days=days):%Y-%m-%d}'""").df()["cik"]
    return pd.Series(pd.Index(ciks).isin(found).astype(float), index=pd.Index(ciks, name="cik"))
