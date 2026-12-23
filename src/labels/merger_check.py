"""Spot-check of exits labelled as mergers: 50 at random, with the filing that signalled each.

For an 8-K signal (Items 2.01 with 5.01 or 3.01) the 8-K is downloaded to data/raw/merger_check
and an excerpt around Item 2.01 is shown; for a Form 25 under Rule 12d2-2(a) the security and
rule are shown. The verdicts go in labels/merger_check.csv (reading_id, verdict, note) with
verdict merger, not_merger or unclear.

Usage: python -m src.labels.merger_check sample | score
"""

import re
import sys
from pathlib import Path

import duckdb
import pandas as pd

from src.ingest.common import MANIFESTS, RAW, STAGED, load_config
from src.ingest.http import Client
from src.ingest.manifest import Manifest
from src.labels import item204, texts
from src.labels.fetch import fetch_documents

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "data" / "marts" / "labels"
N, SEED = 50, 2028
ITEM201 = re.compile(r"item\s*2\.01", re.I)


def sample() -> None:
    c = duckdb.connect(str(OUT.parent / "panel.duckdb"), read_only=True)
    # The exit date of a merger is its signal's filing date (int_exits).
    s = c.execute(f"""
        with picked as (
            select * from (select * from main.int_exits
            where exit_type = 'merger'
              and cik in (select cik from '{OUT.parent}/panel/panel.parquet' where in_universe))
            -- USING SAMPLE runs before WHERE, so filter first.
            using sample reservoir({N} rows) repeatable ({SEED})
        ),
        sig as (
            select issuer_cik as cik, filed as signal_date, accession, 'Form 25 ' || rule as kind,
                   security, null as primary_document
            from '{OUT}/form25.parquet' where rule = '(a)' and is_common
            union all
            select f.cik, f.filing_date, f.accession, '8-K ' || f.items, null, f.primary_document
            from '{STAGED}/submissions_filings.parquet' as f
            where f.form = '8-K' and f.items like '%2.01%'
              and (f.items like '%5.01%' or f.items like '%3.01%')
        )
        select p.cik, p.last_report_date, p.exit_date, s.signal_date, s.accession, s.kind,
               s.security, s.primary_document
        from picked as p
        join sig as s on s.cik = p.cik and s.signal_date = p.exit_date
        qualify row_number() over (partition by p.cik order by s.kind) = 1
    """).df()
    names = dict(c.execute(f"""select cik, any_value(company) from '{STAGED}/edgar_index.parquet'
                              group by cik""").fetchall())
    rows = [(k, a, d) for k, a, d in s[["cik", "accession", "primary_document"]].itertuples(
        index=False) if isinstance(d, str) and d]
    fetch_documents(Client(load_config()), Manifest(MANIFESTS / "merger_check.csv"),
                    "merger_check", rows)
    parts = []
    for r in s.itertuples():
        rid = item204.reading_id(r.accession, "merger_check")
        head = (f"## {rid}\n\n{names.get(r.cik, '?')} (cik {r.cik}); last 10-K/10-Q "
                f"{r.last_report_date:%Y-%m-%d}; signal {r.kind} filed {r.signal_date:%Y-%m-%d}")
        if isinstance(r.primary_document, str) and r.primary_document:
            path = RAW / "merger_check" / f"{r.accession}{Path(r.primary_document).suffix}"
            text = texts.read_text(path)
            m = ITEM201.search(text)
            start = m.start() if m else 0
            parts.append(f"{head}\n\n{text[start:start + 1500].strip()}")
        else:
            parts.append(f"{head}\n\nSecurity: {r.security}")
        s.loc[r.Index, "reading_id"] = rid
    s.to_parquet(OUT / "merger_check.parquet", index=False)
    (OUT / "merger_check.md").write_text("\n\n".join(parts))
    print(f"merger_check: {len(s)} exits in {OUT / 'merger_check.md'}")


def score() -> None:
    v = pd.read_csv(ROOT / "labels" / "merger_check.csv")
    print(v["verdict"].value_counts().to_string())
    decided = v[v["verdict"] != "unclear"]
    print(f"merger share among decided: {(decided['verdict'] == 'merger').mean():.2f} "
          f"of {len(decided)}")


if __name__ == "__main__":
    {"sample": sample, "score": score}[sys.argv[1]]()
