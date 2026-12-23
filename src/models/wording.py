"""Exploratory: does the wording of the latest 10-K add to the fixed gradient boosting?

Tested on a sample before all 44,000 reports are fetched (ANALYSIS_PLAN.md, 2026-12-22): every 10-K
in force on a company-date with an event, and a random part of the others, weighted back.
Usage: python -m src.models.wording [fetch|features|compare ...]   (default: all)
Output: data/raw/wording/, data/marts/models/wording*.parquet, reports/validation/wording_sample.md
"""

import re
import sys
from pathlib import PurePosixPath

import duckdb
import numpy as np
import pandas as pd
from joblib import Parallel, delayed
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from src.ingest.common import MANIFESTS, RAW, ROOT, STAGED, load_config
from src.ingest.http import Client
from src.ingest.manifest import Manifest
from src.labels.fetch import ARCHIVE, fetch_all
from src.labels.texts import read_text
from src.models import evaluate as ev
from src.models.data import load
from src.models.run import pct, points, table

SCORES = ROOT / "data/marts/models/rolling_scores.parquet"
SAMPLE = ROOT / "data/marts/models/wording_sample.parquet"
# Share of 10-Ks without an event that are read: more where the model already sees some risk,
# because only those companies can plausibly reach a 2% list.
SHARE_RISKY, SHARE_OTHER, RISKY = 0.30, 0.05, 0.10


def sample() -> pd.DataFrame:
    """Company-dates whose latest 10-K is in the sample, with their weights and file paths."""
    rows = load()
    rows = rows[rows["at_risk"] & rows["latest_10k_accession"].notna()]
    scores = pd.read_parquet(SCORES)[["scoring_date", "cik", "boosting"]]
    rows = rows.merge(scores, how="left", on=["scoring_date", "cik"])
    rows["rank"] = rows.groupby("scoring_date")["boosting"].rank(pct=True, ascending=False)
    doc = rows.groupby("latest_10k_accession").agg(
        event=("label_main", "max"), best=("rank", "min"), cik=("cik", "first"))
    doc["share"] = np.where(doc["event"], 1.0,
                            np.where(doc["best"] <= RISKY, SHARE_RISKY, SHARE_OTHER))
    draw = np.random.default_rng(load_config()["models"]["seed"]).random(len(doc))
    doc = doc[draw < doc["share"]]
    files = duckdb.sql(f"""
        SELECT accession AS latest_10k_accession, any_value(primary_document) AS document
        FROM '{STAGED}/submissions_filings.parquet' WHERE primary_document <> ''
        GROUP BY accession""").df()
    keep = ["scoring_date", "cik", "label_main", "first_main_date", "boosting",
            "latest_10k_accession", "latest_10k_date"]
    rows = rows[keep].merge(doc[["share"]], left_on="latest_10k_accession", right_index=True)
    rows = rows.merge(files, on="latest_10k_accession")
    rows["weight"] = 1 / rows["share"]
    return rows


def path(accession: str, document: str):
    """The file, already there if the going-concern search had found it."""
    name = PurePosixPath(document).name
    old = RAW / "going_concern" / "files" / accession / name
    return old if old.exists() else RAW / "wording" / accession / name


def fetch() -> None:
    rows = sample()
    rows.to_parquet(SAMPLE, index=False)
    docs = rows.drop_duplicates("latest_10k_accession")
    print(f"{len(docs)} reports, {len(rows)} company-dates, "
          f"{rows['label_main'].sum()} with an event")
    jobs = []
    for r in docs.itertuples():
        dest = path(r.latest_10k_accession, r.document)
        if "going_concern" not in dest.parts:
            jobs.append((ARCHIVE.format(cik=r.cik, name=r.document,
                                        folder=r.latest_10k_accession.replace("-", "")), dest))
    fetch_all(Client(load_config()), Manifest(MANIFESTS / "wording.csv"), "wording", jobs)


# Fixed before the test. Rates per 10,000 words; the words are the usual ones for trouble with
# lenders, cash and customers.
PHRASES = {
    "going_concern": r"going concern",
    "substantial_doubt": r"substantial doubt",
    "default": r"events? of default|in default|defaulted|notice of default",
    "covenant_trouble": r"(?:not in compliance|non-?compliance|breach|violat\w+)[^.]{0,80}covenant|"
                        r"covenant[^.]{0,80}(?:not in compliance|non-?compliance|breach|violat\w+)",
    "waiver": r"\bwaivers?\b|\bwaived\b",
    "forbearance": r"forbear\w*",
    "restructuring": r"restructur\w+",
    "bankruptcy": r"bankruptcy|chapter (?:11|7)\b|reorganization under",
    "liquidity_trouble": r"insufficient (?:liquidity|cash|funds|capital)|"
                         r"not have (?:sufficient|enough|adequate) "
                         r"(?:cash|funds|liquidity|capital)|"
                         r"unable to (?:repay|refinance|meet our|pay our|satisfy our)",
    "need_capital": r"need(?:s|ed)? (?:to raise )?additional (?:capital|financing|funds|funding)|"
                    r"raise (?:additional|sufficient) (?:capital|funds)",
    "strategic_alternatives": r"strategic alternatives",
    "listing_trouble": r"delist\w*|minimum bid price",
    "impairment": r"impairment",
    "decline": r"decreas\w+|declin\w+",
    "material_weakness": r"material weakness(?:es)?",
    "layoffs": r"reduction in force|workforce reduction|terminat\w+ (?:of )?employees|layoffs?",
    "toxic_notes": r"convertible (?:promissory )?notes?",
    "revolver": r"borrowing base|revolving credit",
}
COMPILED = {k: re.compile(v, re.I) for k, v in PHRASES.items()}
WORDS = ROOT / "data/marts/models/wording_features.parquet"
OUT = ROOT / "reports/validation/wording_sample.md"
FIRST_TEST = pd.Timestamp("2017-01-01")  # earlier test dates have too few scored training rows


def one_report(accession: str, document: str) -> dict | None:
    file = path(accession, document)
    if not file.exists():
        return None
    text = read_text(file)
    words = text.count(" ") + 1
    out = {f"w_{k}": np.log1p(1e4 * len(p.findall(text)) / words) for k, p in COMPILED.items()}
    return {"latest_10k_accession": accession, "log_words": np.log(words), **out}


def features() -> None:
    docs = pd.read_parquet(SAMPLE).drop_duplicates("latest_10k_accession")
    pairs = docs[["latest_10k_accession", "document"]].itertuples(index=False, name=None)
    found = Parallel(n_jobs=6)(delayed(one_report)(*p) for p in pairs)
    out = pd.DataFrame([f for f in found if f])
    out = out[out["log_words"] > np.log(1000)]  # shorter files are only a cover or an index
    out.to_parquet(WORDS, index=False)
    print(f"wording: {len(out)} of {len(docs)} reports read")


def weighted_list(d: pd.DataFrame, score: str, capacity: float) -> pd.Series:
    """Rows above the point where the weights of riskier rows reach the capacity, per date."""
    d = d.sort_values(["scoring_date", score], ascending=[True, False])
    before = d.groupby("scoring_date")["weight"].cumsum() - d["weight"]
    total = d.groupby("scoring_date")["weight"].transform("sum")
    return (before < capacity * total).sort_index()


def add_wording(d: pd.DataFrame, base: str, columns: list[str], window: int) -> pd.Series:
    """Out-of-sample risk from the base score plus wording, refitted at each test date."""
    d = d.assign(base=np.log(d[base] / (1 - d[base])))
    used = ["base", *columns]
    parts = []
    for date in d.loc[d["scoring_date"] >= FIRST_TEST, "scoring_date"].drop_duplicates():
        train = d[ev.training_rows(d, date, window)]
        test = d[d["scoring_date"] == date]
        model = make_pipeline(StandardScaler(), LogisticRegression(alpha=20, max_iter=5000))
        model.fit(train[used], train["label_main"],
                  logisticregression__sample_weight=train["weight"])
        parts.append(pd.Series(model.predict_proba(test[used])[:, 1], index=test.index))
    return pd.concat(parts)


def compare() -> None:
    cfg = load_config()
    d = pd.read_parquet(SAMPLE).merge(pd.read_parquet(WORDS), on="latest_10k_accession")
    prices = pd.read_parquet(ROOT / "data/marts/models/price_scores.parquet")
    companies, models = prices["cik"].nunique(), cfg["models"]
    d = d.dropna(subset=["boosting"]).merge(
        prices[["scoring_date", "cik", "prices"]], on=["scoring_date", "cik"])
    columns = ["log_words", *[f"w_{k}" for k in PHRASES]]
    lines = ["# Does the wording of the 10-K help? A sample test", "",
             "Generated by `python -m src.models.wording`. Exploratory; the vault was not read.",
             f"{d['latest_10k_accession'].nunique():,} reports, scoring dates 2017-2022,",
             "with other companies weighted back to the full population. A logit adds",
             "the wording to the out-of-sample score of each model.", ""]
    body = []
    for base, label in (("boosting", "Fixed model"), ("prices", "Model with prices")):
        d["with_words"] = add_wording(d, base, columns, cfg["labels"]["window_days"])
        t = d.dropna(subset=["with_words"])
        auc = {c: roc_auc_score(t["label_main"], t[c], sample_weight=t["weight"])
               for c in (base, "with_words")}
        for capacity in (0.02, 0.05):
            hit = pd.DataFrame({c: weighted_list(t, c, capacity) & t["label_main"]
                                for c in (base, "with_words")})
            caught = hit[t["label_main"]].groupby(t["cik"]).max()
            draws = ev.bootstrap(caught, companies, models["bootstrap_draws"], models["seed"])
            span = ev.interval(draws["with_words"] - draws[base])
            diff = caught["with_words"].mean() - caught[base].mean()
            body.append([label, f"{100 * capacity:.0f}%", len(caught), pct(caught[base].mean()),
                         pct(caught["with_words"].mean()), points(diff, span),
                         f"{auc[base]:.3f} to {auc['with_words']:.3f}"])
    lines += table(["Model", "List", "Events", "Without wording", "With wording",
                    "Difference in points", "AUC"], body)
    OUT.write_text("\n".join(lines))
    print("\n".join(lines))


def main(steps: list[str]) -> None:
    steps = steps or ["fetch", "features", "compare"]
    for name, step in {"fetch": fetch, "features": features, "compare": compare}.items():
        if name in steps:
            step()


if __name__ == "__main__":
    main(sys.argv[1:])
