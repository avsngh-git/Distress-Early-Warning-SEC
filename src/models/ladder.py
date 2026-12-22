"""The model ladder: single rules, Altman and Ohlson, the two logits and gradient boosting.

Every model is a function (train, test, y) -> risk score, higher meaning riskier. `train` and
`test` have been through Prep, fitted on the training rows only.
"""

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from xgboost import XGBClassifier

from src.models.data import ALTMAN, BASELINE, OHLSON, RATIOS, RED_FLAGS

SLOPES = ["tl_ta", "ni_ta", "wc_ta"]


def logit() -> LogisticRegression:
    """A logit on standardised inputs. The default ridge penalty only keeps it stable."""
    return make_pipeline(StandardScaler(), LogisticRegression(alpha=1.0, max_iter=2000))


def fit_logit(columns):
    def score(train, test, y):
        return logit().fit(train[columns], y).predict_proba(test[columns])[:, 1]
    return score


def altman_published(train, test, y):
    """Z'' (Altman 1995, book equity). Low Z is risky, so the sign is flipped."""
    return -(6.56 * test["wc_ta"] + 3.26 * test["re_ta"] + 6.72 * test["ebit_ta"]
             + 1.05 * test["be_tl"]).to_numpy()


def ohlson_published(train, test, y):
    """Ohlson 1980, model 1. Size has no price index: a shift shared by every company."""
    t = test
    return (-1.32 - 0.407 * t["log_assets"] + 6.03 * t["tl_ta"] - 1.43 * t["wc_ta"]
            + 0.0757 * t["cl_ca"] - 1.72 * t["oeneg"] - 2.37 * t["ni_ta"] - 1.83 * t["fu_tl"]
            + 0.285 * t["intwo"] - 0.521 * t["chin"]).to_numpy()


# Conservative values fixed before any result was seen. src/models/tune.py searches around them.
FIXED = {"learning_rate": 0.05, "max_iter": 200, "max_depth": 3, "min_samples_leaf": 200,
         "l2_regularization": 10, "max_features": 0.5}


def risk_directions(columns, also=()) -> list[int]:
    """Risk may only rise with leverage, staleness and red flags, and only fall with profit,
    liquidity and retained earnings. `also` names further inputs that can only raise it."""
    sign = {"tl_ta": 1, "ni_ta": -1, "wc_ta": -1, "re_ta": -1, "ebit_ta": -1,
            "days_since_last_filing": 1, **dict.fromkeys([*RED_FLAGS, *also], 1)}
    return [sign.get(c, 0) for c in columns]


def booster(columns, settings, seed) -> HistGradientBoostingClassifier:
    return HistGradientBoostingClassifier(
        **settings, early_stopping=False, random_state=seed,
        monotonic_cst=risk_directions(columns))


# The same choices for XGBoost. A child weight of 3 is about 200 rows at a 1.5% event rate.
XGB_FIXED = {"learning_rate": 0.05, "n_estimators": 200, "max_depth": 3, "min_child_weight": 3,
             "reg_lambda": 10, "colsample_bynode": 0.5, "subsample": 1.0}


def xgb_booster(columns, settings, seed, device="cpu", also=()) -> XGBClassifier:
    return XGBClassifier(**settings, tree_method="hist", device=device, n_jobs=2,
                         random_state=seed,
                         monotone_constraints=tuple(risk_directions(columns, also)))


def boosting(columns, seeds=5, settings=None):
    """Gradient boosting averaged over seeds, with the fixed settings unless others are given."""
    def score(train, test, y):
        total = np.zeros(len(test))
        for seed in range(seeds):
            model = booster(columns, settings or FIXED, seed).fit(train[columns], y)
            total += model.predict_proba(test[columns])[:, 1]
        return total / seeds
    return score


def with_inputs(extra: pd.DataFrame, seeds=5):
    """Gradient boosting at its fixed settings with extra inputs, joined on the row index.
    Missing values stay missing: the trees handle them."""
    columns = [*BASELINE, *RED_FLAGS]

    def score(train, test, y):
        return boosting([*columns, *extra.columns], seeds)(train.join(extra), test.join(extra), y)
    return score


def with_prices(prices: pd.DataFrame, more: pd.DataFrame | None = None):
    """Price inputs where there is a price, else the model without them (scikit-learn)."""
    if more is None:
        full, plain = with_inputs(prices), boosting([*BASELINE, *RED_FLAGS])
    else:  # `more` goes to every company
        full, plain = with_inputs(pd.concat([prices, more], axis=1)), with_inputs(more)

    def score(train, test, y):
        none = prices["has_price"].reindex(test.index).to_numpy() == 0
        return np.where(none, plain(train, test, y), full(train, test, y))
    return score


def xgb_with_prices(prices: pd.DataFrame, seeds=5, device="cpu", more=None, raises=()):
    """The main model since 22 December 2026: `with_prices` built on XGBoost. `more` holds extra
    inputs for every company; those named in `raises` can only raise the risk."""
    own = plain = [*BASELINE, *RED_FLAGS]
    if more is not None:
        prices, plain = prices.join(more), [*plain, *more.columns]

    def average(columns, train, test, y):
        return sum(xgb_booster(columns, XGB_FIXED, seed, device, raises).fit(train[columns], y)
                   .predict_proba(test[columns])[:, 1] for seed in range(seeds)) / seeds

    def score(train, test, y):
        train = train[own].join(prices).astype("float32")
        test = test[own].join(prices).astype("float32")
        return np.where(test["has_price"] == 0, average(plain, train, test, y),
                        average([*own, *prices.columns], train, test, y))
    return score


def with_industry_slopes(rows: pd.DataFrame) -> pd.DataFrame:
    extra = {f"{r}_x_{g}": rows[r] * rows[g]
             for r in SLOPES for g in rows.columns if g.startswith("ff12_")}
    return pd.concat([rows, pd.DataFrame(extra, index=rows.index)], axis=1)


def fit_logit_slopes(columns):
    def score(train, test, y):
        train, test = with_industry_slopes(train), with_industry_slopes(test)
        used = [*columns, *[c for c in train.columns if "_x_" in c]]
        return logit().fit(train[used], y).predict_proba(test[used])[:, 1]
    return score


MODELS = {
    "prior_rate": lambda train, test, y: np.full(len(test), y.mean()),
    "rule_going_concern": lambda train, test, y: test["going_concern"].to_numpy(),
    "rule_leverage": lambda train, test, y: test["tl_ta"].to_numpy(),
    "rule_losses": lambda train, test, y: -test["ni_ta"].to_numpy(),
    "altman_published": altman_published,
    "altman_refit": fit_logit([*ALTMAN, "log_assets"]),
    "ohlson_published": ohlson_published,
    "ohlson_refit": fit_logit(OHLSON),
    "baseline": fit_logit(BASELINE),
    "red_flag": fit_logit([*BASELINE, *RED_FLAGS]),
    "boosting": boosting([*BASELINE, *RED_FLAGS]),
}
NAMES = {
    "prior_rate": "Prior event rate (a random list)",
    "rule_going_concern": "Rule: going-concern opinion",
    "rule_leverage": "Rule: highest liabilities / assets",
    "rule_losses": "Rule: largest losses / assets",
    "altman_published": "Altman Z'', published",
    "altman_refit": "Altman Z'', refitted with size",
    "ohlson_published": "Ohlson O, published",
    "ohlson_refit": "Ohlson O, refitted",
    "baseline": "Baseline logit",
    "red_flag": "Red-flag logit",
    "boosting": "Gradient boosting",
    "boosting_prices": "Gradient boosting with prices",
    "xgb_prices": "XGBoost with prices",
}


def clustered_errors(train: pd.DataFrame, y: np.ndarray, cik: np.ndarray, columns) -> pd.DataFrame:
    """Logit coefficients per standard deviation, with standard errors clustered by company."""
    model = logit().fit(train[columns], y)
    x = np.column_stack([np.ones(len(train)), model[0].transform(train[columns])])
    p = model.predict_proba(train[columns])[:, 1]
    ridge = np.eye(x.shape[1])
    ridge[0, 0] = 0
    bread = np.linalg.pinv((x * (p * (1 - p))[:, None]).T @ x + ridge)
    scores = pd.DataFrame(x * (y - p)[:, None]).groupby(np.asarray(cik)).sum().to_numpy()
    groups = len(scores)
    cov = bread @ (scores.T @ scores) @ bread * groups / (groups - 1)
    se = np.sqrt(np.diag(cov))[1:]
    beta, sd = model[1].coef_[0], model[0].scale_
    return pd.DataFrame({"feature": columns, "per_sd": beta, "se": se, "z": beta / se,
                         "odds_ratio_per_unit": np.exp(beta / sd)})


__all__ = ["MODELS", "NAMES", "RATIOS", "clustered_errors", "fit_logit", "fit_logit_slopes"]
