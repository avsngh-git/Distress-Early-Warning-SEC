# Models and evaluation (module 6)

`make models` refits every model at each of the 32 scoring dates from 7 April 2015 to
21 November 2022 and writes `reports/validation/rolling_tests.md` (all results) and
`data/marts/models/rolling_scores.parquet` (one score per model, company and date). Settings are
in the `models` section of `config.yaml`.

**The 2023-2024 vault was opened once, on 22 December 2026: see the last section.** Everywhere
else `src/models/data.py` filters those rows out in SQL, and a test checks it.

## How a test date works

1. Training rows: at-risk companies on dates whose 365-day window had closed by the test date.
2. `Prep` learns the clipping bounds (1st and 99th percentiles) and the medians from those rows,
   then clips and fills both sets. Each ratio has a missing flag; carried and comparative values
   share one flag each.
3. Each model is fitted and scores the at-risk companies on the test date.
4. The review list is the riskiest 2%, rounded down, with ties broken at random.

An event is caught if its company was on a list in the 12 months before it.

## Models

| Model | Inputs |
|---|---|
| Rules | going-concern opinion; liabilities / assets; net income / assets |
| Altman Z'' | published weights; refitted as a logit on its four ratios plus log assets, because the plan puts size in every fitted model |
| Ohlson O | published weights; refitted as a logit on its nine inputs |
| Baseline logit | the plan's baseline block |
| Red-flag logit | baseline plus the six red flags, each as yes or no |
| Gradient boosting | same inputs as the red-flag logit; depth 3, 200 trees, learning rate 0.05, one-way effects, five seeds averaged; settings fixed in advance |
| Gradient boosting with prices | the same model plus nine inputs from share prices; companies without a price keep the score of the model without them |
| XGBoost with prices | the same design and settings in XGBoost; the main model since 22 December 2026 (see below) |

The operating lease asset is not used: it exists only from 2019 and marks the year.

## Choices made here

- Operating income is EBIT from the panel, which falls back to pretax income plus interest.
- Ohlson's funds from operations is pretax income plus depreciation and amortisation. His size
  term has no price index, which shifts every company equally on a date.
- Last year's net income, for two Ohlson terms, is the panel value one year earlier. It is
  missing for the 2013 dates.
- The logits carry scikit-learn's default ridge penalty on standardised inputs, for stability.
- Intervals resample companies and hold the lists fixed, so they leave out refitting noise.
- The lease asset, `late_streak` and Item 3.01 notices are not model inputs.

## Reading the results

Labels were corrected on 21 December 2026 (`docs/labels.md`), after the first results were seen. The old
reports are kept as `reports/validation/*_old_labels.md`. 2% list, 2015-2022:

| | Old labels | Corrected labels |
|---|---|---|
| Events | 552 | 521 |
| Baseline logit | 6.7% | 8.3% |
| Red-flag logit | 19.0% | 20.0% |
| Ohlson, refitted | 20.7% | 21.7% |
| Gradient boosting | 32.2% | 33.4% |

- The baseline logit is only slightly better than a random list (6.0%), so the red-flag gain over it
  (+11.7 points, 8.1 to 15.2) is measured against a weak model.
- On the stronger models red flags add less: +3.3 points on the refitted Ohlson score (0.0 to 6.4) and
  +0.6 on gradient boosting (-1.6 to 2.8). With the old labels the second was +2.4 (0.2 to 4.3), so that
  finding does not hold. The comparison is exploratory and chooses nothing.
- Deployed model under the plan's rule: gradient boosting, +13.4 points over the red-flag logit
  (9.5 to 17.8). The confirmatory vault test stays red-flag logit minus baseline logit.

## Tuning and XGBoost (exploratory)

`make tune` (about 75 minutes on the GPU) writes `reports/validation/tuning.md`. It searches 116 settings by
Bayesian optimisation. The settings for a test year are chosen by average precision on earlier dates whose
outcomes were known by then, and the five best are averaged. Companies without a price keep an untuned model.

| 2% list, 2015-2022 | Events caught | Difference |
|---|---|---|
| scikit-learn, fixed settings | 48.6% | |
| XGBoost, fixed settings | 48.8% | +0.2 (-0.9 to 1.3) over scikit-learn |
| XGBoost, tuned | 49.9% | +1.2 (-0.0 to 2.5) over fixed XGBoost |

- **XGBoost is the main model's library** at Avinash's request; it catches no fewer events.
- **The fixed settings stay.** The rule needed an interval above zero and it just misses. The gain is +0.3
  points in 2015-2018 and +2.7 in 2019-2022, and at 5% capacity tuned catches slightly fewer (64.9% against 65.8%).
- The search preferred slow learning, deeper trees (5) and a random half to two thirds of the rows per tree.
- The first tuning, on the old labels and without prices, also changed nothing (31.5% tuned, 32.2% fixed;
  `tuning_old_labels.md`).
- `models.device` in `config.yaml` is `cuda`. Without an NVIDIA GPU set it to `cpu`; scores shift slightly.
- The plan's ladder and the experiments below were run with scikit-learn. Only the reports of the main model,
  its misses and the extra list were rebuilt with XGBoost. It misses 267 events instead of 268. The two lists
  together still catch 52.8%, but one longer list of 99 now catches 52.6% (51.6% before), so the extra list's
  value is where it looks: 22.2% of events under $10m against 7.7%.

## Share prices (exploratory, adopted)

`make prices` downloads the SEC fails-to-deliver files and matches them to companies; `make models` needs its
output. `make price-test` compares gradient boosting with and without prices (`reports/validation/prices.md`).

| 2% list | Without prices | With prices | Difference |
|---|---|---|---|
| 2015-2022 | 33.4% | 47.4% | +14.0 (9.7 to 18.2) |
| 2015-2018 | 32.8% | 45.0% | +12.3 (6.6 to 17.8) |
| 2019-2022 | 33.3% | 46.7% | +13.3 (7.3 to 19.8) |

- The files give a closing price only on days with failed trades. 79.3% of company-dates have one in the 90
  days before.
- The SEC posts them two to six weeks late. With only prices at least 45 days old the gain is still +13.2
  (9.2 to 17.1).
- Knowing only that a price exists adds +1.5 (-0.4 to 3.4), so the gain comes from the prices.
- Matching is by ticker (from XBRL file names) with a like name, then by name, then by CUSIP issuer code.
  Tickers and names that fit two companies are left out. A return is measured within one
  CUSIP, so a forward split that keeps its CUSIP can look like a price fall.
- The files have no share count. Market value from the filings' share counts was tested separately (below).
- Prices were tried after the 2015-2022 results had been seen. The vault confirmed the gain (last section).

With the old model's score for companies without a price (next section), the main model catches **48.6%**
(44.2 to 52.7), +15.2 points over the model without prices (11.3 to 19.0). 22.9% of listed rows led to
distress. The logged first test, before ticker matching, gave 46.8%.

## Market value (exploratory, not adopted)

`make market` writes `reports/validation/market_value.md`. Price times the share count in the latest filing gives
five inputs: market value, debt, income and cash relative to it, and a simple distance to default.

- Capture at 2% is 50.7% with them and 48.8% without: +1.9 points (-0.4 to 4.2). The rule needed an interval
  above zero, so they stay out.
- Events at companies with a known market value gain +3.3 (0.9 to 5.8); the others lose. At 3% and 5% capacity there is
  no gain. These splits were not part of the rule.
- Share counts in the filings are sometimes 1,000 or 1,000,000 times off. `src/models/market.py` corrects most of
  them; about 0.2% of values still jump more than 100 times between dates.

## Companies without a price, and similar size (exploratory)

`make unpriced` writes `reports/validation/unpriced_and_size.md`. With prices alone, only 3.7% of events at
companies without a price are caught, against 28.0% before. There are three causes:

- Some were listed companies that name matching had missed (Quiksilver, Corinthian, Hertz). Ticker matching
  cut the events without a price from 134 to 107.
- The rest are mostly private companies with public debt (Toys R Us, J Crew, iHeart subsidiaries), tiny
  companies, and companies whose shares had no failed trade for 90 days.
- For priced companies the model now has a clear signal, so the score needed to make the 2% list rose from
  about 9% to 13%. Few companies reach that on filings alone.

| Change | Events without a price (107) | All events (521) | Adopted |
|---|---|---|---|
| Old model where there is no price | +14.0 (7.8 to 21.4) | +1.2 (-0.6 to 2.9) | yes |
| Separate 2% lists | +17.8 (10.8 to 25.6) | +0.4 (-1.7 to 2.4) | no |
| Separate model where there is no price | +3.7 (0.9 to 7.9) | +0.2 (-0.8 to 1.2) | no |
| Prices up to a year old | +2.8 (0.0 to 6.5) | +0.6 (-0.6 to 1.8) | no |
| Price moves of industry peers | -0.9 (-3.3 to 0.0) | -0.4 (-1.7 to 0.9) | no |
| Rank among similar-sized companies | -0.9 (-3.3 to 0.0) | +1.9 (-0.5 to 4.4) | no |
| Separate model for the smallest third | +7.5 (3.1 to 12.9) | +1.2 (-1.2 to 3.6) | no |

The separate model for the smallest third catches fewer of the smallest companies' events (14.3% against
19.0%): there are too few events to learn from. Ranking within size is the more promising of the two.

## Very small companies (exploratory, not adopted)

`make financing` writes `reports/validation/financing.md`. It adds new-debt, share-sale and agreement 8-Ks,
convertible notes, derivative liabilities and share growth to the main model.

| 2% list | Main model | Plus number of 8-Ks | Plus financing signals |
|---|---|---|---|
| All events (521) | 48.6% | 49.1% | 49.7% |
| Assets under $10m (117) | 3.4% | 7.7% | 8.5% |
| Bankruptcies (315) | 58.4% | 57.5% | 58.1% |
| Defaults (206) | 33.5% | 36.4% | 36.9% |

Simply counting 8-Ks gives nearly the same gain, so the borrowing and share-sale signals themselves add little.
The written rule was met by one event over that control. They were left out all the same: the gain is six events
of 117, and a list of only these companies does not improve (22.2% against 23.1%).

Why these companies are hard: about 80% have a going-concern opinion whether or not they fail, 1.3% of their
company-dates lead to an event, and about two thirds of the companies stop filing at some point. A separate
list of the riskiest 2% of them (about 18 a date) would catch 23% of their events, with 8% of listed rows
leading to an event.

### A separate list for them

`make small-list` writes `reports/validation/small_list.md`. Same model and scores; only the choice of companies
changes. Adding the riskiest 2% of companies under $10m raises the reviews from 84 to 99 a date.

| | Main list (84) | Plus small list (99) | One longer list (99) |
|---|---|---|---|
| All events (521) | 48.6% | 52.8% | 51.6% |
| Assets under $10m (117) | 3.4% | 23.1% | 7.7% |
| Assets of $10m or more (427) | 58.3% | 58.3% | 60.9% |
| Extra reviews that led to distress | | 9.0% | 10.1% |

In total the two ways of adding reviews are level (+1.2 points, -0.6 to 3.0). The separate list trades a few
larger failures for more very small ones. Avinash chose to add it on 22 December 2026. `make models` reports it
as an extra list beside the main one and saves both in `data/marts/models/review_lists.parquet`; the main list
and its results do not change. Settings: `small_assets` and `small_capacity` in `config.yaml`.

## Wording of the 10-K (exploratory, not adopted)

The model with prices here is the first version, before ticker matching. `make wording` reads a sample of about 4,300 10-Ks and counts 18 fixed distress phrases
(`reports/validation/wording_sample.md`; test dates 2017-2022, 360 events).

| 2% list | Without wording | With wording | Difference | AUC |
|---|---|---|---|---|
| Fixed model | 31.1% | 32.5% | +1.4 (-2.3 to 5.0) | 0.845 to 0.850 |
| Model with prices | 47.2% | 45.6% | -1.7 (-4.9 to 1.3) | 0.888 to 0.891 |

The overall ranking gets slightly better but no more events are caught, so the other 40,000 or so 10-Ks were
not fetched. This tests phrase counts added by a logit, not a language model that reads the text.

## Why it misses events (exploratory)

The main model misses 268 of 521 events: 93 ranked in the top 2 to 5%, 62 had under $10m of assets, 57 showed a
sign but ranked lower, 30 lacked accounting data and 26 showed no sign. Only 3.8% of events at companies with
under $10m of assets are caught. The rest of this section is about the
model without prices (`error_analysis_without_prices.md`).

`make errors` writes `reports/validation/error_analysis.md`. Of 347 misses, 91 ranked in the top 2 to 5%,
38 lacked accounting data, 69 had under $10m of assets, 67 showed no warning sign, and 82 showed a
sign but ranked lower. Related registrants (three iHeart companies, two Windstream) count separately.

The 82 were looked at one by one:

- A warning sign is common: 35% of at-risk rows have one, and 2.6% of those lead to an event within a year.
- Their balance sheets looked normal. Median liabilities / assets is 0.60, against 1.13 for listed
  companies that failed. Giving a miss the leverage, profit or liquidity of those companies raises its
  score most; giving it their red flags raises it by about a quarter and puts none of the 82 on the list.
- More than half (43 of 82) had less than a year of cash at the current burn, which the model does not see.
- 34 of the 82 are defaults, often a broken loan term, a late report or an unpaid note, not insolvency.

## Engineered inputs (exploratory)

`make features` adds five groups of inputs to gradient boosting, one at a time and together
(`reports/validation/feature_groups.md`, about 15 minutes). A test checks that none of them uses the future.

| Added | 2015-2022, against 33.4% | 2019-2022, against 33.3% |
|---|---|---|
| Cash and debt service | +2.1 (-0.8 to 5.1) | +2.7 (-1.2 to 6.8) |
| Trends | +2.9 (0.6 to 5.3) | +2.0 (-1.2 to 5.1) |
| Flag history | +2.1 (0.0 to 4.3) | +1.2 (-1.6 to 4.0) |
| Industry peers | +2.3 (-0.4 to 5.0) | +0.0 (-2.5 to 2.4) |
| Industry conditions | +0.8 (-1.3 to 2.7) | +1.2 (-1.6 to 4.0) |
| All 37 | +2.7 (-0.4 to 5.8) | +1.2 (-2.9 to 5.1) |

The group chosen on 2015-2018 (industry peers, +5.0 there) gained nothing on 2019-2022. No group helps
reliably in the later years, and at most 4 of the 82 low-ranked misses are caught. Not adopted.

## Quarterly going-concern doubt and 8-K news

`make last-inputs` writes `reports/validation/last_inputs.md`. It reads every 10-Q that mentions "substantial doubt" with
a text rule and counts five kinds of 8-K news. Neither helps: with both, the 2% list catches 48.8% of events, the same
as without them (+0.0, -1.9 to 1.9). The signs are real (a listing warning came before 29% of events and 7% of all rows)
but the main model probably already ranks those companies through prices, losses and the annual going-concern flag. On a 10%
list both add +2.3 (0.8 to 3.9), which the plan did not use to decide.

## Pilot: a local language model reads the reports

`src/models/llm_pilot.py` writes `reports/validation/llm_pilot.md`. Qwen 3.5 4B answers five fixed questions about masked
passages of 600 reports: 300 companies that failed, each paired with one the main model scored the same. The failed one
looks worse in 60.2% of pairs (54.8 to 65.2; chance is 50%). That just meets the rule for a larger run, but over signals
we already have the gain is 1.1 points (-4.1 to 6.2). It changes no model.

## Survival curves by risk band (descriptive)

`make survival` writes `reports/validation/survival.md` and two charts. The curves are cumulative incidence with
merging and going dark as competing exits. Follow-up stops on 1 January 2023, before the vault.

| Band on the date | 1 year | 2 years | 5 years |
|---|---|---|---|
| Bottom 80% | 0.3% | 0.8% | 2.5% |
| 80-95% | 2.5% | 5.2% | 10.8% |
| 95-98% | 7.5% | 12.0% | 20.8% |
| Top 2%, the review list | 22.8% | 32.0% | 43.7% (38.5 to 48.9) |

- The bands stay in order for five years. On the list, risk is highest in the first year (22.8%) and falls to 4.9% in
  the fifth among those still at risk.
- Repeat listings weigh on these numbers. Counting each company once, from its first listing, gives 15.7% after one
  year and 36.2% after five.
- Part of the list's false alarms are early rather than wrong: 20.9% of listed company-dates fail in years two to
  five.

## The final test, 2023-2024

Run once on 22 December 2026 with `src/models/vault.py`, which refuses to run again. 198 events; BF Borgers clients left
out. Full tables: `reports/validation/vault.md`.

- **Confirmatory:** the red-flag logit catches 15.2% of events and the baseline logit 1.5%: +13.6 points (8.8 to 18.9).
  Red flags help. The baseline does worse than a random list (6.6%), so this shows that red flags add to a weak ratio
  model, not that the red-flag logit is a good one. The going-concern opinion alone catches 14.6%.
- **Main model:** XGBoost with prices catches 38.9% (32.2 to 45.5), against 25.8% without prices: +13.1 points (6.3 to
  19.7). 24.8% of listed rows led to distress, and the median warning is 172 days.
- It caught 48.8% on 2015-2022, and 34.9% on 2021-2022 alone. A two-year test has more events at its edges, with fewer
  scoring dates before them, so its rate is not fully comparable with the eight-year one.
- **Weak spots:** defaults (23.7%) and the smallest third of companies (20.2%).
- **Calibration:** on the 2% list it predicts 31.5% and 24.7% happen, so its highest scores are too high.
