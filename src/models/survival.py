"""Survival curves by risk band: how distress builds up in the five years after a scoring date.

Merging and going dark are competing exits, so the curves are cumulative incidence
(Aalen-Johansen), not one minus Kaplan-Meier. Follow-up stops where the vault starts. The method was
fixed before the run (ANALYSIS_PLAN.md, 2026-12-22).

Usage: python -m src.models.survival   (after python -m src.models.run)
Output: reports/validation/survival.md, survival_by_band.png, survival_outcomes.png
"""

import matplotlib
import numpy as np
import pandas as pd

from src.ingest.common import ROOT, load_config
from src.models import evaluate as ev
from src.models.data import load
from src.models.errors import SCORES
from src.models.run import pct, table

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

OUT = ROOT / "reports/validation/survival.md"
YEAR = 365
DAYS = 5 * YEAR
DISTRESS, MERGER, DARK = 1, 2, 3
BANDS = {"Bottom 80%": (0.20, 1.01), "80-95%": (0.05, 0.20), "95-98%": (0.02, 0.05),
         "Top 2%": (0.0, 0.02)}
INK, MUTED, GRID = "#191919", "#666666", "#e7e7e7"
SHADES = {"Bottom 80%": "#84b9f3", "80-95%": "#338ced", "95-98%": "#1b64be", "Top 2%": "#0e3d7e"}


def outcomes(rows: pd.DataFrame, stop: pd.Timestamp) -> pd.DataFrame:
    """Days from the scoring date to the first of distress, exit or the cut-off, and which it was
    (0 is censored). As in the label, distress on the exit date counts and later distress does
    not."""
    def days(column):
        return (rows[column] - rows["scoring_date"]).dt.days.astype(float).fillna(np.inf)
    distress, exit_, end = days("first_main_date"), days("exit_date"), days_to(rows, stop)
    kind = np.where(rows["exit_type"] == "merger", MERGER, DARK)
    time = np.minimum(np.minimum(distress, exit_), end)
    cause = np.select([(distress <= exit_) & (distress < end), exit_ < end], [DISTRESS, kind], 0)
    return pd.DataFrame({"time": time.astype(int), "cause": cause}, index=rows.index)


def days_to(rows: pd.DataFrame, stop: pd.Timestamp) -> pd.Series:
    return (stop - rows["scoring_date"]).dt.days.clip(upper=DAYS + 1).astype(float)


def incidence(time: np.ndarray, cause: np.ndarray, weight=None) -> np.ndarray:
    """Cumulative incidence by day. Columns: free of any event, distress, merger, going dark."""
    size = DAYS + 2
    time = np.minimum(time, DAYS + 1)
    count = [np.bincount(time[cause == k], None if weight is None else weight[cause == k], size)
             for k in (DISTRESS, MERGER, DARK)]
    leaving = np.bincount(time, weight, size)
    at_risk = leaving[::-1].cumsum()[::-1]
    rate = np.array(count) / np.maximum(at_risk, 1e-12)
    free = np.cumprod(1 - rate.sum(axis=0))
    before = np.concatenate([[1.0], free[:-1]])
    return np.column_stack([free, *(before * rate).cumsum(axis=1)])[:DAYS + 1]


def bands(rows: pd.DataFrame, score: pd.Series, capacity: float, seed: int) -> pd.Series:
    """The band of each row on its date. The top band is the review list itself."""
    rank = score.rank(ascending=False, method="first")
    share = rank.groupby(rows["scoring_date"]).rank(pct=True)
    band = pd.Series("Bottom 80%", index=rows.index)
    band[share <= 0.20], band[share <= 0.05] = "80-95%", "95-98%"
    band[ev.review_list(rows, score, capacity, seed)] = "Top 2%"
    return band


def intervals(found: pd.DataFrame, cik: pd.Series, draws: int, seed: int) -> np.ndarray:
    """Distress curves from resampling whole companies: draws x days."""
    code, names = pd.factorize(cik)
    rng = np.random.default_rng(seed)
    time, cause = found["time"].to_numpy(), found["cause"].to_numpy()
    return np.array([incidence(time, cause, np.bincount(
        rng.integers(len(names), size=len(names)), minlength=len(names))[code].astype(float))[:, 1]
        for _ in range(draws)])


def yearly(curve: np.ndarray, year: int) -> float:
    """Distress during a year, among those with no event or exit before it."""
    end = year * YEAR
    if year == 1:
        return curve[end, 1]
    start = end - YEAR
    return (curve[end, 1] - curve[start, 1]) / curve[start, 0]


def style(ax, title):
    ax.set_title(title, loc="left", color=INK, fontsize=12, pad=12)
    ax.set_xlim(0, DAYS)
    ax.set_xticks([k * YEAR for k in range(6)], [str(k) for k in range(6)])
    ax.set_xlabel("Years after the scoring date", color=MUTED)
    ax.yaxis.set_major_formatter(lambda v, _: f"{100 * v:.0f}%")
    ax.grid(axis="y", color=GRID, linewidth=0.8)
    ax.tick_params(colors=MUTED, length=0)
    ax.set_axisbelow(True)
    for side, spine in ax.spines.items():
        spine.set_visible(side == "bottom")
        spine.set_color("#c2c2c2")


def draw(curves, spans, listed) -> None:
    x = np.arange(DAYS + 1)
    fig, ax = plt.subplots(figsize=(8, 4.8), layout="constrained")
    style(ax, "Companies on the 2% list fail far more often, mostly in the first two years")
    for name, curve in curves.items():
        ax.fill_between(x, *spans[name], color=SHADES[name], alpha=0.15, linewidth=0)
        ax.plot(x, curve[:, 1], color=SHADES[name], linewidth=2)
        ax.annotate(f"{name}: {pct(curve[-1, 1])}", (DAYS, curve[-1, 1]), xytext=(6, 0),
                    textcoords="offset points", va="center", color=INK, fontsize=9.5)
    ax.set_ylim(0)
    ax.set_ylabel("Share gone bankrupt or in default", color=MUTED)
    fig.savefig(OUT.with_name("survival_by_band.png"), dpi=200)

    fig, ax = plt.subplots(figsize=(8, 4.8), layout="constrained")
    style(ax, "What became of companies on the 2% list")
    parts = [("Bankrupt or in default", listed[:, 1], "#0e3d7e"),
             ("Went dark", listed[:, 3], "#338ced"), ("Merged", listed[:, 2], "#84b9f3"),
             ("Still filing", listed[:, 0], "#efefef")]
    base = np.zeros(DAYS + 1)
    for name, part, color in parts:
        ax.fill_between(x, base, base + part, color=color, edgecolor="white", linewidth=1.5)
        ax.annotate(f"{name}: {pct(part[-1])}", (DAYS, base[-1] + part[-1] / 2), xytext=(6, 0),
                    textcoords="offset points", va="center", color=INK, fontsize=9.5)
        base = base + part
    ax.set_ylim(0, 1)
    ax.set_ylabel("Share of listed company-dates", color=MUTED)
    fig.savefig(OUT.with_name("survival_outcomes.png"), dpi=200)


def main() -> None:
    cfg = load_config()["models"]
    stop = pd.Timestamp(cfg["vault_start"])
    scores = pd.read_parquet(SCORES).drop(columns="label_main")
    rows = load()
    rows = rows[rows["at_risk"]].merge(scores, on=["scoring_date", "cik"])
    assert len(rows) == len(scores)
    found = outcomes(rows, stop)

    # Dates followed for a full year must give the main label's rate exactly.
    full = days_to(rows, stop) >= YEAR
    one = incidence(found["time"][full].to_numpy(), found["cause"][full].to_numpy())
    label_rate = rows.loc[full, "label_main"].mean()
    assert abs(one[YEAR - 1, 1] - label_rate) < 1e-9, (one[YEAR - 1, 1], label_rate)

    def curve(keep):
        return incidence(found["time"][keep].to_numpy(), found["cause"][keep].to_numpy())

    band = bands(rows, rows["xgb_prices"], cfg["capacity"], cfg["seed"])
    curves, draws, spans, body, pace = {}, {}, {}, [], []
    for name in BANDS:
        keep = band == name
        curves[name] = curve(keep)
        draws[name] = intervals(found[keep], rows.loc[keep, "cik"], 1000, cfg["seed"])
        spans[name] = np.percentile(draws[name], [2.5, 97.5], axis=0)
        body.append([name, f"{keep.sum():,}", f"{rows.loc[keep, 'cik'].nunique():,}",
                     *[f"{pct(curves[name][k * YEAR, 1])} ({pct(spans[name][0, k * YEAR])} to "
                       f"{pct(spans[name][1, k * YEAR])})" for k in (1, 2, 3, 5)]])
        pace.append([name, *[pct(yearly(curves[name], k)) for k in range(1, 6)]])
    top = band == "Top 2%"
    listed = curves["Top 2%"]

    first = rows[top].sort_values("scoring_date").drop_duplicates("cik").index
    others = [["Main model", curve(top)], ["Main model, each company once, from its first listing",
                                           incidence(found.loc[first, "time"].to_numpy(),
                                                     found.loc[first, "cause"].to_numpy())]]
    for name, column in (("Red-flag logit", "red_flag"), ("Baseline logit", "baseline")):
        on = ev.review_list(rows, rows[column], cfg["capacity"], cfg["seed"])
        others.append([name, curve(on)])
    ever = listed[-1, 1]
    half = int(np.argmax(listed[:, 1] >= ever / 2))
    naive = 1 - np.prod(1 - np.bincount(found["time"][top & (found["cause"] == DISTRESS)],
                                        minlength=DAYS + 2)[:DAYS + 1]
                        / np.maximum(np.bincount(found["time"][top], minlength=DAYS + 2)[::-1]
                                     .cumsum()[::-1][:DAYS + 1], 1))
    draw(curves, spans, listed)
    lines = ["# Survival curves by risk band, 2015-2022", "",
             "Generated by `python -m src.models.survival`. Descriptive. Follow-up stops on "
             f"{stop:%d %B %Y}, so the vault was not read.",
             "The curves show the share of company-dates that reached a first bankruptcy or",
             "default. Merging and going dark are competing exits.", "",
             "![Distress by risk band](survival_by_band.png)", "",
             *table(["Risk band on the date", "Company-dates", "Companies", "After 1 year",
                     "2 years", "3 years", "5 years"], body),
             "95% intervals resample companies.", "",
             "## When does it happen?", "",
             "Share reaching distress during each year, among those with no event or exit before.",
             "", *table(["Band", *[f"Year {k}" for k in range(1, 6)]], pace),
             f"Half of the five-year distress on the list comes within {half} days.", "",
             "## What became of listed companies", "",
             "![Outcomes of listed companies](survival_outcomes.png)", "",
             *table(["Years after listing", "Bankrupt or in default", "Went dark", "Merged",
                     "Still filing"],
                    [[k, *[pct(listed[k * YEAR, c]) for c in (1, 3, 2, 0)]] for k in range(1, 6)]),
             "## Other lists of the same length", "",
             *table(["List", "1 year", "2 years", "3 years", "5 years"],
                    [[n, *[pct(c[k * YEAR, 1]) for k in (1, 2, 3, 5)]] for n, c in others]),
             "## Notes", "",
             "- A company is counted at every date it is scored, so the bands describe "
             "company-dates, not separate companies.",
             "- Only early scoring dates are followed for five years. Later ones are censored, "
             "which assumes that their risk is alike.",
             f"- One minus Kaplan-Meier would say {pct(naive)} after five years for the list "
             f"instead of {pct(ever)}.",
             f"- Check: on dates followed for a full year the one-year curve equals the label rate "
             f"({pct(label_rate)})."]
    OUT.write_text("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
