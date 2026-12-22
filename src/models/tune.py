"""Exploratory: tune gradient boosting inside each rolling test, using only the past.

For a test date T, a setting is judged on validation dates V whose own label window had closed
by T, each scored by a model trained on windows closed by V. The setting with the lowest log loss
over those dates is refitted on everything closed by T, then scores T once. Capture is never used
to choose. The search space and this rule were fixed before any tuned result was seen.

Usage: python -m src.models.tune   (after python -m src.models.run)
Output: data/marts/models/tuned_scores.parquet, reports/validation/tuning.md
"""

import itertools

import numpy as np
import pandas as pd
from joblib import Parallel, delayed

from src.ingest.common import ROOT
from src.models import evaluate as ev
from src.models.data import BASELINE, RED_FLAGS, Prep
from src.models.ladder import FIXED, booster, boosting
from src.models.run import SCORES, Rolling, load_config, pct, points, table

COLUMNS = [*BASELINE, *RED_FLAGS]
TUNED = ROOT / "data" / "marts" / "models" / "tuned_scores.parquet"
REPORT = ROOT / "reports" / "validation" / "tuning.md"
SPACE = {"learning_rate": [0.02, 0.05, 0.1], "max_depth": [2, 3, 4, 6],
         "min_samples_leaf": [50, 200, 500], "l2_regularization": [1, 10, 100],
         "max_features": [0.3, 0.5, 1.0]}


def candidates(count: int, seed: int) -> list[dict]:
    """The fixed settings plus a random draw from the grid. Tree counts are tried for each."""
    grid = [dict(zip(SPACE, v, strict=True)) for v in itertools.product(*SPACE.values())]
    fixed = {k: FIXED[k] for k in SPACE}
    grid.remove(fixed)
    picked = np.random.default_rng(seed).choice(len(grid), count - 1, replace=False)
    return [fixed, *[grid[i] for i in picked]]


def eligible(validation_dates, test_date, window_days: int) -> list:
    """Validation dates whose label window had closed by the test date."""
    return [v for v in validation_dates if v + pd.Timedelta(days=window_days) <= test_date]


def total_loss(y: np.ndarray, p: np.ndarray) -> float:
    p = np.clip(p, 1e-7, 1 - 1e-7)
    return float(-(y * np.log(p) + (1 - y) * np.log(1 - p)).sum())


def validate(train_x, y, test_x, truth, settings, trees) -> list[float]:
    model = booster(COLUMNS, {**settings, "max_iter": max(trees)}, seed=0).fit(train_x, y)
    staged = {i + 1: p for i, p in enumerate(model.staged_predict_proba(test_x)) if i + 1 in trees}
    return [total_loss(truth, staged[t][:, 1]) for t in trees]


def choose(losses: pd.DataFrame, dates) -> tuple:
    """(candidate, trees) with the lowest log loss per row over these validation dates."""
    part = losses[losses["date"].isin(dates)].groupby(["candidate", "trees"])[["loss", "n"]].sum()
    return (part["loss"] / part["n"]).idxmin()


def main() -> None:
    cfg = load_config()["models"]
    r = Rolling(cfg)
    rows = r.rows[r.rows["at_risk"]]
    trees = cfg["tuning"]["trees"]
    options = candidates(cfg["tuning"]["candidates"], cfg["seed"])
    clip = tuple(cfg["clip"])

    every = list(rows["scoring_date"].drop_duplicates())
    validation = [d for d in eligible(every, r.dates[-1], r.window)
                  if ev.training_rows(rows, d, r.window).any()]
    folds = {}
    for date in validation:
        train = rows[ev.training_rows(rows, date, r.window)]
        test = rows[rows["scoring_date"] == date]
        prep = Prep(train, clip)
        folds[date] = (prep(train)[COLUMNS].astype("float32"), train["label_main"].to_numpy(int),
                       prep(test)[COLUMNS].astype("float32"), test["label_main"].to_numpy(int))
    jobs = [(date, k) for date in validation for k in range(len(options))]
    found = Parallel(n_jobs=6, verbose=1)(
        delayed(validate)(*folds[date], options[k], trees) for date, k in jobs)
    losses = pd.DataFrame([(date, k, t, loss, len(folds[date][3]))
                           for (date, k), row in zip(jobs, found, strict=True)
                           for t, loss in zip(trees, row, strict=True)],
                          columns=["date", "candidate", "trees", "loss", "n"])

    chosen = {t: choose(losses, eligible(validation, t, r.window)) for t in r.dates}

    def score_date(date):
        candidate, count = chosen[date]
        train = rows[ev.training_rows(rows, date, r.window)]
        test = rows[rows["scoring_date"] == date]
        prep = Prep(train, clip)
        model = boosting(COLUMNS, settings={**options[candidate], "max_iter": int(count)})
        return pd.Series(model(prep(train), prep(test), train["label_main"].to_numpy(int)),
                         index=test.index)

    tuned = pd.concat(Parallel(n_jobs=6)(delayed(score_date)(d) for d in r.dates))
    saved = pd.read_parquet(SCORES).set_index(["scoring_date", "cik"])["boosting"]
    key = pd.MultiIndex.from_frame(rows.loc[tuned.index, ["scoring_date", "cik"]])
    scores = pd.DataFrame({"fixed": saved.reindex(key).to_numpy(), "tuned": tuned})
    assert scores.notna().all().all()
    pd.concat([rows.loc[scores.index, ["scoring_date", "cik", "label_main"]], scores],
              axis=1).to_parquet(TUNED, index=False)

    caught = r.caught(rows, scores)
    diff, span, draws = r.compare(caught, rows, "tuned", "fixed")
    y = rows.loc[scores.index, "label_main"].to_numpy(int)
    body = []
    for name in ("fixed", "tuned"):
        listed = ev.review_list(rows, scores[name], cfg["capacity"], cfg["seed"])
        low, high = ev.interval(draws[name])
        body.append([name.capitalize(), pct(caught[name].mean()), f"{pct(low)} to {pct(high)}",
                     pct(rows.loc[listed[listed].index, "label_main"].mean()),
                     f"{ev.auc_by_date(rows, scores[name], 'label_main'):.3f}",
                     f"{total_loss(y, scores[name].to_numpy()) / len(y):.5f}"])
    curve = [[f"{100 * c:g}%", *[pct(v) for v in r.caught(rows, scores, capacity=c).mean()]]
             for c in cfg["capacity_curve"]]
    picks = [[f"{d:%d %b %Y}", len(eligible(validation, d, r.window)), int(t),
              *[options[k][s] for s in SPACE]] for d, (k, t) in chosen.items()]
    lines = ["# Tuned against fixed gradient boosting, 2015-2022", "",
             "Generated by `python -m src.models.tune`. Exploratory: tuning was added on "
             "21 December 2026, after the fixed model's result was seen. The vault was not read.",
             "", f"At each test date, {len(options)} settings x {len(trees)} tree counts were "
             "compared by log loss on earlier dates whose label windows had closed. Capture was "
             "never used to choose.", "",
             *table(["Settings", "Events caught", "95% interval",
                     "Listed rows that led to distress", "AUC, mean over dates", "Log loss"], body),
             f"Tuned minus fixed, in points: **{points(diff, span)}**.", "",
             "## Events caught at other capacities", "",
             *table(["Reviewed per date", "Fixed", "Tuned"], curve),
             "## Settings chosen at each test date", "",
             *table(["Test date", "Validation dates", "Trees", *SPACE], picks)]
    REPORT.write_text("\n".join(lines))
    print("\n".join(lines))


if __name__ == "__main__":
    main()
