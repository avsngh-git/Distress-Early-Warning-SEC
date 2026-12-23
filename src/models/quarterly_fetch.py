"""Download the 10-Qs that EDGAR full-text search finds for "substantial doubt". Resumable.

Only for the test in `src.models.last_inputs`. Stops at the end of 2022, before the vault.
Usage: python -m src.models.quarterly_fetch
"""

from datetime import date

import duckdb

from src.ingest.common import MANIFESTS, RAW, load_config
from src.ingest.http import Client
from src.ingest.manifest import Manifest
from src.labels.fetch import ARCHIVE, fetch_all, going_concern_files, search

NAME = "quarterly_doubt"


class SometimesSaved(Manifest):
    """Rewriting the whole list after each of 48,000 files gets slow, so it is written every 200
    files. After a crash the files not yet listed are fetched again."""
    calls = 0

    def save(self) -> None:
        self.calls += 1
        if self.calls % 200 == 0:
            super().save()


def main() -> None:
    config = load_config()
    cfg = {**config["labels"], "text_start": date(2012, 4, 1), "text_end": date(2022, 12, 31),
           "going_concern_forms": ["10-Q", "10-QT"]}
    client = Client(config)
    search(client, cfg, NAME)
    con = duckdb.connect()
    con.execute("SET memory_limit = '2GB'")
    jobs = [(ARCHIVE.format(cik=cik, folder=accession.replace("-", ""), name=document),
             RAW / NAME / "files" / accession / document)
            for cik, accession, document in going_concern_files(con, cfg, NAME)]
    print(f"{len(jobs)} files to have", flush=True)
    manifest = SometimesSaved(MANIFESTS / f"{NAME}.csv")
    try:
        fetch_all(client, manifest, NAME, jobs)
    finally:
        Manifest.save(manifest)


if __name__ == "__main__":
    main()
