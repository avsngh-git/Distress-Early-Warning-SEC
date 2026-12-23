"""Turn the downloaded texts into the tables the dbt label models read.

Writes to data/marts/labels/:
- form25.parquet          every Form 25-NSE: issuer, security, rule paragraph
- item401.parquet         every Item 4.01 8-K: resignation, dismissal, firm merger or unclear
- going_concern.parquet   every original 10-K the full-text search found, with the rule's verdict
- bankruptcy.parquet      every bankruptcy filing that was read, with its verdict
- bankruptcy_queue.parquet  Item 1.03 filings still to be read (absent when none are left)
- item204.parquet         every Item 2.04 8-K, with its reading (verdict, reason) if read
- item204_queue.parquet   Item 2.04 filings still to be read, and reading files for them

Usage: python -m src.labels.prepare [form25|item401|going_concern|bankruptcy|item204 ...]
"""

import sys
from pathlib import Path

import duckdb
import pandas as pd

from src.eda.item204 import classify as sorter
from src.ingest.common import RAW, ROOT, STAGED
from src.labels import form25, item204, texts

OUT = ROOT / "data" / "marts" / "labels"
PANEL = ROOT / "data" / "marts" / "panel" / "panel.parquet"
READINGS = ROOT / "labels" / "item204_readings.csv"
REREADINGS = ROOT / "labels" / "item204_rereadings.csv"
BANKRUPTCY_READINGS = ROOT / "labels" / "bankruptcy_readings.csv"
CONFIRMED = ("own", "main")  # verdicts that make a filing the company's own bankruptcy
BATCH = 40  # excerpts per reading file


def con() -> duckdb.DuckDBPyConnection:
    c = duckdb.connect()
    c.execute("SET memory_limit = '4GB'")
    return c


def filings(c, accessions: list[str]) -> pd.DataFrame:
    """cik, filing date and items of real filings, one row per (cik, accession)."""
    c.register("wanted", pd.DataFrame({"accession": accessions}))
    return c.execute(f"""
        SELECT DISTINCT f.cik, f.accession, f.form, f.filing_date, f.items
        FROM '{STAGED}/submissions_filings.parquet' f JOIN wanted USING (accession)
        WHERE f.accession IN (SELECT accession FROM '{STAGED}/edgar_index.parquet')
    """).df()


def build_form25() -> None:
    df = form25.parse_folder(RAW / "form25nse")
    df.to_parquet(OUT / "form25.parquet", index=False)
    print(f"form25: {len(df)} filings; rule counts:\n{df['rule'].value_counts(dropna=False)}")


def build_item401(c) -> None:
    rows = []
    for p in sorted((RAW / "item401").iterdir()):
        kind, sentence = texts.auditor_change(texts.read_text(p))
        rows.append({"accession": p.stem, "auditor_change": kind, "evidence": sentence})
    df = pd.DataFrame(rows)
    df = filings(c, df["accession"].tolist()).merge(df, on="accession")
    df.to_parquet(OUT / "item401.parquet", index=False)
    print(f"item401: {df['accession'].nunique()} filings\n{df['auditor_change'].value_counts()}")


def build_going_concern(c) -> None:
    rows = []
    folder = RAW / "going_concern" / "files"
    for accession_dir in sorted(p for p in folder.iterdir() if p.is_dir()):
        verdicts = []
        for p in sorted(accession_dir.iterdir()):
            if p.suffix.lower() in (".htm", ".html", ".txt"):
                verdicts.append(texts.going_concern(texts.read_text(p)))
        hit = next((v for v in verdicts if v[0] == "going_concern"), None)
        kind, sentence = hit or next(
            (v for v in verdicts if v[0] == "no_report_doubt"), ("no_report", None))
        rows.append({"accession": accession_dir.name, "going_concern_rule": kind,
                     "evidence": sentence})
    df = pd.DataFrame(rows)
    df = filings(c, df["accession"].tolist()).merge(df, on="accession")
    df.to_parquet(OUT / "going_concern.parquet", index=False)
    print(f"going_concern: {len(df)} filings\n{df['going_concern_rule'].value_counts()}")


def company_names(c, ciks: list[int]) -> dict[int, list[str]]:
    c.register("ciks", pd.DataFrame({"cik": ciks}))
    df = c.execute(f"""
        SELECT DISTINCT cik, name FROM '{STAGED}/fsds_sub/*.parquet' JOIN ciks USING (cik)
        UNION SELECT DISTINCT cik, company FROM '{STAGED}/edgar_index.parquet' JOIN ciks USING (cik)
        UNION SELECT DISTINCT cik, name FROM '{STAGED}/submissions_companies.parquet'
              JOIN ciks USING (cik)
    """).df()
    return df.groupby("cik")["name"].apply(list).to_dict()


def read_verdicts() -> pd.DataFrame:
    """First readings, with a second reading (of a longer excerpt) replacing the first."""
    cols = ["reading_id", "verdict", "reason", "quote"]
    first = pd.read_csv(READINGS, dtype=str) if READINGS.exists() else pd.DataFrame(columns=cols)
    if not REREADINGS.exists():
        return first
    second = pd.read_csv(REREADINGS, dtype=str)
    return (pd.concat([first[~first["reading_id"].isin(second["reading_id"])], second])
            .reset_index(drop=True))


def universe(c) -> pd.Series:
    """Companies in the panel universe on at least one scoring date: only they need readings."""
    return c.execute(f"SELECT DISTINCT cik FROM '{PANEL}' WHERE in_universe").df()["cik"]


def unread_first(f: pd.DataFrame, stop: tuple[str, ...]) -> pd.DataFrame:
    """The next filing to read for each company: its earliest unread one, unless an earlier
    filing already has a verdict in `stop`. Later filings are read only when needed."""
    queue = []
    for _, g in f.sort_values(["cik", "filing_date", "accession"]).groupby("cik"):
        for row in g.itertuples(index=False):
            if row.verdict in stop:
                break
            if pd.isna(row.verdict):
                queue.append(row)
                break
    return pd.DataFrame(queue, columns=f.columns)


def build_bankruptcy(c) -> None:
    """Join the readings to their filings, and list the Item 1.03 filings still unread.

    An Item 1.03 can report the bankruptcy of a subsidiary, a parent or a sponsor, or none at
    all, so only a filing read as the company's own (or its main operating business's)
    bankruptcy becomes a distress event. The event is dated by its 8-K, filed within days. A
    bankruptcy found by search may first appear in a much later report, so it is dated by the
    petition instead.
    """
    read = pd.read_csv(BANKRUPTCY_READINGS, parse_dates=["petition_date"])
    if read.duplicated(["cik", "accession"]).any():
        raise ValueError(f"{BANKRUPTCY_READINGS.name}: a filing has two verdicts")
    c.register("readings", read)
    f = c.execute(f"""
        SELECT DISTINCT f.cik, f.accession, f.form, f.filing_date, f.items,
               r.verdict, r.found_by, coalesce(r.petition_date, f.filing_date) AS event_date
        FROM '{STAGED}/submissions_filings.parquet' f JOIN readings r USING (cik, accession)
    """).df()
    if len(f) != len(read):
        raise ValueError(f"{len(read) - len(f)} bankruptcy readings match no filing")
    f.to_parquet(OUT / "bankruptcy.parquet", index=False)
    downloaded = [p.stem for p in (RAW / "item103").iterdir()]
    todo = filings(c, downloaded).merge(read, on=["cik", "accession"], how="left")
    queue = unread_first(todo[todo["cik"].isin(universe(c))], CONFIRMED)
    path = OUT / "bankruptcy_queue.parquet"
    path.unlink(missing_ok=True)
    if len(queue):
        queue.to_parquet(path, index=False)
    print(f"bankruptcy: {len(f)} filings read, {f['verdict'].isin(CONFIRMED).sum()} confirmed, "
          f"{len(queue)} companies with an Item 1.03 still to read\n{f['verdict'].value_counts()}")


def build_item204_reread(c) -> None:
    """Longer excerpts for first readings that saw no trigger in the 2.04 excerpt."""
    first = pd.read_csv(READINGS, dtype=str)
    done = (set(pd.read_csv(REREADINGS, dtype=str)["reading_id"])
            if REREADINGS.exists() else set())
    want = first[(first["reason"] == "insufficient_text") & ~first["reading_id"].isin(done)]
    files = {item204.reading_id(p.stem): p for p in (RAW / "item204").iterdir()}
    f = filings(c, [files[r].stem for r in want["reading_id"]])
    f["reading_id"] = f["accession"].map(item204.reading_id)
    f = f.drop_duplicates("reading_id")
    names = company_names(c, f["cik"].unique().tolist())
    f["excerpt"] = [item204.excerpt(texts.read_text(files[r]), names.get(k, []),
                                    item204.REREAD_CHARS, whole=True)
                    for r, k in zip(f["reading_id"], f["cik"], strict=True)]
    write_reading_files(f.sample(frac=1, random_state=205), OUT / "item204_reread", batch=10)


def build_item204(c) -> None:
    """Queue the Item 2.04 filings whose reading can still change a label.

    A filing needs a reading if it comes before the company's first confirmed bankruptcy
    (`bankruptcy` step) or forced delisting and before any Item 2.04 already read as
    distress. Reading goes in rounds, the earliest unread filing of each company first.
    """
    files = {p.stem: p for p in (RAW / "item204").iterdir()}
    f = filings(c, list(files))
    f = f[f["form"] == "8-K"]
    f25 = pd.read_parquet(OUT / "form25.parquet")
    forced = (f25[(f25["rule"] == "(b)") & f25["is_common"]]
              .groupby("issuer_cik")["filed"].min())
    own = pd.read_parquet(OUT / "bankruptcy.parquet")
    bankrupt = own[own["verdict"].isin(CONFIRMED)].groupby("cik")["filing_date"].min()
    f["reading_id"] = f["accession"].map(item204.reading_id)
    # Every Item 2.04 8-K with its reading (if any), for the dbt label models.
    read = read_verdicts().set_index("reading_id")
    (f.assign(verdict=f["reading_id"].map(read["verdict"]),
              reason=f["reading_id"].map(read["reason"]))
     [["cik", "accession", "filing_date", "items", "reading_id", "verdict", "reason"]]
     .to_parquet(OUT / "item204.parquet", index=False))
    f = f[f["cik"].isin(universe(c))]
    f["first_known"] = pd.concat([pd.to_datetime(f["cik"].map(bankrupt)),
                                  pd.to_datetime(f["cik"].map(forced))], axis=1).min(axis=1)
    f = f[f["first_known"].isna() | (pd.to_datetime(f["filing_date"])
                                      < pd.to_datetime(f["first_known"]))]

    verdicts = read_verdicts().set_index("reading_id")["verdict"]
    f["verdict"] = f["reading_id"].map(verdicts)
    q = unread_first(f, ("distress",))
    if not q.empty:
        q = q.drop_duplicates("accession")
    print(f"item204: {len(f)} candidate filings, {f['verdict'].notna().sum()} read, "
          f"{len(q)} in this round")
    if q.empty:
        (OUT / "item204_queue.parquet").unlink(missing_ok=True)
        for old in (OUT / "item204_reading").glob("batch_*.md"):
            old.unlink()
        return
    names = company_names(c, q["cik"].unique().tolist())
    q["excerpt"] = [item204.excerpt(texts.read_text(files[a]), names.get(k, []))
                    for a, k in zip(q["accession"], q["cik"], strict=True)]
    q["sorter"] = [sorter(texts.read_text(files[a]), i)
                   for a, i in zip(q["accession"], q["items"], strict=True)]
    q[["reading_id", "cik", "accession", "filing_date", "sorter", "excerpt"]].to_parquet(
        OUT / "item204_queue.parquet", index=False)
    write_reading_files(q.sample(frac=1, random_state=204))


def write_reading_files(q: pd.DataFrame, folder: Path | None = None,
                        batch: int = BATCH) -> None:
    """Masked excerpts in shuffled order, batch per file: only the id and the text."""
    folder = folder or OUT / "item204_reading"
    folder.mkdir(parents=True, exist_ok=True)
    for old in folder.glob("batch_*.md"):
        old.unlink()
    for n, start in enumerate(range(0, len(q), batch), 1):
        part = q.iloc[start:start + batch]
        body = "\n\n".join(f"## {r.reading_id}\n\n{r.excerpt}" for r in part.itertuples())
        Path(folder / f"batch_{n:03d}.md").write_text(body)
    print(f"item204: {len(q)} excerpts in {folder}")


def main(steps: list[str]) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    c = con()
    steps = steps or ["form25", "item401", "going_concern", "bankruptcy", "item204"]
    if "form25" in steps:
        build_form25()
    if "item401" in steps:
        build_item401(c)
    if "going_concern" in steps:
        build_going_concern(c)
    if "bankruptcy" in steps:
        build_bankruptcy(c)
    if "item204" in steps:
        build_item204(c)
    if "item204_reread" in steps:
        build_item204_reread(c)


if __name__ == "__main__":
    main(sys.argv[1:])
