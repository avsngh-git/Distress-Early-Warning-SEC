"""Rolling tests and the capture rate.

Capture rate: of the companies with a first distress event, the share that were on the review
list on some scoring date in the 12 months before it. The list is the riskiest 2% of the at-risk
set on each date. A company has one first event, so events and companies are the same thing here.
"""

import numpy as np
import pandas as pd
from joblib import Parallel, delayed
from sklearn.metrics import roc_auc_score

from src.models.data import Prep


def training_rows(rows: pd.DataFrame, test_date, window_days: int) -> pd.Series:
    """Rows whose whole label window had closed by the test date."""
    return rows["scoring_date"] + pd.Timedelta(days=window_days) <= test_date


def rolling_scores(rows, models, test_dates, label, window_days, clip=(0.01, 0.99), jobs=6,
                   train_mask=training_rows) -> pd.DataFrame:
    """Refit every model at every test date. Returns one column of scores per model."""
    def one_date(date):
        train = rows[train_mask(rows, date, window_days)]
        test = rows[rows["scoring_date"] == date]
        prep = Prep(train, clip)
        train_x, test_x = prep(train), prep(test)
        y = train[label].to_numpy().astype(int)
        return pd.DataFrame({name: np.asarray(model(train_x, test_x, y), dtype=float)
                             for name, model in models.items()}, index=test.index)
    return pd.concat(Parallel(n_jobs=jobs)(delayed(one_date)(d) for d in test_dates))


def review_list(rows: pd.DataFrame, score: pd.Series, capacity: float, seed=0) -> pd.Series:
    """True for the riskiest `capacity` share on each date, rounded down. Ties are random."""
    tie = np.random.default_rng(seed).random(len(score))
    order = pd.DataFrame({"date": rows.loc[score.index, "scoring_date"], "score": -score,
                          "tie": tie}, index=score.index).sort_values(["date", "score", "tie"])
    by_date = order.groupby("date")
    rank = by_date.cumcount()
    size = np.floor(by_date["score"].transform("size") * capacity)
    return (rank < size).reindex(score.index)


def small_list(rows: pd.DataFrame, score: pd.Series, assets: float, capacity: float,
               seed=0) -> pd.Series:
    """True for the riskiest `capacity` share of companies with assets below `assets`."""
    small = rows.loc[score.index, "assets"] < assets
    own = review_list(rows, score[small], capacity, seed)
    return own.reindex(score.index, fill_value=False)


def events(rows: pd.DataFrame, listed: pd.Series, label: str) -> pd.DataFrame:
    """One row per distressed company: was it caught, and how long before the event?"""
    hit = rows.loc[listed.index]
    hit = hit[hit[label]]
    on = listed.loc[hit.index]
    date = "first_second_date" if label == "label_second" else "first_main_date"
    warning = (hit[date] - hit["scoring_date"]).dt.days.where(on)
    frame = pd.DataFrame({"cik": hit["cik"], "caught": on, "warning": warning})
    return frame.groupby("cik").agg(caught=("caught", "max"), warning=("warning", "max"))


def bootstrap(caught: pd.DataFrame, companies: int, draws: int, seed: int) -> pd.DataFrame:
    """Capture per model in each draw of whole companies; the same draws for every column.
    Lists stay as they were, so this is uncertainty about companies, not about refitting."""
    rng = np.random.default_rng(seed)
    n = len(caught)
    chance = np.append(np.full(n, 1 / companies), 1 - n / companies)
    weight = rng.multinomial(companies, chance, size=draws)[:, :n]
    return pd.DataFrame(weight @ caught.to_numpy(dtype=float) / weight.sum(axis=1)[:, None],
                        columns=caught.columns)


def interval(draws: pd.Series) -> tuple[float, float]:
    return tuple(np.percentile(draws, [2.5, 97.5]))


def auc_by_date(rows: pd.DataFrame, score: pd.Series, label: str) -> float:
    """Mean over scoring dates of the area under the ROC curve."""
    frame = pd.DataFrame({"date": rows.loc[score.index, "scoring_date"],
                          "y": rows.loc[score.index, label], "s": score})
    return float(np.mean([roc_auc_score(g["y"], g["s"]) for _, g in frame.groupby("date")
                          if g["y"].nunique() == 2]))


def psi(reference: np.ndarray, current: np.ndarray, bins=10) -> float:
    """Population stability index over the reference's deciles."""
    edges = np.unique(np.quantile(reference, np.linspace(0, 1, bins + 1)))[1:-1]
    share = [np.bincount(np.searchsorted(edges, v, side="right"), minlength=len(edges) + 1)
             / len(v) + 1e-6 for v in (reference, current)]
    return float(np.sum((share[1] - share[0]) * np.log(share[1] / share[0])))
