"""Module 6: rolling 2015-2022 tests of the model ladder. The vault is never read.

Usage: python -m src.models.run   (after make panel, make labels and make prices)
Output: data/marts/models/{rolling_scores,review_lists}.parquet, reports/validation/rolling_tests.md
"""

import numpy as np
import pandas as pd

from src.ingest.common import ROOT, load_config
from src.models import evaluate as ev
from src.models.data import BASELINE, OHLSON, RED_FLAGS, Prep, add_features, load
from src.models.ladder import (
    MODELS,
    NAMES,
    boosting,
    clustered_errors,
    fit_logit,
    fit_logit_slopes,
    with_prices,
    xgb_with_prices,
)
from src.prices.features import price_inputs

SCORES = ROOT / "data" / "marts" / "models" / "rolling_scores.parquet"
LISTS = SCORES.with_name("review_lists.parquet")
REPORT = ROOT / "reports" / "validation" / "rolling_tests.md"
PAIR = {"baseline": MODELS["baseline"], "red_flag": MODELS["red_flag"]}


def pct(x) -> str:
    return "n/a" if pd.isna(x) else f"{100 * x:.1f}%"


def points(difference, span) -> str:
    return f"{100 * difference:+.1f} ({100 * span[0]:+.1f} to {100 * span[1]:+.1f})"


def table(header, rows) -> list[str]:
    return ["| " + " | ".join(header) + " |", "|" + "---|" * len(header),
            *["| " + " | ".join(str(c) for c in row) + " |" for row in rows], ""]


class Rolling:
    def __init__(self, cfg):
        self.cfg = cfg
        self.window = load_config()["labels"]["window_days"]
        first, last = pd.Timestamp(cfg["test_first"]), pd.Timestamp(cfg["test_last"])
        self.rows = add_features(load())
        dates = self.rows["scoring_date"].drop_duplicates()
        self.dates = list(dates[(dates >= first) & (dates <= last)])

    def score(self, rows, models, label="label_main", **options):
        return ev.rolling_scores(rows, models, self.dates, label, self.window,
                                 tuple(self.cfg["clip"]), **options)

    def caught(self, rows, scores, label="label_main", capacity=None, keep=None):
        """One row per event, one column per model: was it on the list?"""
        out = {}
        for name in scores:
            listed = ev.review_list(rows, scores[name], capacity or self.cfg["capacity"],
                                    self.cfg["seed"])
            if keep is not None:  # the list is unchanged; only these rows count
                listed = listed[keep.reindex(listed.index)]
            out[name] = ev.events(rows, listed, label)["caught"]
        return pd.DataFrame(out)

    def compare(self, caught, rows, new="red_flag", old="baseline"):
        companies = rows.loc[rows["scoring_date"].isin(self.dates), "cik"].nunique()
        draws = ev.bootstrap(caught, companies, self.cfg["bootstrap_draws"], self.cfg["seed"])
        return (caught[new].mean() - caught[old].mean(),
                ev.interval(draws[new] - draws[old]), draws)


def leak_masks():
    return {"Honest: windows closed, past only": ev.training_rows,
            "Leak 1: training windows not closed yet":
                lambda rows, date, _: rows["scoring_date"] < date}


def random_split_scores(r: Rolling, main, folds=5):
    """Leak 2: ordinary cross-validation, so a company's neighbouring dates are in training."""
    fold = np.random.default_rng(r.cfg["seed"]).integers(folds, size=len(main))
    parts = []
    for k in range(folds):
        train, test = main[fold != k], main[fold == k]
        prep = Prep(train, tuple(r.cfg["clip"]))
        train_x, test_x = prep(train), prep(test)
        y = train["label_main"].to_numpy().astype(int)
        parts.append(pd.DataFrame({n: m(train_x, test_x, y) for n, m in
                                   {**PAIR, "boosting": MODELS["boosting"]}.items()},
                                  index=test.index))
    scores = pd.concat(parts).sort_index()
    return scores[main["scoring_date"].isin(r.dates)]


def main() -> None:
    cfg = load_config()["models"]
    r = Rolling(cfg)
    rows = r.rows[r.rows["at_risk"]]
    tested = rows[rows["scoring_date"].isin(r.dates)]
    lines = []

    # The ladder.
    prices = price_inputs(rows)
    models = {**MODELS, "boosting_prices": with_prices(prices),
              "xgb_prices": xgb_with_prices(prices, device=cfg["device"])}
    scores = r.score(rows, models)
    SCORES.parent.mkdir(parents=True, exist_ok=True)
    pd.concat([rows.loc[scores.index, ["scoring_date", "cik", "label_main"]], scores],
              axis=1).to_parquet(SCORES, index=False)
    caught = r.caught(rows, scores)
    _, _, draws = r.compare(caught, rows)
    ladder = []
    for name in models:
        listed = ev.review_list(rows, scores[name], cfg["capacity"], cfg["seed"])
        warning = ev.events(rows, listed, "label_main")["warning"].median()
        low, high = ev.interval(draws[name])
        ladder.append([NAMES[name], pct(caught[name].mean()), f"{pct(low)} to {pct(high)}",
                       pct(rows.loc[listed[listed].index, "label_main"].mean()),
                       f"{warning:.0f}",
                       f"{ev.auc_by_date(rows, scores[name], 'label_main'):.3f}"])
    lines += ["## The ladder", ""] + table(
        ["Model", "Events caught", "95% interval", "Listed rows that led to distress",
         "Median warning, days", "AUC, mean over dates"], ladder)

    # The extra list for very small companies. The main list above does not change.
    main_model = scores["xgb_prices"]
    listed = ev.review_list(rows, main_model, cfg["capacity"], cfg["seed"])
    extra_list = ev.small_list(rows, main_model, cfg["small_assets"], cfg["small_capacity"],
                               cfg["seed"])
    pd.concat([rows.loc[main_model.index, ["scoring_date", "cik"]], listed.rename("main_list"),
               extra_list.rename("small_list")], axis=1).to_parquet(LISTS, index=False)
    small = (rows["assets"] < cfg["small_assets"]).reindex(main_model.index)
    limit = f"${cfg['small_assets'] / 1e6:.0f}m"
    both = {"Main list": listed, f"Extra list, under {limit} of assets": extra_list,
            "Both lists": listed | extra_list}
    lines += [f"## Extra list: companies under {limit} of assets", "",
              "The main model rarely ranks very small companies high enough for the main list, so "
              f"the riskiest {pct(cfg['small_capacity'])} of them on each date are listed apart. "
              "Main results are for the main list only. Added on 22 December 2026 after the "
              "results had been seen (ANALYSIS_PLAN.md); see `small_list.md`.", ""]
    lines += table(
        ["List", "Companies per date", "All events caught", f"Events under {limit} caught",
         "Listed rows that led to distress"],
        [[name, f"{x.sum() / len(r.dates):.0f}",
          pct(ev.events(rows, x, "label_main")["caught"].mean()),
          pct(ev.events(rows, x[small], "label_main")["caught"].mean()),
          pct(rows.loc[x[x].index, "label_main"].mean())] for name, x in both.items()])

    pairs = []
    for new, old in [("baseline", "altman_refit"), ("baseline", "ohlson_refit"),
                     ("red_flag", "altman_refit"), ("red_flag", "ohlson_refit"),
                     ("red_flag", "baseline"), ("boosting", "red_flag"),
                     ("boosting_prices", "boosting"), ("xgb_prices", "boosting"),
                     ("xgb_prices", "boosting_prices")]:
        diff, span, _ = r.compare(caught, rows, new, old)
        pairs.append([f"{NAMES[new]} minus {NAMES[old]}", points(diff, span)])
    lines += ["## Differences in events caught, in percentage points", ""]
    lines += table(["Comparison", "Difference (95% interval)"], pairs)
    diff, span, _ = r.compare(caught, rows, "boosting", "red_flag")
    deployed = "boosting" if span[0] > 0 else "red_flag"
    lines += [f"**Deployed model under the plan's rule: {NAMES[deployed]}.** Gradient boosting "
              "replaces the red-flag logit only if its whole interval is above zero; it is "
              f"{points(diff, span)}.", "",
              "**Main model since 22 December 2026: XGBoost with prices.** Prices, and XGBoost "
              "in place of scikit-learn, came after these results had been seen, so this choice is "
              "exploratory (ANALYSIS_PLAN.md). The confirmatory test does not use it.", ""]

    # Added after seeing the ladder, so exploratory: do red flags help models that beat a random
    # list without them?
    extra = r.score(rows, {"boosting_plain": boosting(BASELINE),
                           "ohlson_flags": fit_logit([*OHLSON, *RED_FLAGS])})
    both = r.caught(rows, pd.concat([scores, extra], axis=1))
    lines += ["## Exploratory: red flags on top of stronger models", "",
              "Added after the ladder was seen. It chooses nothing.", ""]
    lines += table(["Model", "Without red flags", "With red flags", "Difference (95% interval)"], [
        [name, pct(both[old].mean()), pct(both[new].mean()),
         points(*r.compare(both, rows, new, old)[:2])]
        for name, new, old in [("Ohlson O, refitted", "ohlson_flags", "ohlson_refit"),
                               ("Gradient boosting", "boosting", "boosting_plain")]])

    # Capacity.
    shown = ["ohlson_refit", "baseline", "red_flag", "boosting", "xgb_prices"]
    curve = [[f"{100 * c:g}%", *[pct(v) for v in r.caught(rows, scores[shown], capacity=c).mean()]]
             for c in cfg["capacity_curve"]]
    lines += ["## Events caught at other capacities", ""]
    lines += table(["Reviewed per date", *[NAMES[s] for s in shown]], curve)

    # Names not already flagged, event types, years, sizes and industries.
    free = (rows["going_concern"] == 0) & (rows["equity"] > 0)
    ff = rows["ff12_name"].fillna("Other")
    size = tested.groupby("scoring_date")["log_assets"].rank(pct=True).reindex(rows.index)
    event_type = rows["first_main_type"]
    groups = {"Not already flagged": free,
              "Bankruptcies": event_type.eq("bankruptcy") | ~rows["label_main"],
              "Defaults": event_type.eq("default") | ~rows["label_main"],
              "Smallest third by assets": size <= 1 / 3,
              "Middle third": (size > 1 / 3) & (size <= 2 / 3),
              "Largest third": size > 2 / 3,
              **{f"Industry: {name}": ff == name for name in sorted(ff.unique())}}
    split = []
    for name, keep in groups.items():
        part = r.caught(rows, scores[shown], keep=keep)
        split.append([name, len(part), *[pct(v) for v in part.mean()]])
    lines += ["## By group", "", "The review lists do not change; only events in the group count. "
              "\"Not already flagged\" means no going-concern opinion in the latest 10-K and "
              "positive equity.", ""]
    lines += table(["Group", "Events", *[NAMES[s] for s in shown]], split)

    # By year of scoring date: capture, calibration and drift for the two logits.
    years = []
    in_first = rows.loc[scores.index, "scoring_date"].dt.year == r.dates[0].year
    first_year = scores.loc[in_first, "boosting"].to_numpy()
    for year, index in tested.groupby(tested["scoring_date"].dt.year).groups.items():
        part = r.caught(rows, scores[["baseline", "red_flag", "boosting", "xgb_prices"]],
                        keep=rows["scoring_date"].dt.year == year)
        years.append([year, len(part), pct(part["baseline"].mean()), pct(part["red_flag"].mean()),
                      pct(part["boosting"].mean()), pct(part["xgb_prices"].mean()),
                      pct(rows.loc[index, "label_main"].mean()),
                      pct(scores.loc[index, "boosting"].mean()),
                      f"{ev.psi(first_year, scores.loc[index, 'boosting'].to_numpy()):.3f}"])
    lines += ["## By year of the scoring date", "", "An event can count in two years here. "
              "PSI compares the boosting score with the first test year.", ""]
    lines += table(["Year", "Events", "Baseline", "Red-flag", "Boosting", "With prices",
                    "Actual rate", "Boosting predicted rate", "PSI"], years)

    # Calibration by risk band, for the two candidates.
    for name in ("red_flag", "boosting", "xgb_prices"):
        band = scores[name].groupby(rows.loc[scores.index, "scoring_date"]).rank(pct=True)
        cut = pd.cut(band, [0, .5, .8, .9, .95, .98, 1],
                     labels=["0-50", "50-80", "80-90", "90-95", "95-98", "98-100"])
        calib = pd.DataFrame({"band": cut, "p": scores[name],
                              "y": tested["label_main"]}).groupby("band", observed=True).mean()
        lines += [f"## Calibration: {NAMES[name]}", ""]
        lines += table(["Risk percentile on the date", "Predicted rate", "Actual rate"],
                       [[i, pct(v["p"]), pct(v["y"])] for i, v in calib.iterrows()])

    # What the final fit uses.
    last = r.dates[-1]
    train = rows[ev.training_rows(rows, last, r.window)]
    coefs = clustered_errors(Prep(train, tuple(cfg["clip"]))(train),
                             train["label_main"].to_numpy().astype(int),
                             train["cik"].to_numpy(), [*BASELINE, *RED_FLAGS])
    coefs = pd.concat([coefs[coefs["feature"].isin(RED_FLAGS)],
                       coefs[coefs["feature"].isin(BASELINE[:8])]])
    lines += [f"## Red-flag logit, last rolling fit ({last:%d %B %Y})", "",
              "Red flags first, then the ratios. Standard errors are clustered by company.", ""]
    lines += table(["Feature", "Effect per standard deviation (log-odds)", "Standard error", "z",
                    "Odds ratio when the flag is on"],
                   [[f"`{c.feature}`", f"{c.per_sd:+.3f}", f"{c.se:.3f}", f"{c.z:+.1f}",
                     f"{c.odds_ratio_per_unit:.2f}" if c.feature in RED_FLAGS else ""]
                    for c in coefs.itertuples()])

    # Checks: each refits the baseline and the red-flag logit.
    checks = []

    def check(name, part, label="label_main", models=PAIR, dates=None):
        s = r.score(part, models, label)
        if dates is not None:
            s = s[part.loc[s.index, "scoring_date"] < dates]
        c = r.caught(part, s, label)
        d, sp, _ = r.compare(c, part)
        checks.append([name, len(c), pct(c["baseline"].mean()), pct(c["red_flag"].mean()),
                       points(d, sp)])

    d, sp, _ = r.compare(caught, rows)
    checks.append(["Main result", len(caught), pct(caught["baseline"].mean()),
                   pct(caught["red_flag"].mean()), points(d, sp)])
    second = r.rows[r.rows["at_risk_second"]]
    check("Second label: forced delisting added", second, "label_second")
    check("Without companies that report no revenue", rows[rows["revenue_ttm"] > 0])
    dark = rows.copy()
    end = dark["scoring_date"] + pd.Timedelta(days=r.window)
    gone = dark["exit_type"].eq("going_dark") & (dark["exit_date"] >= dark["scoring_date"]) & (
        dark["exit_date"] < end)
    dark["first_main_date"] = dark["first_main_date"].where(dark["label_main"], dark["exit_date"])
    dark["label_main"] = dark["label_main"] | gone
    check("Going dark counted as distress", dark)
    cut_short = ~rows["label_main"] & (rows["exit_date"] >= rows["scoring_date"]) & (
        rows["exit_date"] < rows["scoring_date"] + pd.Timedelta(days=r.window))
    check("Windows cut short by an exit dropped", rows[~cut_short])
    check("Industry-specific slopes", rows,
          models={"baseline": fit_logit_slopes(BASELINE),
                  "red_flag": fit_logit_slopes([*BASELINE, *RED_FLAGS])})
    check("Scoring dates before 2019 only", rows, dates=pd.Timestamp("2019-01-01"))
    for flag in RED_FLAGS:
        others = [f for f in RED_FLAGS if f != flag]
        check(f"Red-flag logit without `{flag}`", rows,
              models={"baseline": PAIR["baseline"],
                      "red_flag": fit_logit([*BASELINE, *others])})
    lines += ["## Checks", ""]
    lines += table(["Check", "Events", "Baseline", "Red-flag",
                    "Difference in points (95% interval)"], checks)

    # Leaks.
    leaks = []
    for name, mask in leak_masks().items():
        models = {**PAIR, "boosting": MODELS["boosting"]}
        s = scores[list(models)] if mask is ev.training_rows else r.score(
            rows, models, train_mask=mask)
        leaks.append((name, s))
    leaks.append(("Leak 2: random 5-fold cross-validation", random_split_scores(r, rows)))
    lines += ["## What leaks would have shown", "",
              "Same rows, same metric; only the training data changes.", ""]
    lines += table(["Training", "Baseline", "Red-flag", "Boosting", "Boosting AUC"],
                   [[n, *[pct(v) for v in r.caught(rows, s).mean()],
                     f"{ev.auc_by_date(rows, s['boosting'], 'label_main'):.3f}"]
                    for n, s in leaks])

    head = ["# Rolling tests, 2015-2022", "",
            "Generated by `make models`. The 2023-2024 vault was not read.", "",
            f"{len(r.dates)} scoring dates, {len(tested):,} company-date rows, "
            f"{tested['cik'].nunique():,} companies, {len(caught)} companies with a first "
            f"bankruptcy or default. Each date reviews the riskiest {pct(cfg['capacity'])} "
            f"(about {len(tested) / len(r.dates) * cfg['capacity']:.0f} companies). An event is "
            "caught if its company was on a list in the 12 months before. Intervals resample "
            f"whole companies {cfg['bootstrap_draws']:,} times, holding the lists fixed.", ""]
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text("\n".join(head + lines))
    print("\n".join(head + lines))


if __name__ == "__main__":
    main()
