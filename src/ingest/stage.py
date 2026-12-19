"""Turn raw files into typed Parquet tables in data/staged.

Staging types and renames columns; it does not drop suspicious rows. Data-quality decisions
belong to module 2. Casts are strict, so an unexpected format stops the run.

Usage: python -m src.ingest.stage [source ...]   (default: all sources)
"""

import gzip
import html
import json
import os
import re
import shutil
import sys
import tempfile
import zipfile
from pathlib import Path

import duckdb
import pyarrow as pa
import pyarrow.parquet as pq

from .common import MANIFESTS, RAW, ROOT, STAGED, kept_forms, load_config, quarters

# Columns not listed stay text, so columns the SEC adds later are kept.
DATE = "strptime({c}, '%Y%m%d')::DATE"
FSDS_CASTS = {
    "sub": {
        "cik": "{c}::BIGINT", "sic": "{c}::INTEGER", "wksi": "{c}::INTEGER",
        "prevrpt": "{c}::INTEGER", "detail": "{c}::INTEGER", "nciks": "{c}::INTEGER",
        "fy": "{c}::INTEGER", "changed": DATE, "period": DATE, "filed": DATE,
        "floatdate": DATE, "accepted": "{c}::TIMESTAMP",
    },
    "num": {"ddate": DATE, "qtrs": "{c}::INTEGER", "value": "{c}::DOUBLE"},
    "tag": {"custom": "{c}::INTEGER", "abstract": "{c}::INTEGER"},
    "pre": {"report": "{c}::INTEGER", "line": "{c}::INTEGER", "inpth": "{c}::INTEGER",
            "negating": "{c}::INTEGER"},
}

FILING_SCHEMA = pa.schema([
    ("cik", pa.int64()), ("accession", pa.string()), ("form", pa.string()),
    ("filing_date", pa.string()), ("report_date", pa.string()),
    ("acceptance_raw", pa.string()), ("items", pa.string()),
    ("primary_document", pa.string()),
])
COMPANY_SCHEMA = pa.schema([
    ("cik", pa.int64()), ("name", pa.string()), ("entity_type", pa.string()),
    ("sic_current", pa.string()), ("state_of_incorporation", pa.string()),
    ("fiscal_year_end", pa.string()), ("category", pa.string()),
    ("former_names_json", pa.string()),
])


def connect() -> duckdb.DuckDBPyConnection:
    con = duckdb.connect()
    con.execute("SET memory_limit = '4GB'")
    con.execute("SET preserve_insertion_order = false")
    return con


def write(con, select: str, dest: Path) -> None:
    """Write a query to Parquet; dest appears only once it is complete."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(dest.name + ".tmp")
    con.execute(f"COPY ({select}) TO '{tmp}' (FORMAT parquet, COMPRESSION zstd)")
    os.replace(tmp, dest)


def up_to_date(dest: Path, *inputs: Path) -> bool:
    inputs = (*inputs, Path(__file__))
    return dest.exists() and dest.stat().st_mtime > max(p.stat().st_mtime for p in inputs)


def stage_fsds_quarter(con, zip_path: Path, out: Path) -> None:
    quarter = zip_path.stem
    for table, casts in FSDS_CASTS.items():
        dest = out / f"fsds_{table}" / f"{quarter}.parquet"
        if up_to_date(dest, zip_path):
            continue
        with tempfile.TemporaryDirectory(dir=out) as tmp, zipfile.ZipFile(zip_path) as z:
            txt = Path(tmp) / f"{table}.txt"
            with z.open(f"{table}.txt") as src, txt.open("wb") as dst:
                shutil.copyfileobj(src, dst)
            with txt.open(encoding="utf-8") as f:
                columns = f.readline().rstrip("\r\n").split("\t")
            exprs = [
                casts.get(c, "{c}").format(c=f"nullif(\"{c}\", '')") + f' AS "{c}"'
                for c in columns
            ]
            # Standard CSV quoting: a quoted field may contain tabs and doubled quotes.
            write(con, f"""
                SELECT {", ".join(exprs)}, '{quarter}' AS source_quarter
                FROM read_csv('{txt}', delim='\t', header=true, quote='"', escape='"',
                              all_varchar=true, auto_detect=false, strict_mode=true,
                              columns={{{", ".join(f"'{c}': 'VARCHAR'" for c in columns)}}})
            """, dest)


def stage_fsds(con, cfg):
    src = cfg["sources"]["fsds"]
    for q in quarters(src["start"], src["end"]):
        stage_fsds_quarter(con, RAW / "fsds" / f"{q}.zip", STAGED)
        print(f"fsds {q}", flush=True)


def parse_master_index(lines, forms: set[str]):
    """Rows of kept forms: cik, company, form, filing date, path. Skips the preamble."""
    for line in lines:
        fields = line.rstrip("\r\n").split("|")
        if len(fields) == 5 and fields[0].isdigit() and fields[2] in forms:
            yield int(fields[0]), *fields[1:]


def stage_edgar_index(con, cfg):
    src = cfg["sources"]["edgar_index"]
    paths = [RAW / "edgar_index" / f"{q}.gz" for q in quarters(src["start"], src["end"])]
    forms = set(kept_forms(cfg))
    rows = []
    for path in paths:
        with gzip.open(path, "rt", encoding="latin-1") as f:
            rows += parse_master_index(f, forms)
    names = ["cik", "company", "form", "filing_date", "filename"]
    table = pa.table(dict(zip(names, map(list, zip(*rows, strict=True)), strict=True)))
    con.register("idx", table)
    write(con, """
        SELECT cik, company, form, filing_date::DATE AS filing_date,
               regexp_extract(filename, '([^/]+)\\.txt$', 1) AS accession, filename
        FROM idx
    """, STAGED / "edgar_index.parquet")
    con.unregister("idx")


def filing_rows(cik: int, block: dict, forms: set[str]) -> list[tuple]:
    """Kept filings from one column-oriented submissions block."""
    columns = [block[k] for k in ("accessionNumber", "form", "filingDate", "reportDate",
                                  "acceptanceDateTime", "items", "primaryDocument")]
    return [(cik, *row) for row in zip(*columns, strict=True) if row[1] in forms]


def stage_submissions(con, cfg):
    zip_path = RAW / "submissions" / "submissions.zip"
    filings_out = STAGED / "submissions_filings.parquet"
    companies_out = STAGED / "submissions_companies.parquet"
    if up_to_date(filings_out, zip_path, ROOT / "config.yaml") and up_to_date(
        companies_out, zip_path
    ):
        return
    forms = set(kept_forms(cfg))
    STAGED.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=STAGED) as tmp:
        f_tmp, c_tmp = Path(tmp) / "filings.parquet", Path(tmp) / "companies.parquet"
        filings, companies = [], []
        with (
            zipfile.ZipFile(zip_path) as z,
            pq.ParquetWriter(f_tmp, FILING_SCHEMA) as fw,
            pq.ParquetWriter(c_tmp, COMPANY_SCHEMA) as cw,
        ):
            def flush():
                for rows, schema, writer in ((filings, FILING_SCHEMA, fw),
                                             (companies, COMPANY_SCHEMA, cw)):
                    if rows:
                        cols = zip(*rows, strict=True)
                        writer.write_table(pa.table(
                            [pa.array(c, t) for c, t in zip(cols, schema.types, strict=True)],
                            schema=schema))
                        rows.clear()

            for n, name in enumerate(z.namelist(), 1):
                match = re.fullmatch(r"CIK(\d{10})(-submissions-\d+)?\.json", name)
                if not match:
                    continue
                cik, doc = int(match[1]), json.loads(z.read(name))
                if match[2]:  # overflow file: older filings only, no company fields
                    filings += filing_rows(cik, doc, forms)
                else:
                    recent = filing_rows(cik, doc["filings"]["recent"], forms)
                    filings += recent
                    if recent or doc["filings"]["files"]:
                        companies.append((
                            cik, doc["name"], doc.get("entityType"), doc.get("sic"),
                            doc.get("stateOfIncorporation"), doc.get("fiscalYearEnd"),
                            doc.get("category"), json.dumps(doc.get("formerNames") or []),
                        ))
                if len(filings) >= 500_000:
                    flush()
                if n % 100_000 == 0:
                    print(f"submissions {n}", flush=True)
            flush()
        # acceptance_raw stays text: its time zone must be checked against FSDS first.
        write(con, f"""
            SELECT * REPLACE (nullif(filing_date, '')::DATE AS filing_date,
                              nullif(report_date, '')::DATE AS report_date)
            FROM '{f_tmp}'
        """, filings_out)
        write(con, f"SELECT * FROM '{c_tmp}'", companies_out)


def stage_pcaob(con, cfg):
    """Form AP filings. Signers' phone numbers and emails are not needed, so they are dropped."""
    with tempfile.TemporaryDirectory() as tmp:
        with zipfile.ZipFile(RAW / "pcaob" / "FirmFilings.zip") as z:
            csv_path = Path(z.extract("FirmFilings.csv", tmp))
        con.execute(f"""
            CREATE OR REPLACE TEMP TABLE pcaob AS
            SELECT * FROM read_csv('{csv_path}', header=true, all_varchar=true,
                                   quote='"', escape='"', normalize_names=true)
        """)
    stamp = "strptime({c}, '%-m/%-d/%Y %I:%M:%S %p')"
    write(con, f"""
        SELECT * EXCLUDE (signed_phone_number, signed_email_address)
               REPLACE (issuer_cik::BIGINT AS issuer_cik, firm_id::BIGINT AS firm_id,
                        {stamp.format(c="audit_report_date")}::DATE AS audit_report_date,
                        {stamp.format(c="fiscal_period_end_date")}::DATE
                            AS fiscal_period_end_date,
                        {stamp.format(c="filing_date")} AS filing_date)
        FROM pcaob
    """, STAGED / "pcaob_form_ap.parquet")


def parse_sic_codes(text: str) -> list[tuple[int, str, str]]:
    """(sic, office, industry title) rows of the SEC's SIC code table."""
    rows = []
    for tr in re.findall(r"<tr.*?</tr>", text, re.S | re.I):
        cells = [html.unescape(re.sub(r"<[^>]+>", "", td)).strip()
                 for td in re.findall(r"<td.*?</td>", tr, re.S | re.I)]
        if len(cells) == 3 and cells[0].isdigit():
            rows.append((int(cells[0]), cells[1], cells[2]))
    return rows


def stage_sic_codes(con, cfg):
    rows = parse_sic_codes((RAW / "reference" / "sic_codes.html").read_text())
    if len(rows) < 300:
        raise ValueError(f"only {len(rows)} SIC codes parsed; the page layout has changed")
    con.register("sic", pa.table(dict(zip(("sic", "office", "title"),
                                          map(list, zip(*rows, strict=True)), strict=True))))
    write(con, "SELECT * FROM sic ORDER BY sic", STAGED / "sic_codes.parquet")
    con.unregister("sic")


def write_summary(con) -> None:
    """Row counts per staged table, committed so a rebuild can be compared."""
    lines = ["table,files,rows"]
    for path in sorted(STAGED.iterdir()):
        if path.suffix == ".parquet" or (path.is_dir() and any(path.glob("*.parquet"))):
            files = [path] if path.is_file() else sorted(path.glob("*.parquet"))
            rows = sum(pq.read_metadata(f).num_rows for f in files)
            lines.append(f"{path.stem},{len(files)},{rows}")
    (MANIFESTS / "staged_row_counts.csv").write_text("\n".join(lines) + "\n")


SOURCES = {
    "pcaob": stage_pcaob,
    "sic_codes": stage_sic_codes,
    "edgar_index": stage_edgar_index,
    "fsds": stage_fsds,
    "submissions": stage_submissions,
}


def main(names: list[str]) -> None:
    unknown = set(names) - set(SOURCES)
    if unknown:
        sys.exit(f"unknown source: {sorted(unknown)}; choose from {list(SOURCES)}")
    cfg, con = load_config(), connect()
    STAGED.mkdir(parents=True, exist_ok=True)
    for name in names or SOURCES:
        print(f"== {name}", flush=True)
        SOURCES[name](con, cfg)
    write_summary(con)


if __name__ == "__main__":
    main(sys.argv[1:])
