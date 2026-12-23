"""Going concern: a blind sample to compare the regex rule with a reading of the text.

The rule (texts.going_concern) looks for the doubt sentence inside the auditor's report. Here
a stratified sample of the 10-Ks the full-text search found is cut into masked excerpts: every
passage that says "substantial doubt", with context, in shuffled order and without the rule's
verdict. The same excerpts go to Claude's reading (labels/going_concern_readings.csv) and to
the hand-label page; `compare` scores the rule and the reading against the hand labels.

Usage: python -m src.labels.going_concern sample | compare
"""

import re
import sys
from pathlib import Path

import pandas as pd

from src.labels import item204, texts
from src.labels.prepare import OUT, RAW, company_names, con

ROOT = Path(__file__).resolve().parents[2]
LABELS = ROOT / "labels"
SAMPLE = {"going_concern": 60, "no_report_doubt": 60, "no_report": 30}
SEED = 2027
CONTEXT = 700  # characters either side of each mention
MAX_PASSAGES = 4
PHRASE = re.compile(r"substantial doubt", re.I)
ANSWERS = {"going_concern", "no_going_concern", "unclear"}


def passages(text: str) -> list[str]:
    """Each mention with context; mentions that overlap an earlier passage are merged."""
    spans: list[list[int]] = []
    for m in PHRASE.finditer(text):
        lo, hi = max(0, m.start() - CONTEXT), m.end() + CONTEXT
        if spans and lo <= spans[-1][1]:
            spans[-1][1] = hi
        else:
            spans.append([lo, hi])
    return [text[lo:hi].strip() for lo, hi in spans]


def excerpt(accession: str, names: list[str]) -> str:
    found: list[str] = []
    for p in sorted((RAW / "going_concern" / "files" / accession).iterdir()):
        if p.suffix.lower() in (".htm", ".html", ".txt"):
            found += passages(texts.read_text(p))
    if not found:
        return "(The phrase does not appear in the downloaded text.)"
    shown = found[:MAX_PASSAGES]
    more = f"\n\n({len(found) - len(shown)} more passages not shown.)" if len(found) > len(
        shown) else ""
    return "\n\n---\n\n".join(item204.mask(s, names) for s in shown) + more


def sample() -> None:
    gc = pd.read_parquet(OUT / "going_concern.parquet")
    parts = [gc[gc["going_concern_rule"] == k].sample(n=n, random_state=SEED)
             for k, n in SAMPLE.items()]
    s = pd.concat(parts).sample(frac=1, random_state=SEED)
    s["reading_id"] = s["accession"].map(lambda a: item204.reading_id(a, "going_concern"))
    # Weight each stratum back to its share of all search hits.
    share = gc["going_concern_rule"].value_counts()
    s["weight"] = s["going_concern_rule"].map(share / pd.Series(SAMPLE))
    names = company_names(con(), s["cik"].unique().tolist())
    s["excerpt"] = [excerpt(a, names.get(k, []))
                    for a, k in zip(s["accession"], s["cik"], strict=True)]
    s[["reading_id", "cik", "accession", "filing_date", "going_concern_rule", "weight",
       "excerpt"]] \
        .to_parquet(OUT / "going_concern_sample.parquet", index=False)
    folder = OUT / "going_concern_reading"
    folder.mkdir(parents=True, exist_ok=True)
    for old in folder.glob("batch_*.md"):
        old.unlink()
    for n, start in enumerate(range(0, len(s), 25), 1):
        part = s.iloc[start:start + 25]
        (folder / f"batch_{n:03d}.md").write_text(
            "\n\n".join(f"## {r.reading_id}\n\n{r.excerpt}" for r in part.itertuples()))
    print(f"going_concern sample: {len(s)} excerpts in {folder}")


def scores(truth: pd.Series, guess: pd.Series, weight: pd.Series) -> dict:
    """Weighted accuracy, precision and recall for 'going_concern' against the truth."""
    t, g = truth == "going_concern", guess == "going_concern"
    w = weight
    tp, fp, fn = (w * (t & g)).sum(), (w * (~t & g)).sum(), (w * (t & ~g)).sum()
    return {"n": int(len(t)), "accuracy": float((w * (t == g)).sum() / w.sum()),
            "precision": float(tp / (tp + fp)) if tp + fp else float("nan"),
            "recall": float(tp / (tp + fn)) if tp + fn else float("nan")}


def compare() -> None:
    s = pd.read_parquet(OUT / "going_concern_sample.parquet")
    gc = pd.read_parquet(OUT / "going_concern.parquet")
    # Weights come from the strata at sampling time (saved with the sample); the rule's
    # verdict is the current one, so a changed rule is scored on the same sample.
    # A filing made for several companies has one row per company; the verdict is the same.
    now = gc.drop_duplicates("accession").set_index("accession")["going_concern_rule"]
    s["rule"] = s["accession"].map(now).where(lambda r: r == "going_concern",
                                              "no_going_concern")
    claude = pd.read_csv(LABELS / "going_concern_readings.csv")
    s = s.merge(claude[["reading_id", "verdict"]].rename(columns={"verdict": "claude"}),
                on="reading_id", how="left")
    # Local models (src/labels/local_llm.py) write labels/going_concern_<model>.csv.
    readers = ["rule", "claude"]
    for p in sorted(LABELS.glob("going_concern_*.csv")):
        if p.name == "going_concern_readings.csv":
            continue
        name = p.stem.removeprefix("going_concern_")
        local = pd.read_csv(p)[["reading_id", "verdict"]].rename(columns={"verdict": name})
        s = s.merge(local, on="reading_id", how="left")
        readers.append(name)
    print("rule vs Claude (agreement):", scores(s["claude"], s["rule"], s["weight"]))
    hand_path = LABELS / "hand_labels_going_concern.csv"
    if not hand_path.exists():
        print(f"No hand labels yet ({hand_path.name}): only rule vs Claude is shown.")
        return
    hand = pd.read_csv(hand_path).rename(columns={"answer": "hand"})
    s = s.merge(hand[["reading_id", "hand"]], on="reading_id")
    s = s[s["hand"] != "unclear"]
    for who in readers:
        read = s[s[who].notna()]
        print(who, "vs hand labels:", scores(read["hand"], read[who], read["weight"]))


if __name__ == "__main__":
    {"sample": sample, "compare": compare}[sys.argv[1]]()
