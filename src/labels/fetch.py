"""Download the filing texts that labels and red flags are read from. Resumable.

- item204/: every Item 2.04 8-K of a company in the panel universe (module 2 started this
  folder for 2012-2025; this extends it to the whole staged period).
- item103/: every Item 1.03 8-K, to check whose bankruptcy it reports.
- item401/: every Item 4.01 8-K (auditor change), to tell resignations from dismissals.
- going_concern/: 10-K files that EDGAR full-text search finds for "substantial doubt". The
  search answers are kept in going_concern/search/, one JSON file per month, so the list of
  files read can be rebuilt without searching again.

Usage: python -m src.labels.fetch [item204|item103|item401|search|going_concern ...]
"""

import json
import sys
from datetime import UTC, date, datetime, timedelta
from pathlib import PurePosixPath
from urllib.parse import quote

import duckdb

from src.ingest.common import MANIFESTS, RAW, STAGED, load_config
from src.ingest.http import Client, DownloadError
from src.ingest.manifest import Manifest, sha256

PANEL = RAW.parent / "marts" / "panel" / "panel.parquet"
SEARCH = "https://efts.sec.gov/LATEST/search-index?q={q}&forms={forms}&startdt={start}&enddt={end}&from={offset}"
ARCHIVE = "https://www.sec.gov/Archives/edgar/data/{cik}/{folder}/{name}"
PAGE = 100  # hits per search page, fixed by the service


def universe_ciks(con) -> str:
    """Companies that are in the panel universe on at least one scoring date."""
    return f"(SELECT DISTINCT cik FROM '{PANEL}' WHERE in_universe)"


def eight_ks(con, item: str, start, end) -> list[tuple]:
    """Real (indexed) 8-Ks with an item, for universe companies, one row per accession."""
    return con.execute(f"""
        SELECT min(cik), accession, any_value(primary_document)
        FROM '{STAGED}/submissions_filings.parquet'
        WHERE form = '8-K' AND items LIKE '%{item}%' AND primary_document <> ''
          AND filing_date BETWEEN '{start}' AND '{end}'
          AND accession IN (SELECT accession FROM '{STAGED}/edgar_index.parquet')
          AND cik IN {universe_ciks(con)}
        GROUP BY accession ORDER BY accession
    """).fetchall()


def fetch_all(client, manifest, label, jobs) -> None:
    """Fetch (url, dest) pairs; a file that keeps failing is reported, not fatal.

    Re-running the step retries only the failures, since finished files are skipped.
    """
    failed = []
    for n, (url, dest) in enumerate(jobs, 1):
        try:
            client.fetch(url, dest, manifest)
        except DownloadError as e:
            failed.append(str(e))
        if n % 500 == 0:
            print(f"{label} {n}/{len(jobs)}", flush=True)
    print(f"{label}: {len(jobs)} files, {len(failed)} failed", flush=True)
    for line in failed:
        print(f"  failed: {line}", flush=True)


def fetch_documents(client, manifest, folder, rows) -> None:
    jobs = [(ARCHIVE.format(cik=cik, folder=accession.replace("-", ""), name=document),
             RAW / folder / f"{accession}{PurePosixPath(document).suffix}")
            for cik, accession, document in rows]
    fetch_all(client, manifest, folder, jobs)


def months(start: date, end: date):
    first = date(start.year, start.month, 1)
    while first <= end:
        nxt = date(first.year + first.month // 12, first.month % 12 + 1, 1)
        yield first, min(nxt - timedelta(days=1), end)
        first = nxt


def search(client, cfg, name="going_concern") -> None:
    """Full-text search, month by month (a month stays well under the 10,000-hit cap)."""
    folder = RAW / name / "search"
    folder.mkdir(parents=True, exist_ok=True)
    manifest = Manifest(MANIFESTS / f"{name}_search.csv")
    end = min(cfg["text_end"], date.today())
    for first, last in months(cfg["text_start"], end):
        dest = folder / f"{first:%Y-%m}.json"
        if str(dest.relative_to(RAW)) in manifest.rows and dest.exists():
            continue
        hits, offset, total = [], 0, None
        while total is None or offset < total:
            url = SEARCH.format(q=quote(cfg["going_concern_query"]),
                                forms=",".join(cfg["going_concern_forms"]),
                                start=first, end=last, offset=offset)
            page = client.get_json(url)["hits"]
            total = page["total"]["value"]
            if page["total"]["relation"] != "eq":
                raise RuntimeError(f"{first:%Y-%m}: more than {total} hits; split the month")
            hits += [{"id": h["_id"], **h["_source"]} for h in page["hits"]]
            offset += PAGE
            if not page["hits"]:
                break
        if len(hits) != total:
            raise RuntimeError(f"{first:%Y-%m}: got {len(hits)} of {total} hits")
        dest.write_text(json.dumps(hits))
        manifest.add({"path": str(dest.relative_to(RAW)), "url": SEARCH.split("&from")[0],
                      "downloaded_at": datetime.now(UTC).isoformat(timespec="seconds"),
                      "last_modified": "", "bytes": dest.stat().st_size,
                      "sha256": sha256(dest)})
        manifest.save()
        print(f"search {first:%Y-%m}: {total} hits", flush=True)


def going_concern_files(con, cfg, name="going_concern") -> list[tuple]:
    """Original 10-K files (10-Q in another folder) the search found, for universe companies."""
    rows = []
    for path in sorted((RAW / name / "search").glob("*.json")):
        for hit in json.loads(path.read_text()):
            accession, _, document = hit["id"].partition(":")
            if hit["form"] in cfg["going_concern_forms"]:
                rows.append((accession, int(hit["ciks"][0]), document))
    if not rows:
        return []
    con.execute("CREATE OR REPLACE TEMP TABLE hits (accession TEXT, cik BIGINT, name TEXT)")
    con.executemany("INSERT INTO hits VALUES (?, ?, ?)", rows)
    return con.execute(f"""
        SELECT DISTINCT cik, accession, name FROM hits
        WHERE cik IN {universe_ciks(con)}
          AND accession IN (SELECT accession FROM '{STAGED}/edgar_index.parquet')
        ORDER BY accession, name
    """).fetchall()


def main(steps: list[str]) -> None:
    config = load_config()
    cfg = config["labels"]
    con = duckdb.connect()
    con.execute("SET memory_limit = '2GB'")
    client = Client(config)
    steps = steps or ["item204", "item103", "item401", "search", "going_concern"]
    if "item204" in steps:
        rows = eight_ks(con, "2.04", cfg["item204_start"], cfg["text_end"])
        fetch_documents(client, Manifest(MANIFESTS / "item204.csv"), "item204", rows)
    if "item103" in steps:
        rows = eight_ks(con, "1.03", cfg["item204_start"], cfg["text_end"])
        fetch_documents(client, Manifest(MANIFESTS / "item103.csv"), "item103", rows)
    if "item401" in steps:
        rows = eight_ks(con, "4.01", cfg["text_start"], cfg["text_end"])
        fetch_documents(client, Manifest(MANIFESTS / "item401.csv"), "item401", rows)
    if "search" in steps:
        search(client, cfg)
    if "going_concern" in steps:
        manifest = Manifest(MANIFESTS / "going_concern.csv")
        jobs = [(ARCHIVE.format(cik=cik, folder=accession.replace("-", ""), name=name),
                 RAW / "going_concern" / "files" / accession / name)
                for cik, accession, name in going_concern_files(con, cfg)]
        fetch_all(client, manifest, "going_concern", jobs)


if __name__ == "__main__":
    main(sys.argv[1:])
