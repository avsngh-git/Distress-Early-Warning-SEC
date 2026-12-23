"""Download the SEC fails-to-deliver files, which carry closing prices. Resumable.

Usage: python -m src.prices.fetch [vault_last | confirm_last]
Output: data/raw/fails/*.zip, manifests/fails.csv
"""

import re
import sys

from src.ingest.common import MANIFESTS, RAW, load_config
from src.ingest.http import Client, DownloadError
from src.ingest.manifest import Manifest
from src.labels.fetch import fetch_all

LINK = re.compile(r'href="([^"]*cnsfails(\d{6})[ab][^"]*\.zip)"')


def main(last: str = "last") -> None:
    config = load_config()
    cfg = config["prices"]
    client = Client(config)
    with client._get(cfg["page"], {}) as r:
        if r.status_code != 200:
            raise DownloadError(f"HTTP {r.status_code} for {cfg['page']}")
        links = LINK.findall(r.text)
    jobs = [("https://www.sec.gov" + url, RAW / "fails" / url.rsplit("/", 1)[1])
            for url, month in sorted(links, key=lambda x: x[1])
            if cfg["first"] <= month <= cfg[last]]
    fetch_all(client, Manifest(MANIFESTS / "fails.csv"), "fails", jobs)


if __name__ == "__main__":
    main(*sys.argv[1:])
