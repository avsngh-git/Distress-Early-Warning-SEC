"""Exploratory: should a company that was just reviewed rest, so another one gets its place?

The scores and the number of reviews on each date stay the same. Only 2015-2022 is used. The
comparison was written before the run (ANALYSIS_PLAN.md, 2026-12-23).
Usage: python -m src.policy.rest   (after make models)   Output: reports/policy/rest.md
"""

import numpy as np
import pandas as pd

from src.ingest.common import load_config
from src.models import evaluate as ev
from src.models.data import load
from src.models.run import SCORES, pct, points, table
from src.policy.run import OUT, stored

DAYS_FRESH = 180


def rested_list(rows: pd.DataFrame, capacity: float, skip: int, seed: int,
                jump: float | None = None) -> pd.Series:
    """The riskiest companies on each date, leaving out those reviewed on the last `skip` dates.

    With `jump`, a resting company returns early if its risk is at least that many times the risk at
    its last review. The number of reviews is the main list's.
    """
    tie = np.random.default_rng(seed).random(len(rows))
    order = pd.DataFrame({"date": rows["scoring_date"], "cik": rows["cik"], "score": rows["score"],
                          "tie": tie}).sort_values(["date", "score", "tie"],
                                                   ascending=[True, False, True])
    last: dict[int, tuple[int, float]] = {}
    chosen = []
    for number, (_, today) in enumerate(order.groupby("date")):
        places = int(np.floor(len(today) * capacity))
        for index, cik, score in zip(today.index, today["cik"], today["score"], strict=True):
            if places == 0:
                break
            when, before = last.get(cik, (-np.inf, 0.0))
            resting = number - when <= skip
            if resting and not (jump and score >= jump * before):
                continue
            last[cik] = (number, score)
            chosen.append(index)
            places -= 1
    return pd.Series(rows.index.isin(chosen), index=rows.index)


def last_look(rows: pd.DataFrame, listed: pd.Series) -> pd.Series:
    """Days from the last review to the failure, for each failure caught."""
    hit = rows[listed & rows["label_main"]]
    return (hit["first_main_date"] - hit["scoring_date"]).dt.days.groupby(hit["cik"]).min()


def stretches(rows: pd.DataFrame, dates: int, cfg: dict, after: int | None = None) -> pd.DataFrame:
    """The comparison on every run of `dates` scoring dates in a row, as a later test would see it:
    both lists start without earlier reviews. With `after`, only failures up to that many days
    after the last date are known."""
    days = sorted(rows["scoring_date"].unique())
    out = []
    for i in range(len(days) - dates + 1):
        use = days[i:i + dates]
        seen = rows[rows["scoring_date"].isin(use)].reset_index(drop=True)
        if after is not None:
            known = seen["first_main_date"] <= use[-1] + pd.Timedelta(days=after)
            seen["label_main"] &= known
        both = {"old": ev.review_list(seen, seen["score"], cfg["capacity"], cfg["seed"]),
                "new": rested_list(seen, cfg["capacity"], 1, cfg["seed"])}
        c = pd.DataFrame({k: ev.events(seen, x, "label_main")["caught"].astype(float)
                          for k, x in both.items()})
        d = ev.bootstrap(c, seen["cik"].nunique(), cfg["bootstrap_draws"], cfg["seed"])
        low, high = ev.interval(d["new"] - d["old"])
        out.append({"start": use[0], "failures": len(c), "low": low, "high": high,
                    "difference": c["new"].mean() - c["old"].mean()})
    return pd.DataFrame(out)


def main() -> None:
    full = load_config()
    cfg, policy = full["models"], full["policy"]
    base, seed, jump = cfg["capacity"], cfg["seed"], policy["jump"]
    dates = load()[["scoring_date", "cik", "first_main_date"]]
    rows = stored(SCORES).merge(dates, on=["scoring_date", "cik"], how="left",
                                validate="one_to_one")
    rows["label_main"] = rows["label_main"].astype(bool)
    main_list = ev.review_list(rows, rows["score"], base, seed)
    assert (rested_list(rows, base, 0, seed) == main_list).all()

    once = "**Rest for three dates (once a year)**"
    variants = {"Main list, no rest": (0, None), "Rest for one date": (1, None),
                "Rest for two dates": (2, None), once: (3, None),
                f"Rest for three dates, unless the risk grew {jump:g} times": (3, jump)}
    lists = {name: rested_list(rows, base, skip, seed, j) for name, (skip, j) in variants.items()}
    caught = pd.DataFrame({n: ev.events(rows, x, "label_main")["caught"]
                           for n, x in lists.items()})
    draws = ev.bootstrap(caught, rows["cik"].nunique(), cfg["bootstrap_draws"], seed)
    first = next(iter(variants))
    body, looks = [], []
    for name, listed in lists.items():
        diff = caught[name].mean() - caught[first].mean()
        found = int(caught[name].sum())
        body.append([name, int(listed.sum()), f"{rows.loc[listed, 'cik'].nunique():,}", found,
                     pct(caught[name].mean()), "" if name == first else
                     points(diff, ev.interval(draws[name] - draws[first])),
                     f"{listed.sum() / found:.1f}"])
        early = ev.events(rows, listed, "label_main")["warning"].dropna()
        late = last_look(rows, listed)
        looks.append([name, f"{early.median():.0f}", f"{late.median():.0f}",
                      int((late <= DAYS_FRESH).sum())])

    sizes = []
    for c in policy["rest_capacities"]:
        row = [f"{100 * c:g}%"]
        for skip in (0, 3):
            listed = rested_list(rows, c, skip, seed)
            row.append(pct(ev.events(rows, listed, "label_main")["caught"].mean()))
        sizes.append(row)
    halves = []
    for name, keep in (("2015-2018", rows["scoring_date"] < "2019-01-01"),
                       ("2019-2022", rows["scoring_date"] >= "2019-01-01")):
        part = pd.DataFrame({n: ev.events(rows, lists[n][keep], "label_main")["caught"]
                             for n in (first, once)})
        d = ev.bootstrap(part, rows.loc[keep, "cik"].nunique(), cfg["bootstrap_draws"], seed)
        halves.append([name, len(part), pct(part[first].mean()), pct(part[once].mean()),
                       points(part[once].mean() - part[first].mean(),
                              ev.interval(d[once] - d[first]))])

    power = []
    for name, n, after in (("3 dates, windows closed (2025)", 3, None),
                           ("7 dates, failures known to 40 days after (2025-2026)", 7, 40)):
        s = stretches(rows, n, cfg, after)
        power.append([name, len(s), f"{s['failures'].median():.0f}",
                      f"{100 * s['difference'].mean():+.1f}",
                      f"{100 * s['difference'].min():+.1f} to {100 * s['difference'].max():+.1f}",
                      pct((s["difference"] > 0).mean()), pct((s["low"] > 0).mean())])

    lines = ["# Should a reviewed company rest? 2015-2022", "",
             "Generated by `python -m src.policy.rest`. Exploratory: scores and reviews per date "
             "are unchanged, only repeat reviews give way to the next companies. 2023-2024 was not "
             "read.", "",
             *table(["Policy", "Reviews", "Companies reviewed", "Failures caught", "Share caught",
                     "Against the main list, points (95% interval)", "Reviews per failure"], body),
             "## What is given up", "",
             "A rested company is not looked at again closer to its failure.", "",
             *table(["Policy", "First review, median days before",
                     "Last review, median days before",
                     f"Failures reviewed in the last {DAYS_FRESH} days"], looks),
             "## The two halves", "",
             *table(["Scoring dates", "Failures", "No rest", "Once a year",
                     "Difference in points (95% interval)"], halves),
             "## Other capacities", "",
             *table(["Reviewed per date", "Caught, no rest", "Caught, once a year"], sizes),
             "## Could later dates confirm resting for one date?", "",
             "Every run of dates in 2015-2022, treated as if it were the later test, "
             "with no reviews before it. Runs overlap.",
             "", *table(["Test", "Runs", "Median failures", "Mean gain, points", "Range, points",
                         "Runs with more failures caught", "Runs with an interval above zero"],
                        power)]
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "rest.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
