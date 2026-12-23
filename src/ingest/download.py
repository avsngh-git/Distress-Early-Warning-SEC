"""Download every module 1 source into data/raw. Safe to re-run: finished files are skipped.

Usage: python -m src.ingest.download [source ...]   (default: all sources, in order)
"""

import gzip
import re
import sys
from urllib.parse import urljoin

from .common import MANIFESTS, RAW, load_config, quarters
from .http import Client, DownloadError
from .manifest import Manifest


def fsds_links(html: str, base: str) -> dict[str, str]:
    """Quarter -> zip URL, from the Financial Statement Data Sets page."""
    links = {}
    for href in re.findall(r'href="([^"]+\.zip)"', html):
        match = re.search(r"/(\d{4}q[1-4])\.zip$", href)
        if match:
            links[match[1]] = urljoin(base, href)
    return links


def form25nse_filenames(index_lines) -> set[str]:
    """Filing paths of Form 25-NSE rows in a master index, once per filing.

    The index lists a filing under both the exchange and the issuer, so the same accession
    number appears twice with different folders.
    """
    by_accession = {}
    for line in index_lines:
        fields = line.rstrip("\n").split("|")
        if len(fields) == 5 and fields[2] in ("25-NSE", "25-NSE/A"):
            accession = fields[4].rsplit("/", 1)[-1]
            by_accession.setdefault(accession, fields[4])
    return set(by_accession.values())


def download_fsds(client, cfg, manifest):
    src = cfg["sources"]["fsds"]
    wanted = quarters(src["start"], src["end"])
    page = RAW / "fsds" / "index.html"
    client.fetch(src["page"], page, manifest)
    client.fetch(src["documentation"], RAW / "fsds" / "documentation.pdf", manifest)
    links = fsds_links(page.read_text(), src["page"])
    missing = [q for q in wanted if q not in links]
    if missing:
        raise DownloadError(f"quarters not listed on the SEC page: {missing}")
    for q in wanted:
        client.fetch(links[q], RAW / "fsds" / f"{q}.zip", manifest)
        print(f"fsds {q}", flush=True)


def download_submissions(client, cfg, manifest):
    url = cfg["sources"]["submissions"]["url"]
    client.fetch(url, RAW / "submissions" / "submissions.zip", manifest)


def download_edgar_index(client, cfg, manifest):
    src = cfg["sources"]["edgar_index"]
    for q in quarters(src["start"], src["end"]):
        url = src["url"].format(year=q[:4], quarter=q[-1])
        client.fetch(url, RAW / "edgar_index" / f"{q}.gz", manifest)


def download_sic_codes(client, cfg, manifest):
    url = cfg["sources"]["sic_codes"]["url"]
    client.fetch(url, RAW / "reference" / "sic_codes.html", manifest)


def download_pcaob(client, cfg, manifest):
    url = cfg["sources"]["pcaob"]["url"]
    client.fetch(url, RAW / "pcaob" / "FirmFilings.zip", manifest)


def download_form25nse(client, cfg, _manifest):
    """Individual Form 25-NSE documents, listed by the indexes. Own manifest: many files."""
    manifest = Manifest(MANIFESTS / "form25nse.csv")
    template = cfg["sources"]["form25nse"]["url"]
    src = cfg["sources"]["edgar_index"]
    filenames = set()
    for q in quarters(src["start"], src["end"]):
        with gzip.open(RAW / "edgar_index" / f"{q}.gz", "rt", encoding="latin-1") as f:
            filenames |= form25nse_filenames(f)
    print(f"form25nse: {len(filenames)} filings listed", flush=True)
    for n, filename in enumerate(sorted(filenames), 1):
        dest = RAW / "form25nse" / filename.rsplit("/", 1)[-1]
        client.fetch(template.format(filename=filename), dest, manifest)
        if n % 500 == 0:
            print(f"form25nse {n}/{len(filenames)}", flush=True)


SOURCES = {
    "pcaob": download_pcaob,
    "sic_codes": download_sic_codes,
    "edgar_index": download_edgar_index,
    "fsds": download_fsds,
    "submissions": download_submissions,
    "form25nse": download_form25nse,
}


def main(names: list[str]) -> None:
    unknown = set(names) - set(SOURCES)
    if unknown:
        sys.exit(f"unknown source: {sorted(unknown)}; choose from {list(SOURCES)}")
    cfg = load_config()
    client = Client(cfg)
    manifest = Manifest(MANIFESTS / "raw.csv")
    for name in names or SOURCES:
        print(f"== {name}", flush=True)
        try:
            SOURCES[name](client, cfg, manifest)
        except DownloadError as e:
            sys.exit(f"{name}: {e}")


if __name__ == "__main__":
    main(sys.argv[1:])
