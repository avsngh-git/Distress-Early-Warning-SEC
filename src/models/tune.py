"""Exploratory: XGBoost as the main model, tuned by Bayesian optimisation on past data only.

For each test year, settings are judged on earlier scoring dates whose label windows had closed by
the year's first test date. A Gaussian process fitted to those results proposes the next settings.
The best few are averaged and score the year. The plan was written before the run
(ANALYSIS_PLAN.md, 2026-12-22). Runs on the GPU if `device` in config.yaml is cuda.

Usage: python -m src.models.tune   (after python -m src.models.run)
Output: data/marts/models/tuned_scores.parquet, tuning_trials.parquet, reports/validation/tuning.md
"""

import warnings

import numpy as np
import pandas as pd
from joblib import Parallel, delayed
from scipy.stats import norm, qmc, spearmanr
from sklearn.exceptions import ConvergenceWarning
from sklearn.gaussian_process import GaussianProcessRegressor
from sklearn.gaussian_process.kernels import ConstantKernel, Matern, WhiteKernel
from sklearn.metrics import average_precision_score
from xgboost import DMatrix

from src.ingest.common import ROOT, load_config
from src.models import evaluate as ev
from src.models.data import BASELINE, RED_FLAGS, Prep
from src.models.ladder import XGB_FIXED, xgb_booster
from src.models.run import SCORES, Rolling, pct, points, table
from src.prices.features import price_inputs

PLAIN = [*BASELINE, *RED_FLAGS]
TUNED = SCORES.with_name("tuned_scores.parquet")
TRIALS = SCORES.with_name("tuning_trials.parquet")
REPORT = ROOT / "reports" / "validation" / "tuning.md"

# Name: (low, high, log scale). `forget` is one over the half-life of a training row in years.
SPACE = {"learning_rate": (0.01, 0.2, True), "max_depth": (2, 6, False),
         "min_child_weight": (0.5, 50, True), "reg_lambda": (0.1, 100, True),
         "colsample_bynode": (0.2, 1.0, False), "subsample": (0.5, 1.0, False),
         "forget": (0.0, 1.0, False)}
WHOLE = ("max_depth",)
FIXED = {**{k: XGB_FIXED[k] for k in SPACE if k != "forget"}, "forget": 0.0}


def decode(unit: np.ndarray) -> dict:
    """Settings for a point in the unit cube."""
    out = {}
    for u, (name, (low, high, log)) in zip(unit, SPACE.items(), strict=True):
        value = low * (high / low) ** u if log else low + u * (high - low)
        out[name] = round(value) if name in WHOLE else float(value)
    return out


def encode(settings: dict) -> np.ndarray:
    """The point in the unit cube for some settings."""
    return np.array([np.log(settings[n] / low) / np.log(high / low) if log
                     else (settings[n] - low) / (high - low)
                     for n, (low, high, log) in SPACE.items()])


def eligible(validation_dates, test_date, window_days: int) -> list:
    """Validation dates whose label window had closed by the test date."""
    return [v for v in validation_dates if v + pd.Timedelta(days=window_days) <= test_date]


def tree_counts(settings: dict, trees: list[int]) -> list[int]:
    """Tree counts worth trying: past learning rate x trees = 20 the model only overfits."""
    return [t for t in trees if t * settings["learning_rate"] <= 20] or trees[:1]


def recency_weights(dates: pd.Series, date, forget: float) -> np.ndarray:
    """Training weights that halve every 1 / forget years, with mean one."""
    years = (date - dates).dt.days.to_numpy() / 365.25
    weight = 0.5 ** (years * forget)
    return weight / weight.mean()


def mean_quality(trials: pd.DataFrame, dates) -> pd.DataFrame:
    """Average precision above the fixed settings (setting 0) on the same dates, weighted by
    events. One row per setting, one column per tree count."""
    part = trials[trials["date"].isin(dates)]
    base = part[(part["setting"] == 0) & (part["trees"] == XGB_FIXED["n_estimators"])]
    gain = part["ap"] - part["date"].map(base.set_index("date")["ap"])
    total = (gain * part["events"]).groupby([part["setting"], part["trees"]]).sum()
    return (total / part.groupby(["setting", "trees"])["events"].sum()).unstack()


def propose(points_seen: np.ndarray, quality: np.ndarray, count: int, seed: int) -> np.ndarray:
    """The next settings to try: highest expected improvement under a Gaussian process. After each
    pick the process is told its own guess came true, so that picks spread out."""
    rng = np.random.default_rng(seed)
    scale = quality.std() or 1.0
    x, y = points_seen, (quality - quality.mean()) / scale
    kernel = (ConstantKernel(1.0) * Matern(np.ones(x.shape[1]), (0.1, 10), nu=2.5)
              + WhiteKernel(0.1, (1e-3, 1.0)))
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", ConvergenceWarning)
        gp = GaussianProcessRegressor(kernel, n_restarts_optimizer=3, random_state=seed).fit(x, y)
    settled = gp.kernel_
    picked = []
    for _ in range(count):
        pool = rng.random((4000, x.shape[1]))
        mean, sd = gp.predict(pool, return_std=True)
        best = gp.predict(x).max()
        gain = (mean - best) / np.maximum(sd, 1e-9)
        value = (mean - best) * norm.cdf(gain) + sd * norm.pdf(gain)
        k = int(np.argmax(value))
        picked.append(pool[k])
        x, y = np.vstack([x, pool[k]]), np.append(y, mean[k])
        gp = GaussianProcessRegressor(settled, optimizer=None).fit(x, y)
    return np.array(picked)


class Fold:
    """One scoring date: the main model trained on windows closed by it, ready to score it."""

    def __init__(self, rows, prices, date, window, clip, device):
        train = rows[ev.training_rows(rows, date, window)]
        test = rows[rows["scoring_date"] == date]
        prep = Prep(train, clip)
        a, b = prep(train), prep(test)
        self.date, self.index, self.device = date, test.index, device
        self.columns = [*PLAIN, *prices.columns]
        self.y = train["label_main"].to_numpy(int)
        self.truth = test["label_main"].to_numpy(int)
        self.dates = train["scoring_date"].reset_index(drop=True)
        self.train = a[PLAIN].join(prices).astype("float32")
        self.test = b[PLAIN].join(prices).astype("float32")
        self.none = (self.test["has_price"] == 0).to_numpy()
        self.plain = sum(
            xgb_booster(PLAIN, XGB_FIXED, s, device).fit(self.train[PLAIN], self.y)
            .predict_proba(self.test[PLAIN])[:, 1] for s in range(5)) / 5

    def fit(self, settings: dict, trees: int, seed: int):
        used = {k: v for k, v in settings.items() if k != "forget"}
        weight = recency_weights(self.dates, self.date, settings["forget"])
        return xgb_booster(self.columns, {**used, "n_estimators": int(trees)}, seed,
                           self.device).fit(self.train, self.y, sample_weight=weight)

    def whole(self, score: np.ndarray) -> np.ndarray:
        """Companies without a price keep the score of the model without prices."""
        return np.where(self.none, self.plain, score)

    def quality(self, settings: dict, trees: list[int]) -> list[float]:
        trees = tree_counts(settings, trees)
        model, x = self.fit(settings, max(trees), 0).get_booster(), DMatrix(self.test)
        return [average_precision_score(
            self.truth, self.whole(model.predict(x, iteration_range=(0, t)))) for t in trees]

    def score(self, settings: dict, trees: int, seeds=5) -> np.ndarray:
        return self.whole(sum(self.fit(settings, trees, s).predict_proba(self.test)[:, 1]
                              for s in range(seeds)) / seeds)


def main() -> None:
    cfg = load_config()["models"]
    opt, seed = cfg["tuning"], cfg["seed"]
    r = Rolling(cfg)
    rows = r.rows[r.rows["at_risk"]]
    prices = price_inputs(rows)
    every = list(rows["scoring_date"].drop_duplicates().sort_values())
    validation = [d for d in eligible(every, r.dates[-1], r.window)
                  if ev.training_rows(rows, d, r.window).any()]
    needed = sorted({*validation, *r.dates})
    workers = Parallel(n_jobs=opt["jobs"])
    folds = dict(zip(needed, workers(
        delayed(Fold)(rows, prices, d, r.window, tuple(cfg["clip"]), cfg["device"])
        for d in needed), strict=True))

    cube = [encode(FIXED), *qmc.Sobol(len(SPACE), seed=seed).random(opt["first"])[1:]]
    settings, done, trials = [FIXED, *[decode(u) for u in cube[1:]]], set(), []
    alive = list(range(len(settings)))
    columns = ["date", "setting", "trees", "ap", "events"]

    def run(pairs):
        pairs = [p for p in pairs if p not in done]
        found = workers(
            delayed(folds[d].quality)(settings[k], opt["trees"]) for d, k in pairs)
        trials.extend((d, k, t, ap, int(folds[d].truth.sum()))
                      for (d, k), row in zip(pairs, found, strict=True)
                      for t, ap in zip(tree_counts(settings[k], opt["trees"]), row, strict=True))
        done.update(pairs)

    chosen = {}
    for year in sorted({d.year for d in r.dates}):
        start = min(d for d in r.dates if d.year == year)
        dates = eligible(validation, start, r.window)
        if len(dates) < opt["fewest_dates"]:
            chosen[year] = [(0, XGB_FIXED["n_estimators"])]
            continue
        run([(d, k) for d in dates for k in alive])
        frame = pd.DataFrame(trials, columns=columns)
        best = mean_quality(frame, dates).max(axis=1).sort_index()
        new = propose(np.array(cube), best.to_numpy(), opt["per_year"], seed + year)
        alive.extend(range(len(settings), len(settings) + len(new)))
        cube.extend(new)
        settings.extend(decode(u) for u in new)
        run([(d, k) for d in dates for k in alive])
        frame = pd.DataFrame(trials, columns=columns)
        quality = mean_quality(frame, dates).loc[alive]
        order = quality.max(axis=1).sort_values(ascending=False).index
        chosen[year] = [(int(k), int(quality.loc[k].idxmax())) for k in order[:opt["average"]]]
        alive = sorted({0, *order[:opt["carry"]]})  # the fixed settings are the yardstick
        print(f"{year}: {len(dates)} validation dates, {len(settings)} settings, best "
              f"{quality.max().max():+.4f} against fixed", flush=True)

    def score_date(date):
        picks = [folds[date].score(settings[k], t, seeds=3) for k, t in chosen[date.year]]
        return pd.DataFrame({"fixed": folds[date].score(FIXED, XGB_FIXED["n_estimators"]),
                             "tuned": np.mean(picks, axis=0), "single": picks[0]},
                            index=folds[date].index)

    scores = pd.concat(workers(delayed(score_date)(d) for d in r.dates))
    key = pd.MultiIndex.from_frame(rows.loc[scores.index, ["scoring_date", "cik"]])
    saved = pd.read_parquet(SCORES).set_index(["scoring_date", "cik"])["boosting_prices"]
    scores.insert(0, "current", saved.reindex(key).to_numpy())
    assert scores.notna().all().all()
    pd.concat([rows.loc[scores.index, ["scoring_date", "cik", "label_main"]], scores],
              axis=1).to_parquet(TUNED, index=False)
    frame = frame.merge(pd.DataFrame(settings).rename_axis("setting").reset_index(), on="setting")
    frame.to_parquet(TRIALS, index=False)
    write_report(r, rows, scores, frame, settings, chosen)


def write_report(r, rows, scores, trials, settings, chosen) -> None:
    cfg, opt = r.cfg, r.cfg["tuning"]
    names = {"current": "Current model (scikit-learn, fixed settings)",
             "fixed": "XGBoost, fixed settings",
             "tuned": f"XGBoost, tuned, average of best {opt['average']}",
             "single": "XGBoost, tuned, single best"}
    dates = rows.loc[scores.index, "scoring_date"]
    y = rows.loc[scores.index, "label_main"].astype(int)

    def mean_ap(score):
        x = pd.DataFrame({"y": y, "s": score, "d": dates}).groupby("d")
        ap = x.apply(lambda g: average_precision_score(g["y"], g["s"]))
        return np.average(ap, weights=x["y"].sum())
    caught = r.caught(rows, scores)
    _, _, draws = r.compare(caught, rows, "tuned", "fixed")
    body = []
    for n, label in names.items():
        listed = ev.review_list(rows, scores[n], cfg["capacity"], cfg["seed"])
        p = scores[n].clip(1e-7, 1 - 1e-7)
        loss = -(y * np.log(p) + (1 - y) * np.log(1 - p)).mean()
        low, high = ev.interval(draws[n])
        body.append([label, pct(caught[n].mean()), f"{pct(low)} to {pct(high)}",
                     pct(y[listed].mean()), f"{mean_ap(scores[n]):.3f}",
                     f"{ev.auc_by_date(rows, scores[n], 'label_main'):.3f}", f"{loss:.5f}"])
    early = dates < pd.Timestamp("2019-01-01")
    parts = {"2015-2022": caught, "2015-2018": r.caught(rows, scores[early]),
             "2019-2022": r.caught(rows, scores[~early])}
    diffs = [[label, *[points(*r.compare(c, rows, a, b)[:2]) for c in parts.values()]]
             for label, a, b in [("XGBoost fixed minus current", "fixed", "current"),
                                 ("XGBoost tuned minus XGBoost fixed", "tuned", "fixed"),
                                 ("XGBoost tuned minus current", "tuned", "current"),
                                 ("Single best minus XGBoost fixed", "single", "fixed")]]
    library = r.compare(caught, rows, "fixed", "current")[1][1] >= 0
    better = r.compare(caught, rows, "tuned", "fixed")[1][0] > 0
    verdict = (f"By the rules in the plan, XGBoost **{'takes' if library else 'does not take'}** "
               "over as the library, and tuned settings "
               f"**{'replace' if better else 'do not replace'}** the fixed ones.")
    curve = [[f"{100 * c:g}%", *[pct(v) for v in r.caught(rows, scores, capacity=c).mean()]]
             for c in cfg["capacity_curve"]]
    picks = []
    for year, chosen_now in chosen.items():
        for rank, (k, t) in enumerate(chosen_now, 1):
            s = settings[k]
            half = f"{1 / s['forget']:.1f} years" if s["forget"] > 0.01 else "none"
            picks.append([year, rank, t, *[f"{s[n]:.3g}" for n in SPACE if n != "forget"], half])
    # Which settings matter: how quality moves with each, over all settings tried.
    everything = mean_quality(trials, trials["date"].unique()).max(axis=1)
    tried = pd.DataFrame(settings).loc[everything.index]
    matter = [[n, f"{spearmanr(tried[n], everything).statistic:+.2f}"] for n in SPACE]
    lines = ["# Tuning the main model, 2015-2022", "",
             "Generated by `python -m src.models.tune`. Exploratory; the vault was not read.",
             f"{len(settings)} settings x {len(opt['trees'])} tree counts for XGBoost, proposed by",
             "Bayesian optimisation, judged by average precision on dates before each test year.",
             "Capture was never used to choose.", "",
             *table(["Settings", "Events caught", "95% interval",
                     "Listed rows that led to distress", "Average precision", "AUC", "Log loss"],
                    body),
             *table(["Difference in points (95% interval)", *parts], diffs), verdict, "",
             "## Events caught at other capacities", "",
             *table(["Reviewed per date", *names.values()], curve),
             "## Settings chosen for each test year", "",
             *table(["Year", "Rank", "Trees", *[n for n in SPACE if n != "forget"],
                     "Half-life of old rows"], picks),
             "## Which settings matter", "",
             "Rank correlation of each setting with average precision over all settings tried.",
             "Learning rate is judged at its best tree count.", "",
             *table(["Setting", "Correlation"], matter)]
    REPORT.write_text("\n".join(lines))
    print("\n".join(lines))


if __name__ == "__main__":
    main()
