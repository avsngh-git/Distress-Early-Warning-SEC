"""Pilot: do a local language model's answers about a report add to the main model's score?

The design and rule were written first (ANALYSIS_PLAN.md, 2026-12-22). Qwen runs in Ollama on this
machine; nothing is sent elsewhere. Answers are cached, so a rerun only reads what is missing.
Usage: python -m src.models.llm_pilot sample | fetch | excerpts | read [n] | guess | report
"""

import json
import re
import sys
import time
import urllib.request

import duckdb
import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import KFold

from src.ingest.common import MANIFESTS, RAW, ROOT, STAGED, load_config
from src.ingest.http import Client
from src.ingest.manifest import Manifest
from src.labels.fetch import ARCHIVE, fetch_all
from src.labels.item204 import mask, mask_defined_terms, reading_id
from src.labels.prepare import company_names, con
from src.labels.texts import read_text
from src.models.data import load
from src.models.last_inputs import doubt_inputs
from src.models.run import pct, table

FOLDER = ROOT / "data/marts/models/llm_pilot"
PAIRS, EXCERPTS = FOLDER / "pairs.parquet", FOLDER / "excerpts.parquet"
ANSWERS, GUESSES = FOLDER / "answers.jsonl", FOLDER / "guesses.jsonl"
OUT = ROOT / "reports/validation/llm_pilot.md"
SCORES = ROOT / "data/marts/models/rolling_scores.parquet"
OLLAMA, MODEL = "http://localhost:11434/api/chat", "qwen3.5-4b-text:q4_k_m"
N_PAIRS, SEED = 300, 20261222
CHARS, AROUND, EACH, MOST = 9000, 350, 2, 12
TOP = {"loan_trouble": 2, "lender_talks": 1, "cash": 2, "doubt": 2, "rescue": 1}

# Most telling first: each pattern gives at most EACH passages until the excerpt is full.
PASSAGES = [re.compile(p, re.I) for p in (
    r"(event|events) of default (has|have|had) occurred|(is|are|was|were) in default|"
    r"notices? of default|defaulted on|failed to (make|pay|repay)",
    r"not in compliance|non-?compliance with|(breach|violat)\w* (of )?[^.]{0,40}covenant|"
    r"covenant (breach|violation|default)",
    r"forbear|waive[rd][^.]{0,80}(covenant|default|lender)|standstill",
    r"substantial doubt",
    r"(not|in)\s?(be )?sufficient[^.]{0,80}(fund|cash|liquidity|operations|obligations)|"
    r"(cash|liquidity|funds)[^.]{0,80}(not|in)\s?(be )?sufficient",
    r"chapter (7|11)|bankruptcy (court|petition|protection)|strategic alternatives|"
    r"restructur\w+ (of )?(our|its|the)[^.]{0,30}(debt|indebtedness|capital)",
    r"(negotiat|discussions?|talks)\w*[^.]{0,60}(lender|creditor|noteholder|bondholder)",
    r"(sufficient|adequate|enough)[^.]{0,120}(twelve|12) months|(twelve|12) months[^.]{0,120}"
    r"(sufficient|adequate|enough)",
    r"working capital (deficit|deficiency)|liquidity and capital resources")]

INSTRUCTIONS = """You read passages from one company's quarterly or annual report. Names and dates
are masked. Answer only from what the passages say about THIS company now. Risks described with
"may", "could", "would" or "if", accounting rules, and contract terms are not facts about the
company. Judge each question on its own: losses or doubt do not mean there is loan trouble.
When the passages say nothing about a question, take the answer marked (default).

loan_trouble: 0 (default) = no problem with a loan or debt is stated, also when a loan is only due
soon; 1 = lenders waived a covenant or payment problem, or changed the loan to avoid one; 2 = the
passages say outright that a covenant is breached, a payment was missed, debt is past due, or a
loan is in default.
lender_talks: 1 = the company says it is now negotiating with lenders or creditors, or has a
forbearance agreement; 0 (default) = otherwise.
cash: 0 = it says its cash or funding is enough, such as for the next twelve months; 1 (default) =
not stated; 2 = it says cash is not enough, or that it must raise money to keep operating.
doubt: 0 (default) = no substantial doubt about continuing as a going concern; 1 = doubt was raised
but management says its plans removed it; 2 = substantial doubt is stated.
rescue: 1 = because of money problems the company says it is now considering a sale of the company,
a debt restructuring, winding down or bankruptcy; 0 (default) = otherwise.

Reply with JSON only."""


def log_odds(p):
    p = np.clip(p, 1e-6, 1 - 1e-6)
    return np.log(p / (1 - p))


def match(rows: pd.DataFrame, n: int, seed: int) -> pd.DataFrame:
    """One date per event company and its closest-scored quiet company on that date. `rows` needs
    scoring_date, cik, label_main, score."""
    rng = np.random.default_rng(seed)
    hits = rows[rows["label_main"]].sample(frac=1, random_state=seed).drop_duplicates("cik")
    used, out = set(), []
    for pair, hit in enumerate(hits.head(n).itertuples()):
        pool = rows[(rows["scoring_date"] == hit.scoring_date) & ~rows["label_main"]
                    & ~rows["cik"].isin(used)]
        gap = (log_odds(pool["score"]) - log_odds(hit.score)).abs()
        best = gap[gap == gap.min()].index
        chosen = rows.loc[rng.choice(best)]
        used.add(chosen["cik"])
        out += [(pair, True, hit.Index), (pair, False, chosen.name)]
    d = pd.DataFrame(out, columns=["pair", "failed", "row"])
    return d.join(rows[["scoring_date", "cik", "score", "rank"]], on="row")


def sample() -> None:
    rows = load()
    rows = rows[rows["at_risk"]].merge(
        pd.read_parquet(SCORES)[["scoring_date", "cik", "xgb_prices"]], on=["scoring_date", "cik"])
    rows = rows.rename(columns={"xgb_prices": "score"})
    rows["rank"] = rows.groupby("scoring_date")["score"].rank(pct=True, ascending=False)
    d = match(rows, N_PAIRS, SEED)
    d["rule_doubt"] = d["row"].map(doubt_inputs(rows.loc[d["row"].unique()])["doubt_latest"])
    duckdb.register("d", d)
    d = duckdb.sql(f"""
        SELECT d.*, f.accession, f.form, f.filing_date, f.primary_document AS document
        FROM d JOIN '{STAGED}/submissions_filings.parquet' f
          ON f.cik = d.cik AND f.filing_date < d.scoring_date AND f.primary_document <> ''
         AND f.form IN ('10-K', '10-KT', '10-Q', '10-QT')
        QUALIFY row_number() OVER (PARTITION BY d.pair, d.failed
                                   ORDER BY f.filing_date DESC, f.accession DESC) = 1
        ORDER BY pair, failed""").df()
    d["reading_id"] = [reading_id(f"{a}:{p}", "llm_pilot")
                       for a, p in zip(d["accession"], d["pair"], strict=True)]
    FOLDER.mkdir(parents=True, exist_ok=True)
    d.to_parquet(PAIRS, index=False)
    print(f"{len(d)} reports; {d['pair'].nunique()} pairs")
    print(d.groupby("failed")[["score", "rank", "rule_doubt"]].describe().T.to_string())


def path(accession: str, document: str):
    """The file, already there if an earlier step fetched it."""
    name = document.rsplit("/", 1)[-1]
    for folder in ("going_concern", "quarterly_doubt"):
        if (RAW / folder / "files" / accession / name).exists():
            return RAW / folder / "files" / accession / name
    return RAW / "llm_pilot" / accession / name


def fetch() -> None:
    d = pd.read_parquet(PAIRS)
    jobs = [(ARCHIVE.format(cik=r.cik, folder=r.accession.replace("-", ""), name=r.document),
             path(r.accession, r.document)) for r in d.itertuples()
            if "llm_pilot" in path(r.accession, r.document).parts]
    fetch_all(Client(load_config()), Manifest(MANIFESTS / "llm_pilot.csv"), "llm_pilot", jobs)


def passages(text: str) -> str:
    """The most telling passages, joined in the order they appear in the report."""
    spans: list[tuple[int, int]] = []
    for pattern in PASSAGES:
        taken = 0
        for m in pattern.finditer(text):
            lo, hi = max(0, m.start() - AROUND), m.end() + AROUND
            if any(lo < b and a < hi for a, b in spans):
                continue
            if len(spans) == MOST or sum(b - a for a, b in spans) + hi - lo > CHARS:
                break
            spans.append((lo, hi))
            taken += 1
            if taken == EACH:
                break
    return "\n\n---\n\n".join(text[a:b].strip() for a, b in sorted(spans))


def excerpts() -> None:
    d = pd.read_parquet(PAIRS)
    names = company_names(con(), d["cik"].unique().tolist())
    found = []
    for r in d.itertuples():
        file = path(r.accession, r.document)
        text = passages(read_text(file)) if file.exists() else ""
        found.append(mask_defined_terms(mask(text, names.get(r.cik, []))))
    d["excerpt"] = found
    # Shuffled, so that neither the model nor a reader sees which report belongs to which pair.
    d = d[["reading_id", "cik", "excerpt"]].sample(frac=1, random_state=SEED)
    d.to_parquet(EXCERPTS, index=False)
    print(d["excerpt"].str.len().describe(), (d["excerpt"] == "").sum(), "empty")


def ask(system: str, text: str, fields: dict) -> dict:
    schema = {"type": "object", "required": list(fields), "properties": fields}
    body = {"model": MODEL, "stream": False, "think": False, "format": schema,
            "options": {"temperature": 0, "num_ctx": 8192, "num_predict": 200, "seed": 0},
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": text}]}
    req = urllib.request.Request(OLLAMA, json.dumps(body).encode(),
                                 {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=600) as r:
        return json.loads(json.loads(r.read())["message"]["content"])


def run(file, system, fields, d) -> None:
    done = {json.loads(line)["reading_id"] for line in file.open()} if file.exists() else set()
    start = time.time()
    with file.open("a") as f:
        for n, r in enumerate(d.itertuples(), 1):
            if r.reading_id in done:
                continue
            answer = ask(system, r.excerpt or "(No relevant passage was found.)", fields)
            f.write(json.dumps({"reading_id": r.reading_id, **answer}) + "\n")
            f.flush()
            if n % 20 == 0:
                print(f"{n}/{len(d)} ({time.time() - start:.0f}s)", flush=True)


def read(n: int | None = None) -> None:
    fields = {k: {"type": "integer", "enum": list(range(top + 1))} for k, top in TOP.items()}
    run(ANSWERS, INSTRUCTIONS, fields, pd.read_parquet(EXCERPTS).head(n or 10**6))


def guess() -> None:
    d = pd.read_parquet(EXCERPTS).head(100)
    run(GUESSES, "These are masked passages from the report of a real US company. Name the "
        "company. If you cannot tell, answer unknown.", {"company": {"type": "string"}}, d)
    names = company_names(con(), d["cik"].unique().tolist())
    g = pd.read_json(GUESSES, lines=True).merge(d, on="reading_id")
    g["company"] = g["company"].str.lower().str.strip()
    right = [len(a) > 3 and any(a.split()[0] in n.lower().split() for n in names.get(k, []) if n)
             for a, k in zip(g["company"], g["cik"], strict=True)]
    print(f"guessed right (first word): {sum(right)} of {len(g)}")
    print(g["company"].value_counts().head(15), g[right][["cik", "company"]].to_string())


def wins(gap: np.ndarray, draws=2000, seed=SEED) -> tuple[float, float, float]:
    """Share of pairs in which the failed company is higher, ties half, with a 95% interval."""
    won = np.where(gap > 0, 1.0, np.where(gap < 0, 0.0, 0.5))
    rng = np.random.default_rng(seed)
    means = won[rng.integers(0, len(won), (draws, len(won)))].mean(axis=1)
    return won.mean(), *np.quantile(means, [0.025, 0.975])


def learned(x: np.ndarray, seed=SEED) -> np.ndarray:
    """Held-out score of each pair's difference, from a logit without intercept on the others."""
    out = np.zeros(len(x))
    for train, test in KFold(10, shuffle=True, random_state=seed).split(x):
        both = np.vstack([x[train], -x[train]])
        y = np.r_[np.ones(len(train)), np.zeros(len(train))]
        out[test] = LogisticRegression(fit_intercept=False).fit(both, y).decision_function(x[test])
    return out


def report() -> None:
    d = pd.read_parquet(PAIRS).merge(pd.read_json(ANSWERS, lines=True), on="reading_id")
    d = d[d.groupby("pair")["pair"].transform("size") == 2]
    d["total"] = sum(d[k] / top for k, top in TOP.items())
    d["log_odds"] = log_odds(d["score"])
    columns = ["total", *TOP, "rule_doubt", "log_odds"]
    failed, quiet = (d[d["failed"] == f].set_index("pair").sort_index() for f in (True, False))
    gap = failed[columns] - quiet[columns]

    def line(name, values, a="", b=""):
        w, lo, hi = wins(np.asarray(values, dtype=float))
        return [name, len(values), a, b, f"{pct(w)} ({pct(lo)} to {pct(hi)})"]
    body = [line(f"**{c}**" if c == "total" else c, gap[c], f"{failed[c].mean():.2f}",
                 f"{quiet[c].mean():.2f}") for c in columns]
    body += [line("Learned weights, answers", learned(gap[[*TOP]].to_numpy())),
             line("Learned weights, text rule and main score",
                  learned(gap[["rule_doubt", "log_odds"]].to_numpy())),
             line("Learned weights, all of these",
                  learned(gap[[*TOP, "rule_doubt", "log_odds"]].to_numpy()))]
    rank = failed["rank"]
    for name, keep in (("Total, top 2%", rank <= 0.02), ("Total, 2 to 10%", rank.between(
            0.02, 0.10, inclusive="right")), ("Total, below 10%", rank > 0.10)):
        body.append(line(name, gap.loc[keep, "total"]))
    w, lo, _ = wins(gap["total"].to_numpy())
    lines = ["# Pilot: a local language model reads the reports", "",
             f"Generated by `python -m src.models.llm_pilot report`. {MODEL}; vault not read.",
             "Pairs: a company that failed and one the main model scored the same on that date.",
             "The last column: how often the failed company is higher, ties half; chance is 50%.",
             "", *table(["Signal", "Pairs", "Mean, failed", "Mean, not failed", "Failed higher"],
                        body),
             "By the rule in the plan, a larger run is "
             f"**{'worth it' if w >= 0.6 and lo > 0.5 else 'not worth it'}**."]
    OUT.write_text("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    step = {"sample": sample, "fetch": fetch, "excerpts": excerpts, "read": read, "guess": guess,
            "report": report}[sys.argv[1]]
    step(*map(int, sys.argv[2:]))
