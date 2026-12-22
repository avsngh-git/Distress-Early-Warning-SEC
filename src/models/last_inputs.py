"""Exploratory: do going-concern doubt in 10-Qs and the kind of news in 8-Ks help the main model?

The rule was written before the run (ANALYSIS_PLAN.md, 2026-12-22). Needs the texts fetched by
`src.models.quarterly_fetch`.
Usage: python -m src.models.last_inputs [read]   Output: reports/validation/last_inputs.md
"""

import re
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import duckdb
import pandas as pd

from src.ingest.common import RAW, ROOT, STAGED, load_config
from src.labels.texts import SENTENCE, read_text
from src.models import evaluate as ev
from src.models.features import CHOOSE_BEFORE
from src.models.ladder import xgb_with_prices
from src.models.run import Rolling, pct, points, table
from src.prices.features import price_inputs

OUT = ROOT / "reports/validation/last_inputs.md"
SCORES = ROOT / "data/marts/models/last_inputs_scores.parquet"
FILES = RAW / "quarterly_doubt" / "files"
VERDICTS = ROOT / "data/marts/models/quarterly_doubt.parquet"
ITEMS = {"n_listing_warning": "3.01", "n_people": "5.02", "n_restructuring": "2.05",
         "n_write_down": "2.06", "n_contract_ended": "1.02"}
DOUBTS = ["doubt_latest", "doubt_removed"]
RAISES = ["doubt_latest", "n_listing_warning"]
ABOUT = re.compile(r"substantial doubt", re.I)
# "may raise substantial doubt" and "if we cannot borrow" are risks, not a stated doubt.
UNSURE = re.compile(
    r"\b(may|might|could|would)\b[^.]{0,60}?substantial doubt|"
    r"\b(if|unless)\b[^.]*?substantial doubt|"
    r"\bwhether (or not )?(there|conditions?|events?|substantial|any|it|its|certain)\b[^.]*?"
    r"substantial doubt", re.I)
# Descriptions of the accounting standard, which most companies printed around 2014 to 2017.
STANDARD = re.compile(
    r"\bASU\b|accounting standards update|\bFASB\b|\bGAAP\b|an entity|\bguidance\b|"
    r"new standard|requires? (management|an? |certain|disclos)|express statement|"
    r"disclosures? (is|are|when|will)|when substantial doubt|when its plans", re.I)
FOUND = re.compile(
    r"\b(company|management|partnership|we) (has|have|had)?\s?(determined|concluded) that", re.I)
STATED = re.compile(
    r"\b(rais|creat|cast|indicat|giv|result|caus)\w*[^.]{0,80}?substantial doubt|"
    r"substantial doubt[^.]{0,160}?going concern", re.I)
KEPT = re.compile(
    r"(not|cannot|no assurance)\b[^.]{0,160}?(alleviat|mitigat)|(respect to|toward) alleviating|"
    r"in order to alleviate|alleviat[^.]*?\b(not|cannot)\b", re.I)
REMOVED = re.compile(
    r"alleviat|no longer|\bno substantial doubt|substantial doubt[^.;]{0,120}?(does|did) not exist|"
    r"\bnot (have|raise|create|cast|believe|constitute|aware)\b[^.,;]{0,25}?substantial doubt|"
    r"substantial doubt[^.;]{0,120}?(been|was|is) (resolved|removed|eliminated|mitigated)", re.I)


def doubt(text: str) -> tuple[str, str | None]:
    """'removed' if the report says plans have removed the doubt, 'stated' if it states one,
    else 'none', with the sentence that decided it."""
    stated = None
    for s in SENTENCE.findall(text):
        if not ABOUT.search(s) or UNSURE.search(s):
            continue
        if STANDARD.search(s) and not FOUND.search(s):
            continue
        kept = KEPT.search(s)
        if REMOVED.search(s) and not kept:
            return "removed", s.strip()[-400:]
        if stated is None and (kept or STATED.search(s)):
            stated = s.strip()[-400:]
    return ("stated", stated) if stated else ("none", None)


def read(folder: Path) -> tuple[str, str, str | None]:
    found = [doubt(read_text(p)) for p in sorted(folder.iterdir())
             if p.suffix.lower() in (".htm", ".html", ".txt")]
    for kind in ("removed", "stated"):
        for verdict, sentence in found:
            if verdict == kind:
                return folder.name, kind, sentence
    return folder.name, "none", None


def read_all() -> None:
    with ProcessPoolExecutor(4) as pool:
        rows = list(pool.map(read, sorted(FILES.iterdir()), chunksize=50))
    df = pd.DataFrame(rows, columns=["accession", "verdict", "evidence"])
    df.to_parquet(VERDICTS, index=False)
    print(df["verdict"].value_counts())


def reports() -> pd.DataFrame:
    """Original annual and quarterly reports, with what the 10-Qs say about the doubt."""
    return duckdb.sql(f"""
        SELECT DISTINCT f.cik, f.filing_date::TIMESTAMP AS filed, f.accession,
               f.form IN ('10-Q', '10-QT') AS quarterly, coalesce(v.verdict, 'none') AS verdict
        FROM '{STAGED}/submissions_filings.parquet' f LEFT JOIN '{VERDICTS}' v USING (accession)
        WHERE f.form IN ('10-K', '10-KT', '10-Q', '10-QT')
    """).df()


def doubt_inputs(rows: pd.DataFrame, filed: pd.DataFrame | None = None) -> pd.DataFrame:
    """DOUBTS on the index of `rows`, from the latest report before each scoring date. After a
    10-K this is the existing red flag."""
    filed = reports() if filed is None else filed
    filed = filed.astype({"filed": "datetime64[ns]"}).sort_values(["filed", "accession"])
    r = pd.DataFrame({"row": rows.index, "cik": rows["cik"].to_numpy(),
                      "day": rows["scoring_date"].to_numpy().astype("datetime64[ns]"),
                      "annual": rows["going_concern"].to_numpy(dtype=float)})
    got = pd.merge_asof(r.sort_values("day"), filed, left_on="day", right_on="filed", by="cik",
                        allow_exact_matches=False).set_index("row").reindex(rows.index)
    quarterly = got["quarterly"].eq(True)
    return pd.DataFrame({
        "doubt_latest": got["annual"].where(~quarterly, got["verdict"].eq("stated")).astype(float),
        "doubt_removed": (quarterly & got["verdict"].eq("removed")).astype(float)})


def news_inputs(rows: pd.DataFrame, events: pd.DataFrame | None = None) -> pd.DataFrame:
    """Original 8-Ks with each item in the 365 days before the scoring date."""
    if events is None:
        events = duckdb.sql(f"""
            SELECT DISTINCT cik, accession, filing_date::TIMESTAMP AS filed, items
            FROM '{STAGED}/submissions_filings.parquet' WHERE form = '8-K' AND items IS NOT NULL
        """).df()
    r = pd.DataFrame({"row": rows.index, "cik": rows["cik"].to_numpy(),
                      "day": rows["scoring_date"].to_numpy().astype("datetime64[ns]")})
    e = r.merge(events, on="cik")
    e = e[(e["filed"] < e["day"]) & (e["filed"] >= e["day"] - pd.Timedelta(days=365))]
    out = pd.DataFrame({name: e[e["items"].str.contains(item, regex=False)].groupby("row").size()
                        for name, item in ITEMS.items()})
    return out.reindex(rows.index).fillna(0.0)


def main() -> None:
    cfg = load_config()["models"]
    r = Rolling(cfg)
    rows = r.rows[r.rows["at_risk"]]
    prices, said, news = price_inputs(rows), doubt_inputs(rows), news_inputs(rows)

    def model(more=None):
        raises = [c for c in RAISES if more is not None and c in more]
        return xgb_with_prices(prices, device=cfg["device"], more=more, raises=raises)
    scores = r.score(rows, {"main": model(), "doubt": model(said), "news": model(news),
                            "both": model(said.join(news))}, jobs=3)
    pd.concat([rows.loc[scores.index, ["scoring_date", "cik"]], scores],
              axis=1).to_parquet(SCORES, index=False)

    early = rows.loc[scores.index, "scoring_date"] < CHOOSE_BEFORE
    small = rows["assets"] < cfg["small_assets"]
    unpriced = prices["has_price"].eq(0)
    kind, quiet = rows["first_main_type"], ~rows["label_main"]
    parts = {
        "**All, 2015-2022**": r.caught(rows, scores),
        "2015-2018": r.caught(rows, scores[early]), "2019-2022": r.caught(rows, scores[~early]),
        "No price": r.caught(rows, scores, keep=unpriced),
        "Assets under $10m": r.caught(rows, scores, keep=small),
        "Assets of $10m or more": r.caught(rows, scores, keep=~small),
        "Bankruptcies": r.caught(rows, scores, keep=kind.eq("bankruptcy") | quiet),
        "Defaults": r.caught(rows, scores, keep=kind.eq("default") | quiet),
        **{f"{100 * c:g}% list": r.caught(rows, scores, capacity=c)
           for c in cfg["capacity_curve"] if c != cfg["capacity"]}}
    body = [[name, len(c), *[pct(c[m].mean()) for m in scores],
             *[points(*r.compare(c, rows, m, "main")[:2]) for m in ("doubt", "news", "both")]]
            for name, c in parts.items()]
    quality = []
    for m in scores:
        listed = ev.review_list(rows, scores[m], cfg["capacity"], cfg["seed"])
        quality.append([m, pct(rows.loc[listed[listed].index, "label_main"].mean()),
                        f"{ev.events(rows, listed, 'label_main')['warning'].median():.0f}",
                        f"{ev.auc_by_date(rows, scores[m], 'label_main'):.3f}"])
    low = r.compare(parts["**All, 2015-2022**"], rows, "both", "main")[1][0]
    seen = said.join(news).loc[scores.index].gt(0)
    label = rows.loc[scores.index, "label_main"]
    lines = ["# Quarterly going-concern doubt and 8-K news, 2015-2022", "",
             "Generated by `python -m src.models.last_inputs`. Exploratory; vault not read.",
             "Cells are events caught by a 2% list; differences are in points (95% interval).", "",
             *table(["Events", "Number", "Main model", "Plus doubt", "Plus news", "Plus both",
                     "Doubt minus main", "News minus main", "Both minus main"], body),
             "By the rule in the plan, the inputs are "
             f"**{'added to' if low > 0 else 'not added to'}** the main model.", "",
             *table(["Model", "Listed rows that led to distress", "Median warning, days", "AUC"],
                    quality),
             "How often each input is above zero:", "",
             *table(["Input", "All rows", "Rows before an event"],
                    [[c, pct(seen[c].mean()), pct(seen.loc[label, c].mean())] for c in seen])]
    OUT.write_text("\n".join(lines))
    print("\n".join(lines))


if __name__ == "__main__":
    read_all() if sys.argv[1:] == ["read"] else main()
