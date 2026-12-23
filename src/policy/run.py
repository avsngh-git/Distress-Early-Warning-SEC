"""Module 7: what must a missed failure cost for the reviews to pay off?

The break-even is 1 / (f x p) reviews: p is how often the last reviews on the list find a failure, f
the share of a failure's cost that a review avoids. Method: ANALYSIS_PLAN.md, 2026-12-22. It
reads stored scores and chooses no model, list or capacity.

Usage: python -m src.policy.run   (after make models)
Output: reports/policy/ (policy.md and two charts), data/marts/policy/reasons.parquet
"""

import numpy as np
import pandas as pd

from src.ingest.common import ROOT, load_config
from src.models import evaluate as ev
from src.models.data import add_features, load
from src.models.run import LISTS, SCORES, pct, table
from src.policy import charts, reasons

OUT = ROOT / "reports" / "policy"
REASONS = ROOT / "data" / "marts" / "policy" / "reasons.parquet"
VAULT = SCORES.with_name("vault_scores.parquet")
MODEL = "xgb_prices"
WAYS = {"every": "every review counts", "once": "each failure counts once"}


def stored(path) -> pd.DataFrame:
    """Date, company, label and the main model's score, in the order they were saved."""
    rows = pd.read_parquet(path, columns=["scoring_date", "cik", "label_main", MODEL])
    return rows.rename(columns={MODEL: "score"})


def mark(part: pd.DataFrame, caught_already) -> pd.DataFrame:
    """What each review found. `every`: the company fails within the label window. `once`: this is
    also the first review to catch that failure, and no list in `caught_already` did."""
    part = part.sort_values("scoring_date")
    hit = part["label_main"].astype(bool)
    first = hit & ~part["cik"].isin(caught_already) & ~part["cik"].where(hit).duplicated()
    return part.assign(every=hit.astype(float), once=first.astype(float))


def band(rows: pd.DataFrame, low: float, high: float, seed: int, score="score") -> pd.DataFrame:
    """The reviews ranked between two capacities, and what each one found."""
    long = ev.review_list(rows, rows[score], high, seed)
    short = ev.review_list(rows, rows[score], low, seed) if low else long & False
    return mark(rows[long & ~short], rows.loc[short & rows["label_main"].astype(bool), "cik"])


def precision(part: pd.DataFrame, draws: int, seed: int) -> dict:
    """p for both ways of counting, with a 95% interval from resampling whole companies."""
    by = part.groupby("cik").agg(n=("once", "size"), every=("every", "sum"), once=("once", "sum"))
    weight = np.random.default_rng(seed).multinomial(
        len(by), np.full(len(by), 1 / len(by)), size=draws)
    total = weight @ by["n"].to_numpy()
    return {way: (part[way].mean(), *np.percentile(weight @ by[way].to_numpy() / total,
                                                   [2.5, 97.5])) for way in WAYS}


def break_even(p: float, avoided: float = 1.0) -> float:
    """Reviews that one missed failure must cost for these reviews to pay off."""
    return np.inf if p == 0 else 1 / (avoided * p)


def show(p: tuple, avoided: float = 1.0) -> str:
    """The break-even with its interval. A high p is a low break-even, so the ends swap."""
    mid, high, low = (break_even(x, avoided) for x in p)
    text = [f"{x:.1f}" if x < 100 else f"{x:.0f}" if np.isfinite(x) else "no limit"
            for x in (mid, low, high)]
    return f"{text[0]} ({text[1]} to {text[2]})"


def capture(rows: pd.DataFrame, capacity: float, cfg: dict, score="score") -> tuple:
    """Share of failures caught, with a 95% interval as in module 6."""
    listed = ev.review_list(rows, rows[score], capacity, cfg["seed"])
    hit = rows["label_main"].astype(bool)
    caught = listed[hit].groupby(rows.loc[hit, "cik"]).max().rename("x").to_frame()
    draws = ev.bootstrap(caught, rows["cik"].nunique(), cfg["bootstrap_draws"], cfg["seed"])
    return (caught["x"].mean(), *ev.interval(draws["x"]))


def curve(rows: pd.DataFrame, cfg: dict, edges) -> pd.DataFrame:
    """One line per capacity: events caught, and p for the last reviews and for the whole list."""
    out = []
    for c in cfg["capacity_curve"]:
        last = band(rows, edges[0] * c, edges[1] * c, cfg["seed"])
        whole = band(rows, 0, c, cfg["seed"])
        out.append({"capacity": c, "capture": capture(rows, c, cfg), "reviews": len(whole),
                    "last_reviews": len(last), "failures": int(whole["once"].sum()),
                    "last_failures": int(last["once"].sum()),
                    "last": precision(last, cfg["bootstrap_draws"], cfg["seed"]),
                    "whole": precision(whole, cfg["bootstrap_draws"], cfg["seed"])})
    return pd.DataFrame(out).set_index("capacity")


def curve_table(found: pd.DataFrame, dates: int) -> list[str]:
    return table(
        ["Reviewed per date", "Companies per date", "Failures caught (95% interval)",
         *[f"Last reviews: break-even, {w}" for w in WAYS.values()],
         *[f"Whole list: break-even, {w}" for w in WAYS.values()]],
        [[f"{100 * c:g}%", f"{r['reviews'] / dates:.0f}",
          "{} ({} to {})".format(*map(pct, r["capture"])),
          *[show(r[part][w]) for part in ("last", "whole") for w in WAYS]]
         for c, r in found.iterrows()])


def by_group(part: pd.DataFrame, group: pd.Series, cfg: dict) -> list[str]:
    body = []
    for name, rows in part.groupby(group.reindex(part.index)):
        p = precision(rows, cfg["bootstrap_draws"], cfg["seed"])
        body.append([name, len(rows), int(rows["every"].sum()), int(rows["once"].sum()),
                     *[show(p[w]) for w in WAYS]])
    return table(["Group", "Last reviews", "Company fails within 12 months",
                  "Failures first caught here", *[f"Break-even, {w}" for w in WAYS.values()]], body)


def warning_time(rows: pd.DataFrame, cfg: dict) -> list[str]:
    body = []
    for c in cfg["capacity_curve"]:
        listed = ev.review_list(rows, rows["score"], c, cfg["seed"])
        days = ev.events(rows, listed, "label_main")["warning"].dropna()
        body.append([f"{100 * c:g}%", len(days), f"{days.median():.0f}",
                     f"{days.quantile(.25):.0f}", pct((days >= 180).mean())])
    return table(["Reviewed per date", "Failures caught", "Median days", "A quarter had less than",
                  "At least 180 days"], body)


def two_policies(rows: pd.DataFrame, cfg: dict) -> list[str]:
    """Rank by risk, or by risk times total liabilities (without liabilities, last)."""
    base = cfg["capacity"]
    rows = rows.assign(exposure=rows["score"] * rows["liabilities"].clip(lower=0).fillna(0))
    owed = rows[rows["label_main"].astype(bool)].groupby("cik")["liabilities"].max().fillna(0)
    body = []
    for name, score in (("Risk (the main list)", "score"),
                        ("Risk x total liabilities", "exposure")):
        on = band(rows, 0, base, cfg["seed"], score)
        got = owed[owed.index.isin(on.loc[on["once"] == 1, "cik"])]
        body.append([name, len(on),
                     "{} ({} to {})".format(*map(pct, capture(rows, base, cfg, score))),
                     pct(on["every"].mean()), pct(got.sum() / owed.sum()),
                     f"${on['liabilities'].median() / 1e6:,.0f}m"])
    return table(["Rank by", "Reviews", "Failures caught (95% interval)",
                  "Listed rows that led to distress",
                  "Share of failed companies' liabilities caught",
                  "Median liabilities of a listed company"], body)


def main() -> None:
    full = load_config()
    cfg, edges, avoided = full["models"], full["policy"]["band"], full["policy"]["avoided"]
    loss = full["policy"]["loss_given_failure"]
    base, draws, seed = cfg["capacity"], cfg["bootstrap_draws"], cfg["seed"]
    old, new = stored(SCORES), stored(VAULT)
    found, later = curve(old, cfg, edges), curve(new, cfg, edges)

    # Panel columns, before the vault only.
    panel = add_features(load())
    panel = panel[panel["at_risk"]]
    rows = old.merge(panel.drop(columns="label_main"), on=["scoring_date", "cik"], how="left",
                     validate="one_to_one")
    assert rows["name"].notna().all() and (rows["cik"].to_numpy() == old["cik"].to_numpy()).all()

    last = band(rows, edges[0] * base, edges[1] * base, seed)
    lists = pd.read_parquet(LISTS).merge(old, on=["scoring_date", "cik"])
    main_list = lists["main_list"]
    extra = mark(lists[lists["small_list"] & ~main_list],
                 lists.loc[main_list & lists["label_main"].astype(bool), "cik"])
    p_extra = precision(extra, draws, seed)

    why = reasons.build(panel, rows, cfg, full["labels"]["window_days"])
    REASONS.parent.mkdir(parents=True, exist_ok=True)
    why.to_parquet(REASONS, index=False)

    OUT.mkdir(parents=True, exist_ok=True)
    charts.draw(found, OUT, base)
    a, b = found.loc[base], later.loc[base]
    lines = [
        "# Review policy: when do the reviews pay off?", "",
        "Generated by `make policy`. Rules: ANALYSIS_PLAN.md, 22 December 2026. It chooses no "
        "model, list or capacity.", "",
        "**How to read a break-even.** If it is 10, the reviews pay off when a missed failure "
        "costs more than 10 reviews. \"Last reviews\" are the companies near the end of the list: "
        f"at 2%, those ranked between {100 * edges[0] * base:g}% and {100 * edges[1] * base:g}%.",
        "",
        "- *Every review counts:* each review of a company that fails within 12 months is a "
        "success, also when it was reviewed before.",
        "- *Each failure counts once:* only the first review that catches a failure counts.", "",
        "## The 2% list", "",
        *table(["Break-even in reviews (95% interval)", "2015-2022", "2023-2024"], [
            [f"{label}, {WAYS[w]}", show(a[part][w]), show(b[part][w])]
            for part, label in (("last", "Last reviews"), ("whole", "Whole list")) for w in WAYS]),
        f"Behind them, 2015-2022: {a['last_reviews']:,} last reviews found "
        f"{a['last_failures']} failures that a shorter list misses; the whole list used "
        f"{a['reviews']:,} reviews to catch {a['failures']}. 2023-2024: {b['last_reviews']} and "
        f"{b['last_failures']}, {b['reviews']} and {b['failures']}.", "",
        "## If a review avoids only part of the cost", "",
        "Last reviews at 2%, 2015-2022. The shares are examples, not estimates.", "",
        *table(["Share of the cost avoided", *[w.capitalize() for w in WAYS.values()]],
               [[f"{100 * f:g}%", *[show(a["last"][w], f) for w in WAYS]] for f in avoided]),
        "## As a loan size", "",
        f"If a lender loses {pct(loss)} of a loan when the borrower fails (Altman, Haldeman and "
        "Narayanan 1977, quoted in Weiss 1996), the last reviews at 2% pay off for loans above "
        f"this many times the cost of a review, 2015-2022: {show(a['last']['every'], loss)} if "
        f"every review counts, {show(a['last']['once'], loss)} if each failure counts once.", "",
        "## Other capacities, 2015-2022", "", "![Failures caught](capture_curve.png)", "",
        "![Break-even](break_even.png)", "", *curve_table(found, old["scoring_date"].nunique()),
        "## Other capacities, 2023-2024", "",
        "From the scores stored when the vault was opened. Nothing was scored again.", "",
        *curve_table(later, new["scoring_date"].nunique()),
        "## Warning time, 2015-2022", "", *warning_time(rows, cfg),
        "## Is it stable? Last reviews at 2%, 2015-2022", "",
        *by_group(last, rows["scoring_date"].dt.year, cfg),
        *by_group(last, rows["ff12_name"].fillna("Other"), cfg),
        "## The extra list for companies under $10m of assets, 2015-2022", "",
        f"{len(extra):,} extra reviews caught {int(extra['once'].sum())} failures that the main "
        f"list misses. Break-even: {show(p_extra['every'])} if every review counts, "
        f"{show(p_extra['once'])} if each failure counts once.", "",
        "## A second policy: risk times total liabilities, 2015-2022", "",
        "Same number of reviews. Liabilities are a stand-in for what creditors could lose.", "",
        *two_policies(rows, cfg), *reasons.report(why)]
    (OUT / "policy.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
