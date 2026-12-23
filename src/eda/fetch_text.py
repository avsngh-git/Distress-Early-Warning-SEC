"""Fetch the filing texts the feasibility notebook reads. Resumable; same SEC rules as module 1.

- text_pilot/: 60 random filings each of Item 4.01 8-Ks, Item 2.04 8-Ks and 10-Ks from small
  non-financial companies, to see whether the planned text signals can be extracted.
- item204/: every Item 2.04 8-K of US non-financial companies, to measure label noise.
"""

from pathlib import PurePosixPath

import duckdb

from src.ingest.common import MANIFESTS, RAW, STAGED, load_config
from src.ingest.http import Client
from src.ingest.manifest import Manifest

PILOT = {
    "item401": "form = '8-K' AND items LIKE '%4.01%'",
    "item204": "form = '8-K' AND items LIKE '%2.04%'",
    "tenk": "form = '10-K'",
}


def fetch(client, manifest, folder, rows) -> None:
    for n, (cik, accession, document) in enumerate(rows, 1):
        url = (
            f"https://www.sec.gov/Archives/edgar/data/{cik}/"
            f"{accession.replace('-', '')}/{document}"
        )
        suffix = PurePosixPath(document).suffix
        client.fetch(url, RAW / folder / f"{accession}{suffix}", manifest)
        if n % 250 == 0:
            print(f"{folder} {n}/{len(rows)}", flush=True)
    print(f"{folder}: {len(rows)} filings", flush=True)


def main() -> None:
    con = duckdb.connect()
    con.execute("SET memory_limit = '2GB'")
    filings = f"'{STAGED}/submissions_filings.parquet'"
    subs = f"'{STAGED}/fsds_sub/*.parquet'"
    index = f"'{STAGED}/edgar_index.parquet'"
    client = Client(load_config())

    pilot = Manifest(MANIFESTS / "text_pilot.csv")
    for name, condition in PILOT.items():
        rows = con.execute(f"""
            SELECT DISTINCT cik, accession, primary_document FROM {filings}
            WHERE {condition} AND filing_date BETWEEN '2012-01-01' AND '2022-12-31'
              AND primary_document <> ''
              AND cik IN (SELECT cik FROM {subs}
                          WHERE sic NOT BETWEEN 6000 AND 6999 AND afs IN ('4-NON', '5-SML'))
            ORDER BY hash(accession || '7') LIMIT 60
        """).fetchall()
        fetch(client, pilot, f"text_pilot/{name}", rows)

    rows = con.execute(f"""
        SELECT min(cik), accession, any_value(primary_document) FROM {filings}
        WHERE form = '8-K' AND items LIKE '%2.04%' AND primary_document <> ''
          AND filing_date BETWEEN '2012-01-01' AND '2025-12-31'
          AND accession IN (SELECT accession FROM {index})
          AND cik IN (SELECT cik FROM {subs}
                      WHERE sic NOT BETWEEN 6000 AND 6999 AND countryba = 'US')
        GROUP BY accession ORDER BY accession
    """).fetchall()
    fetch(client, Manifest(MANIFESTS / "item204.csv"), "item204", rows)


if __name__ == "__main__":
    main()
