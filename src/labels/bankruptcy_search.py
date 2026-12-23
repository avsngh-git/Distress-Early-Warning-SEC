"""Look for bankruptcies that no Item 1.03 8-K reported.

EDGAR full-text search is asked, quarter by quarter, for bankruptcy wording in 8-Ks, 10-Ks,
10-Qs and late-filing notices. Hits of panel companies with no confirmed bankruptcy by that
date are downloaded, and the sentences where a company seems to report its own bankruptcy
are listed. Reading decides: verdicts go in labels/bankruptcy_readings.csv with
found_by = search. Exhibits other than press releases are skipped, because loan agreements
all contain the wording.

Usage: python -m src.labels.bankruptcy_search [search|fetch|snippets ...]   (default: all)
Outputs: data/raw/bankruptcy_search/, data/marts/labels/bankruptcy_search.parquet
"""

import calendar
import json
import re
import sys
from datetime import date
from pathlib import PurePosixPath
from urllib.parse import quote

import duckdb
import pandas as pd

from src.ingest.common import MANIFESTS, RAW, STAGED, load_config
from src.ingest.http import Client
from src.ingest.manifest import Manifest
from src.labels.fetch import ARCHIVE, PAGE, SEARCH, fetch_all, universe_ciks
from src.labels.prepare import BANKRUPTCY_READINGS, CONFIRMED, OUT
from src.labels.texts import read_text

FOLDER = RAW / "bankruptcy_search"
PERIODIC = "10-K,10-Q"
LATE = "NT 10-K,NT 10-Q"
QUERIES = {
    "k8a": ("8-K", '"voluntary petition"'),
    "k8b": ("8-K", '"voluntary petitions"'),
    "abc8": ("8-K", '"assignment for the benefit of creditors"'),
    "per1": (PERIODIC, '"filed a voluntary petition"'),
    "per2": (PERIODIC, '"filed voluntary petitions"'),
    "cc": (PERIODIC, '"we filed for bankruptcy"'),
    "nt": (LATE, '"chapter 11"'),
    "nt7": (LATE, '"chapter 7"'),
}
WANTED = r"8-K|EX-99|10-K|10-Q|NT"  # document types worth reading
SELF = r"(?:the company|the registrant|we|the debtors?|the partnership|our company)"
EVENT = re.compile(
    rf"\b{SELF}\b[^.;]{{0,300}}?\b(?:filed|commenced)\b[^.;]{{0,60}}?"
    r"(?:voluntary petition|petitions? (?:for|under)|voluntary (?:case|proceeding)|"
    r"for (?:bankruptcy|chapter (?:7|11))|chapter (?:7|11) (?:case|petition|bankruptcy))"
    rf"|\b{SELF}\b[^.;]{{0,80}}?\b(?:made|executed|entered into|completed)\b[^.;]{{0,40}}"
    r"assignment for the benefit of (?:its )?creditors"
    r"|involuntary petition[^.;]{0,60}against (?:the company|us|the registrant)"
    r"|appoint\w*[^.;]{0,60}receiver (?:for|of|over) (?:the company|the registrant)",
    re.I)
# Contract terms and risk factors describe a bankruptcy that has not happened.
HYPOTHETICAL = re.compile(
    r"\b(?:shall|if|may(?!\s+\d)|might|could|would|unless|any|not yet|except)\b", re.I)
MONTHS = "|".join(calendar.month_name[1:])
DATE = re.compile(rf"(?:{MONTHS})\s+\d{{1,2}},?\s+20\d\d")
RECENT_DAYS = 550  # a petition date this close to the filing is news, not history
EARLIER_DAYS = 45  # a hit this close before a confirmed bankruptcy would not move its label


def search(client) -> None:
    folder = FOLDER / "search"
    folder.mkdir(parents=True, exist_ok=True)
    cfg = load_config()["labels"]
    end = min(cfg["text_end"], date.today())
    for year in range(cfg["item204_start"].year, end.year + 1):
        for month in (1, 4, 7, 10):
            first = date(year, month, 1)
            last = date(year, month + 2, calendar.monthrange(year, month + 2)[1])
            if first > end:
                continue
            for name, (forms, phrase) in QUERIES.items():
                dest = folder / f"{name}_{year}_{month}.json"
                if dest.exists():
                    continue
                hits, offset, total = [], 0, None
                while total is None or offset < total:
                    page = client.get_json(SEARCH.format(
                        q=quote(phrase), forms=quote(forms), start=first, end=last,
                        offset=offset))["hits"]
                    if page["total"]["relation"] != "eq":
                        raise RuntimeError(f"{dest.name}: too many hits; split the quarter")
                    total = page["total"]["value"]
                    offset += PAGE
                    keep = ("ciks", "form", "file_date", "items", "file_type")
                    hits += [{"id": h["_id"], **{k: h["_source"].get(k) for k in keep}}
                             for h in page["hits"]]
                    if not page["hits"]:
                        break
                dest.write_text(json.dumps(hits))


def candidates(con) -> pd.DataFrame:
    """Hits of panel companies dated before any confirmed bankruptcy, one row per document.

    8-Ks and late notices are all kept; of the periodic reports, each company's first two and
    last, since a bankruptcy is repeated in every later report.
    """
    rows = []
    for path in sorted((FOLDER / "search").glob("*.json")):
        for h in json.loads(path.read_text()):
            accession, _, name = h["id"].partition(":")
            rows += [(int(cik), accession, name, h["form"], h["file_type"] or "",
                      h["file_date"]) for cik in h["ciks"] or []]
    d = pd.DataFrame(rows, columns=["cik", "accession", "document", "form", "type", "date"])
    d["date"] = pd.to_datetime(d["date"])
    d = d.drop_duplicates(["cik", "accession", "document"])
    d = d[d["type"].str.match(WANTED)]
    in_panel = con.execute(f"SELECT cik FROM {universe_ciks(con)}").df()["cik"]
    read = pd.read_csv(BANKRUPTCY_READINGS)
    con.register("own", read[read["verdict"].isin(CONFIRMED)])
    first = con.execute(f"""
        SELECT cik, min(filing_date) AS d FROM own
        JOIN '{STAGED}/submissions_filings.parquet' USING (cik, accession) GROUP BY cik
    """).df().set_index("cik")["d"]
    d["confirmed"] = pd.to_datetime(d["cik"].map(first))
    earlier = (d["confirmed"] - d["date"]).dt.days > EARLIER_DAYS
    d = d[d["cik"].isin(in_panel) & (d["confirmed"].isna() | earlier)]
    d = d.sort_values(["cik", "date", "accession", "document"])
    periodic = d["type"].str.match("10-")
    p = d[periodic].groupby("cik")
    keep = (p.cumcount() < 2) | (p.cumcount(ascending=False) == 0)
    return pd.concat([d[~periodic], d[periodic][keep]]).reset_index(drop=True)


def dest(row):
    return FOLDER / "files" / row.accession / PurePosixPath(row.document).name


def fetch(con, client) -> None:
    jobs = [(ARCHIVE.format(cik=r.cik, folder=r.accession.replace("-", ""), name=r.document),
             dest(r)) for r in candidates(con).drop_duplicates(["accession", "document"])
            .itertuples()]
    fetch_all(client, Manifest(MANIFESTS / "bankruptcy_search.csv"), "bankruptcy_search", jobs)


def self_report(text: str, filed: pd.Timestamp) -> tuple[bool, str] | None:
    """The sentence that seems to report the company's own bankruptcy, and whether the first
    date near it is recent. A recent one is preferred."""
    best = None
    for m in EVENT.finditer(text):
        if HYPOTHETICAL.search(m[0]):
            continue
        around = text[max(0, m.start() - 150):m.end() + 150]
        dates = pd.to_datetime([re.sub(r"[\s,]+", " ", d) for d in DATE.findall(around)],
                               format="%B %d %Y", errors="coerce")
        if any(0 <= (filed - d).days <= RECENT_DAYS for d in dates.dropna()):
            return True, around
        best = best or (False, around)
    return best


def snippets(con) -> None:
    d = candidates(con)
    found = [self_report(read_text(dest(r)), r.date) if dest(r).exists() else None
             for r in d.itertuples()]
    d = d.assign(recent=[f[0] if f else None for f in found],
                 snippet=[f[1] if f else None for f in found])
    d = d[d["snippet"].notna()]
    d.to_parquet(OUT / "bankruptcy_search.parquet", index=False)
    print(f"bankruptcy_search: {len(d)} documents of {d['cik'].nunique()} companies to read")


def main(steps: list[str]) -> None:
    con = duckdb.connect()
    con.execute("SET memory_limit = '2GB'")
    steps = steps or ["search", "fetch", "snippets"]
    client = Client(load_config())
    if "search" in steps:
        search(client)
    if "fetch" in steps:
        fetch(con, client)
    if "snippets" in steps:
        snippets(con)


if __name__ == "__main__":
    main(sys.argv[1:])
