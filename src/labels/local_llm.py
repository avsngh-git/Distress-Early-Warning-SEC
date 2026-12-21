"""A small local model (Ollama) reads the same masked going-concern excerpts.

Same excerpts and the same three answers as Claude's reading and the hand-label page, so
`python -m src.labels.going_concern compare` can score it next to the regex and Claude.
The model runs on this machine; nothing is sent elsewhere. Answers are cached per
reading_id in labels/going_concern_<tag>.csv, so a rerun only reads what is missing.

Usage: python -m src.labels.local_llm [model]   (default qwen3.5-4b-text:q4_k_m)
"""

import csv
import json
import re
import sys
import time
import urllib.request

import pandas as pd

from src.labels.going_concern import ANSWERS, LABELS
from src.labels.prepare import OUT

OLLAMA = "http://localhost:11434/api/chat"
DEFAULT_MODEL = "qwen3.5-4b-text:q4_k_m"

INSTRUCTIONS = """You read excerpts from a company's annual report (10-K). Names and dates are
masked. Decide whether THIS 10-K carries a going-concern opinion from the company's auditor.

Answer "going_concern" when the independent auditor's report in this filing says conditions
raise substantial doubt about the company's ability to continue as a going concern, or when the
company or an auditor's consent says the auditor's report includes that doubt.

Answer "no_going_concern" when the phrase appears only in: a description of an accounting
standard (for example ASU 2014-15); the auditor's standard description of responsibilities;
a hypothetical ("may", "could", "if"); doubt that management says was alleviated or does not
exist; a loan or contract term; or a prior year only.

Answer "unclear" when management states the doubt but no auditor is mentioned, the statements
are unaudited, the report belongs to another entity, or the excerpt does not show enough.

Reply with JSON only: {"verdict": "going_concern" | "no_going_concern" | "unclear",
"reason": "<at most 12 words>"}"""


def ask(model: str, excerpt: str) -> dict:
    body = {"model": model, "stream": False, "think": False, "format": "json",
            "options": {"temperature": 0, "num_ctx": 8192},
            "messages": [{"role": "system", "content": INSTRUCTIONS},
                         {"role": "user", "content": excerpt}]}
    req = urllib.request.Request(OLLAMA, json.dumps(body).encode(),
                                 {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=600) as r:
        text = json.loads(r.read())["message"]["content"]
    try:
        out = json.loads(text)
    except json.JSONDecodeError:
        m = re.search(r"going_concern|no_going_concern|unclear", text)
        out = {"verdict": m.group(0) if m else "unclear", "reason": "unparsed reply"}
    if out.get("verdict") not in ANSWERS:
        out = {"verdict": "unclear", "reason": f"invalid answer {out.get('verdict')!r}"[:80]}
    return out


def tag(model: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", model.lower()).strip("_")


def main(model: str = DEFAULT_MODEL) -> None:
    s = pd.read_parquet(OUT / "going_concern_sample.parquet")
    path = LABELS / f"going_concern_{tag(model)}.csv"
    done = set(pd.read_csv(path)["reading_id"]) if path.exists() else set()
    new = not path.exists()
    start = time.time()
    with path.open("a", newline="") as f:
        w = csv.writer(f)
        if new:
            w.writerow(["reading_id", "verdict", "reason", "seconds"])
        for n, r in enumerate(s.itertuples(), 1):
            if r.reading_id in done:
                continue
            t = time.time()
            out = ask(model, r.excerpt)
            w.writerow([r.reading_id, out["verdict"], str(out.get("reason", ""))[:120],
                        round(time.time() - t, 1)])
            f.flush()
            if n % 10 == 0:
                print(f"{model}: {n}/{len(s)} ({time.time() - start:.0f}s)", flush=True)
    print(f"{model}: answers in {path}")


if __name__ == "__main__":
    main(*sys.argv[1:2])
