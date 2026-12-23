"""Read the fails-to-deliver files and match their securities to panel companies.

A security is matched by ticker: the start of the XBRL file names a company filed at the time, if
the issuer name is also alike. Failing that it is matched by issuer name (current and former names,
both sides abbreviated the same way). Every other security with the same six-character CUSIP issuer
code follows it. A ticker or name that fits two companies is not used. Preferred shares, warrants,
rights and notes are dropped.
Usage: python -m src.prices.match [vault_last | confirm_last]
Output: data/marts/prices/prices[_vault | _confirm].parquet
"""

import re
import sys
import zipfile
from difflib import SequenceMatcher

import duckdb
import pandas as pd

from src.ingest.common import RAW, ROOT, STAGED, load_config

PANEL = ROOT / "data" / "marts" / "panel" / "panel.parquet"
OUT = ROOT / "data" / "marts" / "prices" / "prices.parquet"
VAULT = OUT.with_name("prices_vault.parquet")  # through 2024, for the final test only
CONFIRM = OUT.with_name("prices_confirm.parquet")  # through August 2026, for the rest rule only
LONGEST = 30  # descriptions are cut at this length
NEAR = pd.Timedelta(days=400)  # a ticker counts this long before and after its filings
MIN_PREFIX = 10  # letters a cut name needs before it may match by its beginning

NOT_COMMON = re.compile(r"\b(?:PFD|PREF|PREFERRED|PREFERENCE|WTS?|WRTS?|WARRANTS?|RTS?|"
                        r"RIGHTS?|NOTES?|NTS|DEB|BDS?|BONDS?|ETF|ETN|FUND)\b|"
                        r"\bUNITS? (?:1|EX|CONS)")
SHARE_WORDS = re.compile(r"\b(COM|COMMON|CMN|CL|CLASS|ORD|ORDINARY|SHS|SHARES|STK|STOCK|"
                         r"SPONSORED|ADR|ADS|SER|SERIES|PAR|UNITS?|REPSTG|NEW|SUB|VTG)\b")
SHORT_LISTS = """
PHARM: PHARMACEUTICALS PHARMACEUTICAL PHARMA PHARMACEUTICL PHARMS
TECH: TECHNOLOGIES TECHNOLOGY TECHNOLOGI TECHS TECHNOL TECHNOLOGIE
INTL: INTERNATIONAL
RES: RESOURCES RESOURCE RESH RESEARCH
FINL: FINANCIAL
SYS: SYSTEMS SYSTEM
THERA: THERAPEUTICS THERAPEUTIC THERAPEUTCS THERAPEUTCIS
COMM: COMMUNICATIONS COMMUNICATION COMMS
SVC: SERVICES SERVICE SVCS
CAP: CAPITAL
IND: INDUSTRIES INDUSTRY INDS INDUSTRIAL
LAB: LABORATORIES LABORATORY LABS
ENTMT: ENTERTAINMENT
ENTPR: ENTERPRISES ENTERPRISE
MFG: MANUFACTURING
AMER: AMERICAN AMERICA AMERN
NATL: NATIONAL
PPTYS: PROPERTIES
PETE: PETROLEUM
EXPL: EXPLORATION
HLTH: HEALTH
HLTHCARE: HEALTHCARE
MED: MEDICAL
MGMT: MANAGEMENT
PTNRS: PARTNERS
PRODTN: PRODUCTION
PROD: PRODUCTS PRODS
ENGR: ENGINEERING
ELEC: ELECTRIC
ELECTRS: ELECTRONICS
SOFTWR: SOFTWARE
SOLUTION: SOLUTIONS SOLUTNS
NETWRK: NETWORKS NETWORK
INTERACT: INTERACTIVE
BIOSCI: BIOSCIENCES BIOSCIENCE
BIOTECH: BIOTECHNOLOGY BIOTECHNOLOGIES
MATLS: MATERIALS
TRANSN: TRANSPORTATION
GEN: GENERAL
UTD: UNITED
EQUIP: EQUIPMENT
MTRS: MOTORS
"""
SHORT = {long: line.split(":")[0] for line in SHORT_LISTS.strip().splitlines()
         for long in line.split(":")[1].split()}
DROP = set("INC INCORPORATED CORP CORPORATION CO COMPANY COMPANIES COS LTD LIMITED LLC LP PLC "
           "THE HOLDINGS HOLDING HLDGS HLDG HOLDCO GROUP GRP TRUST TR SA NV AG DE DEL MD CDA "
           "CANADA AND OF A".split())


def key(name: str) -> str:
    """A company name in one spelling: 'ACME Holdings, Inc.' and 'ACME HLDGS INC COM' agree."""
    text = re.sub(r"[/\\(].*$", " ", str(name).upper()).replace("&", " AND ")
    text = re.sub(r"['’.]", "", text)
    text = re.sub(r"[^A-Z0-9]+", " ", text)
    first = SHARE_WORDS.search(text, 3)
    if first:
        text = text[:first.start()]
    words = [SHORT.get(w, w) for w in text.split()]
    kept = [w for w in words if w not in DROP]
    return " ".join(kept or words)


def read_files(last: str) -> pd.DataFrame:
    """Every priced fail up to the month `last`: settlement date, CUSIP, description and the
    previous day's close."""
    parts = []
    for path in sorted((RAW / "fails").glob("*.zip")):
        if re.search(r"\d{6}", path.name)[0] > last:
            continue
        with zipfile.ZipFile(path) as z:
            lines = z.read(z.namelist()[0]).decode("latin1").splitlines()
        rows = [x.rsplit("|", 1) for x in lines[1:] if x.count("|") == 5]
        left = [r[0].split("|") for r in rows]
        parts.append(pd.DataFrame({"date": [r[0] for r in left], "cusip": [r[1] for r in left],
                                   "symbol": [r[2] for r in left],
                                   "description": [r[4].strip() for r in left],
                                   "price": pd.to_numeric([r[1] for r in rows],
                                                          errors="coerce")}))
    d = pd.concat(parts, ignore_index=True)
    d = d[d["price"] > 0].drop_duplicates(["date", "cusip"])
    d["date"] = pd.to_datetime(d["date"], format="%Y%m%d")
    return d


def company_names(con) -> pd.DataFrame:
    """Every name a panel company has used, as a key. Two companies can share one."""
    names = con.execute(f"""
        WITH panel AS (SELECT DISTINCT cik FROM '{PANEL}' WHERE in_universe),
             c AS (SELECT cik, name, former_names_json
                   FROM '{STAGED}/submissions_companies.parquet')
        SELECT cik, name FROM c WHERE cik IN (FROM panel)
        UNION SELECT cik, unnest(from_json(former_names_json, '[{{"name": "VARCHAR"}}]')).name
              FROM c WHERE cik IN (FROM panel)
        UNION SELECT cik, company FROM '{STAGED}/edgar_index.parquet' WHERE cik IN (FROM panel)
        UNION SELECT cik, name FROM '{PANEL}' WHERE in_universe
    """).df().dropna()
    names["key"] = names["name"].map(key)
    return names[names["key"].str.len() >= 3].drop_duplicates(["cik", "key"])[["cik", "key"]]


def company_tickers(con) -> pd.DataFrame:
    """Tickers at the start of XBRL file names (`htz-20141231.xml`), with their filing dates."""
    return con.execute(f"""
        SELECT cik, upper(regexp_extract(instance, '^([A-Za-z]{{1,5}})-?[0-9]{{8}}', 1)) AS symbol,
               min(filed) AS first, max(filed) AS last
        FROM '{STAGED}/fsds_sub/*.parquet'
        WHERE cik IN (SELECT cik FROM '{PANEL}' WHERE in_universe)
        GROUP BY 1, 2 HAVING symbol <> ''
    """).df()


def alike(a: str, b: str) -> bool:
    """Whether two name keys agree over the length of the shorter one, up to a misspelling."""
    n = min(len(a), len(b))
    return n >= 3 and SequenceMatcher(None, a[:n], b[:n]).ratio() >= 0.8


def by_ticker(securities: pd.DataFrame, tickers: pd.DataFrame, names: pd.DataFrame) -> pd.Series:
    """CIK per CUSIP where one company filed under the ticker then and its name is alike.
    `securities` has one row per CUSIP, symbol and description, with its first and last day."""
    s = securities.assign(key=securities["description"].map(key))
    # A Q is added in bankruptcy, and XXXX or ZZZZ marks a change of CUSIP.
    s["symbol"] = s["symbol"].str.replace(r"(XXXX|ZZZZ)$", "", regex=True)
    s = pd.concat([s, s[s["symbol"].str.fullmatch(r"\w{3,4}Q")].assign(
        symbol=lambda x: x["symbol"].str[:-1])])
    s = s.merge(tickers, on="symbol")
    s = s[(s["min"] <= s["last"] + NEAR) & (s["max"] >= s["first"] - NEAR)]
    s = s.merge(names, on="cik", suffixes=("", "_company"))
    s = s[[alike(a, b) for a, b in zip(s["key"], s["key_company"], strict=True)]]
    one = s.groupby("cusip")["cik"].agg(["nunique", "first"])
    return one.loc[one["nunique"] == 1, "first"]


def match(securities: pd.DataFrame, names: pd.DataFrame,
          known: pd.Series | None = None) -> pd.Series:
    """CIK per CUSIP. `securities` has one row per CUSIP and description; `known` holds matches by
    ticker, which come first."""
    s = securities.assign(key=securities["description"].map(key))
    names = names[~names["key"].duplicated(keep=False)]
    by_key = names.set_index("key")["cik"]
    s["cik"] = s["key"].map(by_key)
    # A description cut at 30 letters can end in part of a word ("ACME ENERGY INC C"), or be the
    # unique beginning of one name.
    full = s["description"].str.len() >= LONGEST
    s["cik"] = s["cik"].fillna(
        s["description"].where(full).str.rsplit(n=1).str[0].dropna().map(key).map(by_key))
    cut = s["cik"].isna() & full & (s["key"].str.len() >= MIN_PREFIX)
    ordered = names.sort_values("key").reset_index(drop=True)
    keys = ordered["key"].to_numpy()
    for i, k in s.loc[cut, "key"].items():
        lo, hi = keys.searchsorted(k), keys.searchsorted(k + "~")
        if ordered["cik"].iloc[lo:hi].nunique() == 1:
            s.loc[i, "cik"] = ordered["cik"].iloc[lo]
    s["issuer"] = s["cusip"].str[:6]
    known = pd.Series(dtype=float) if known is None else known
    s["cik"] = s["cusip"].map(known).fillna(s["cik"])
    found = s.dropna(subset=["cik"]).groupby("issuer")["cik"].agg(["nunique", "first"])
    issuer = found.loc[found["nunique"] == 1, "first"]
    whole = s.set_index("cusip")["issuer"].map(issuer).groupby(level=0).first()
    return known.reindex(whole.index).fillna(whole).dropna().astype(int)


def main(last: str = "last") -> None:
    con = duckdb.connect()
    d = read_files(load_config()["prices"][last])
    out = {"last": OUT, "vault_last": VAULT, "confirm_last": CONFIRM}[last]
    securities = d[["cusip", "description"]].drop_duplicates()
    bad = securities["description"].str.contains(NOT_COMMON)
    securities = securities[~securities["cusip"].isin(securities.loc[bad, "cusip"])]
    spans = d.groupby(["cusip", "symbol", "description"])["date"].agg(["min", "max"]).reset_index()
    names = company_names(con)
    known = by_ticker(spans[spans["cusip"].isin(securities["cusip"])], company_tickers(con), names)
    cik = match(securities, names, known)
    print(f"{len(known):,} securities matched by ticker, {len(cik):,} in all")
    d["cik"] = d["cusip"].map(cik)
    d = d.dropna(subset=["cik"]).astype({"cik": "int64"})
    # Two share classes on one day: keep the one seen on more days.
    d["days"] = d.groupby("cusip")["date"].transform("size")
    d = d.sort_values(["cik", "date", "days"]).drop_duplicates(["cik", "date"], keep="last")
    out.parent.mkdir(parents=True, exist_ok=True)
    d[["cik", "date", "cusip", "description", "price"]].to_parquet(out, index=False)
    print(f"prices: {len(d):,} prices of {d['cik'].nunique():,} companies")


if __name__ == "__main__":
    main(*sys.argv[1:])
