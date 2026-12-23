# Analysis plan

**Status: agreed on 2026-12-20. In effect from the commit that adds this file.**

This file fixes the rules before any result is seen. Before it was committed, no feature was
compared with later distress and no outcome of BF Borgers clients after the ban was examined. Sources for
each method are in `docs/method_sources.md`. Dates and thresholds live in `config.yaml`.

## What has already been seen

- Distributions, coverage and correlations of features, including the vault years.
- Counts of distress events per year, including the vault: about 199 first bankruptcies or defaults.
- The number of BF Borgers clients, and their filing behaviour from May 2022 to May 2023.

Not seen: any link between a feature and distress, any model score, any post-ban client outcome.
This is not called a pre-registration, because some BF Borgers news is already public.

## Question

Do financial-reporting red flags help an analyst find companies heading for distress, beyond what
accounting ratios already show, when only 2% of companies can be reviewed on each scoring date?

## Data

- **Unit:** company x scoring date (7 April, 22 May, 21 August, 21 November).
- **Universe:** US non-financial companies (SIC 6000-6999 excluded, as filed) that filed a 10-K or
  10-Q in the previous 15 months, have not deregistered and have had no earlier distress event.
  Companies with no revenue stay in.
- **Timing:** only filings accepted by EDGAR before the scoring date; original filings only.
- **Main label:** first bankruptcy (8-K Item 1.03) or genuine default (8-K Item 2.04) within 365
  days after the scoring date. Item 2.04 counts only if the company missed a payment, broke a loan
  term or was forced to repay because its condition got worse.
- **Second label:** the main label plus forced delisting (Form 25-NSE under Rule 12d2-2(b)).
- **Other exits:** a company that merges or goes dark keeps label 0.
- Labels are final before any model is fitted. An LLM reads the Item 2.04 filings with names and
  dates hidden; a person labels about 100 at random without seeing its answers. Agreement is
  reported (Cohen's kappa and the share that match), and disagreements are settled by a person.

## Features

| Block | Contents |
|---|---|
| Baseline | Net income, total liabilities, working capital, retained earnings, operating income and sales, each divided by total assets; log total assets; industry group; days since last filing; fiscal quarter |
| Red flags | In the 365 days before the scoring date: restatement (Item 4.02), auditor resignation, auditor dismissal, late-filing notice, amended 10-K. In the latest 10-K: going-concern language |

- Profit and sales cover the last 12 months; otherwise the last full year, flagged.
- Ratios are clipped at the 1st and 99th percentiles of the training period.
- Missing values: calculate from the same filing, then the company's last filed value, then the
  all-company median of the training period. Filled values are flagged.
- Industry: the Fama-French 12 groups, without Finance.
- Size is in every fitted model, so a red flag cannot win credit for "small company".

## Models

1. Prior event rate, and single rules
2. Altman Z'' and Ohlson O, as published and refitted
3. **Baseline:** 12-month logit on the baseline block
4. **Red-flag model:** the same logit plus the red-flag block
5. One gradient-boosting model with fixed, conservative settings

Each model trains only on scoring dates whose 12-month window had closed before the test date, and
is refitted at every test date. No SMOTE or other rebalancing. Rolling tests cover 2015-2022.

**Deployed model:** the red-flag model, unless the 95% interval for the gradient-boosting minus
red-flag difference in capture on the rolling tests lies entirely above zero. Chosen before the
vault is opened.

## The one confirmatory test

- **Measure:** capture rate, the share of distress events whose company was on the review list at
  some scoring date in the 12 months before the event. The list is the riskiest 2% on each date.
  Each event counts once.
- **Comparison:** red-flag model minus baseline.
- **Where:** scoring dates in 2023-2024 (the vault), main label, without BF Borgers clients.
- **Uncertainty:** 95% interval from resampling whole companies, with the same draws for both models.
- **Reading:** red flags are said to help only if the whole interval is above zero. Otherwise the
  result is reported as "no reliable improvement found", with the interval.
- **What it can detect:** about 6 percentage points, if the two models disagree on 10% of events.
  A smaller real improvement would probably be missed.

The vault is opened once.

## Secondary results, reported without claims of proof

- The second label; each label type separately; capacity from 0.5% to 10%; warning time
- Companies not already flagged (no going-concern language, positive equity)
- Calibration, and results by year, size and industry, with healthcare shown separately
- The review policy's break-even cost

**Checks that may change the reading, not the main result:** leaving out companies with no
revenue; counting going dark as distress; dropping windows cut short by an exit; industry-specific
slopes; scoring dates before 2019 only, because lease accounting changed then.

## BF Borgers

Descriptive only. With 114 clients in the universe, the smallest detectable effects are 11.9
percentage points (seriously late filing) and 10.7 (stopped filing). Both miss the 10-point limit
set beforehand, so no causal claim is made.

- **Clients:** companies whose latest audit report filed before 3 May 2024 was signed by BF Borgers.
- **Comparison group:** clients of small audit firms that took on no BF Borgers client.
- **Reported:** how scores and review lists moved after the ban; the share filing more than 30 days
  late; the share going dark within 12 months. Each is shown next to the comparison group and the
  same gaps in 2022 and 2023.
- **How unusual is the gap?** It is compared with the gaps from pretending that each other small
  audit firm had been banned (randomization inference).

## Known limits

- Accounting data only: no market prices, which published models find useful.
- Leases were added to balance sheets in 2019. Earlier years cannot be adjusted with our data.
- Keeping companies with no revenue may let in some shells not coded as such.
- Amended 10-Ks have no published record as a distress signal; this project tests them.

## Changes after commit

Any change is added here with its date and reason, and the affected result is labelled exploratory.

**2026-12-20: three definitions added.** The project plan asked for them here and they had been left
out. They were added before any feature was compared with distress and before any post-ban outcome of
BF Borgers clients was examined. The confirmatory test does not change. The results they affect were
already secondary or descriptive.

- **Merger:** any of these within 90 days: a Form 25-NSE under Rule 12d2-2(a), the company's own 8-K
  Item 2.01, 3.03 or 5.01 as the target, or a Form 15 after a deal closes. 50 cases are checked by
  hand.
- **Going dark:** a Form 15 with no merger, a Section 12(j) revocation, or no 10-K or 10-Q in the 12
  months after the last one was due.
- **BF Borgers comparison group:** the clients of small audit firms described above, matched to the
  BF Borgers clients on size and industry before the ban. A table shows how similar the two groups
  are.

**2026-12-21: date of going dark corrected in the code, before any model was fitted.** The definition
above does not change. The code had dated the exit to the missed due date, which used hindsight. It now
uses the Form 15 or revocation, or the end of the 12 silent months. This follows the project plan's rule
that companies are never dropped retroactively. Found by counting labels; no feature had been compared
with distress.

**2026-12-21: tuned gradient boosting added, exploratory.** Asked for by Avinash after the fixed model's
rolling result was seen (32.2% of events caught). At each test date, 25 settings and 6 tree counts are
compared by log loss on earlier dates whose windows had closed; capture is never used to choose. The
fixed model stays the main one, and its results are kept in `reports/validation/rolling_tests_fixed.md`.

**2026-12-21: error analysis, exploratory.** Made after the rolling results were seen; it changes no
label, model or list. It found that 43 of the 350 bankruptcy events in the rolling test are not the
company's own bankruptcy. Any correction will be logged here before it is applied. A discarded first
version of the false-alarm table set no end date, so its totals included some events after 2022 for
companies listed earlier. No score was computed for any vault date; the final table ends before 2023.

**2026-12-21: distress labels corrected, asked for by Avinash.** Logged before the tests were rerun, but
after the first rolling results were seen, so the rerun is exploratory. The definition of the main label
(first bankruptcy or default) does not change; the reading of the filings does. The confirmatory test,
its models and its 10-point limit do not change either; it will use the corrected labels. Filings from
the vault period were read to set labels, but no score was computed for a vault date.

- **Bankruptcy:** an 8-K with Item 1.03 counts only if it was read as the bankruptcy, receivership or
  assignment for creditors of the company itself, or of the subsidiary that is its main operating
  business. A smaller subsidiary's, a parent's or an affiliate's does not count, nor does a filing that
  reports no bankruptcy or only considers one. The company's next Item 1.03 is then read.
- **Bankruptcies without that tag:** found by EDGAR full-text search and by amended 8-Ks, and read under
  the same rule. The ones found by search are dated by the petition, because some were first reported
  months or years later.
- **Defaults:** Item 2.04 filings that were skipped because of a wrong bankruptcy were read.
- **Forced delisting (second label):** a Form 25 under rule (b) within 14 days of a merger no longer
  counts.
- The verdicts were made without looking at any model's score for the company, except that the 350
  rolling-test bankruptcies had been listed for the error analysis above.

**2026-12-22: cash and debt-service inputs tried, exploratory.** Asked for by Avinash's question about
missed events that had a warning sign but ranked low. The idea came from the rolling misses, so a gain
on the same years is optimistic. Written before the test was run. One set of eight inputs is added to
gradient boosting at its fixed settings: cash / assets, cash / current liabilities, operating cash flow /
assets, years of cash left at the current burn, operating income / interest, interest / assets, and the
one-year changes in assets and in cash. Compared with the fixed model on the same events, 2015-2022.
The confirmatory test does not change, and nothing is adopted without Avinash's decision.

**2026-12-22: feature engineering, exploratory.** Asked for by Avinash. Written before the test was run.
Five groups of inputs, defined in `src/models/features.py`, are each added to gradient boosting at its
fixed settings, and then all together: *cash* (the eight inputs above), *trends* (changes over about six
months and one year), *flags* (counts, streaks and newly raised flags), *peers* (ratios against the
company's industry on the date) and *industry* (share of the industry that went into distress in the
year before, and its sales growth and losses). To limit the optimism of choosing among six, the version
that catches most events on scoring dates in 2015-2018 is chosen and judged on 2019-2022. The cash
result was already known when this was written, and the 2019-2022 misses had been looked at, so this is a
weak check, not a clean test. Nothing is adopted without Avinash's decision.

**2026-12-22: share prices and report wording tried, exploratory.** Asked for by Avinash, who wants proof of
help before either enters the model. Written before either test was run; a count of matched companies and
median prices on four dates had been seen.

- **Prices** come from the SEC fails-to-deliver files, which give the previous day's close on days with
  failed trades. They are matched to companies by name, then by CUSIP. Only prices dated before the scoring
  date are used. Inputs: log price, days since it, price over its one-year high, returns over three months
  and one year within one CUSIP, volatility, a changed CUSIP (often a reverse split), and the number of
  price days. They are added to gradient boosting at its fixed settings and compared with the fixed model on
  the same events, 2015-2022, with 2015-2018 and 2019-2022 shown apart.
- **Prices help** if the 95% interval of the difference in capture lies above zero on 2015-2022 and the
  difference is positive in both halves.
- **Wording** is tested first on a sample: the latest 10-K of every company-date with an event, and a random
  sample of the others, weighted back to the full population. Rates of a fixed list of distress phrases are
  added to the fixed model's score. Only if that improves the ranking out of sample are all 10-Ks fetched.
- The confirmatory test does not change. The vault is not read.

**2026-12-22: prices enter the main model, exploratory.** The price test met the rule above: +13.4 points on
2015-2022 (9.0 to 17.5), +11.6 on 2015-2018 and +13.3 on 2019-2022. Checks added afterwards: with only prices
at least 45 days old the gain is +11.9 (7.7 to 15.8), and knowing only that a price exists adds +1.0
(-1.1 to 2.9). As Avinash asked, prices are added to gradient boosting, which becomes the main model. The
fixed model without prices stays in every table, because it is the one the plan's rule chose. The
confirmatory vault test stays red-flag logit minus baseline logit.

**2026-12-22: report wording not adopted.** On the sample (360 events, test dates 2017-2022) the phrase rates
move the AUC from 0.845 to 0.850 on the fixed model and from 0.888 to 0.891 on the model with prices. Capture
changes by +1.4 points (-2.3 to 5.0) and -1.7 (-4.9 to 1.3). The ranking gain is too small to put more events
on the list, so the full set of 10-Ks was not fetched.

**2026-12-22: companies without a price, and similar-sized companies, exploratory.** Asked for by Avinash.
Written before the new results were seen. Looking into the 134 events without a price showed that some were
listed companies the name matching had missed (Quiksilver, Corinthian, Hertz). Securities are now matched by
ticker first, read from the XBRL file names, which is a correction and is kept whatever the result. The new
reference is gradient boosting with these prices.

*Companies without a price.* Five changes, each against the reference:
1. `older`: a price up to one year old counts, instead of 90 days; its age is already an input.
2. `fallback`: companies without a price get the score of the model without prices.
3. `own_model`: they get a model trained only on companies without a price.
4. `peer_prices`: every company also gets the median three-month return, one-year return, volatility and
   price over high of its two-digit SIC industry on that date (Fama-French 12 if fewer than ten have a price).
   This follows studies that lend market information to unlisted firms from listed peers.
5. `own_list`: the 2% list is split, 2% of companies with a price and 2% of those without.

A change is adopted if it catches more events among companies without a price (interval above zero) and its
overall difference is not below -1 point. If several qualify, the best overall is taken.

*Similar size.* Two changes: `size_rank` adds each company's percentile among companies of its size tenth on
the same date for liabilities / assets, income / assets, working capital / assets, retained earnings / assets,
cash / assets, one-year and three-month return, volatility and price over high; `size_model` fits the smallest
third by assets and the rest as two separate models. Rule as for prices: interval above zero on 2015-2022 and
a positive difference in both 2015-2018 and 2019-2022.

Seven comparisons raise the chance of a lucky winner, so any gain counts as provisional until the vault.

**2026-12-22: result.** With ticker matching the reference catches 47.4% (46.8% before). Among the 107 events
without a price, `fallback` gains +14.0 points (7.8 to 21.4), `own_list` +17.8 (10.8 to 25.6) and `own_model`
+3.7 (0.9 to 7.9); overall they change capture by +1.2 (-0.6 to 2.9), +0.4 and +0.2. `older` (+2.8, 0.0 to
6.5) and `peer_prices` (-0.9) do not qualify. By the rule `fallback` is adopted: the main model scores
companies without a price with the model that has no price inputs. For similar size, `size_rank` gives +1.9
(-0.5 to 4.4) overall, +1.7 and +2.7 in the two halves, and `size_model` +1.2 (-1.2 to 3.6). Neither meets
the rule, so neither is adopted.

**2026-12-22: financing signals for very small companies, exploratory.** Written before the run. Known so far:
the main model catches 3.8% of events at companies with under $10m of assets, and a raw comparison at those
companies showed the signals below are more common before an event. Added to the main model:
- Counts of 8-Ks in the year before the scoring date with Item 1.01 (agreement), 2.03 (new debt) and 3.02
  (unregistered share sale), and of all 8-Ks. Items 1.03, 2.04 and 3.01 are left out, because labels use them.
- From the latest 10-K or 10-Q in the 200 days before: convertible notes and derivative liabilities, each over
  assets, and the change in shares outstanding over a year.

Most defaults are found through 8-Ks, so a company that files many may only look riskier. `filing_count`, the
main model plus the number of 8-Ks alone, is the control. `financing` is adopted if (a) its interval against
the main model lies above zero on 2015-2022 with a positive difference in both halves, or (b) it catches more
events under $10m (interval above zero) with an overall difference not below -1 point; and in either case it
catches more than `filing_count` on the same events. Also reported, choosing nothing: bankruptcies and defaults
apart, and capture by a 2% list drawn only from companies under $10m.

**2026-12-22: financing signals, result.** Under $10m the main model catches 3.4%, `filing_count` 7.7% and
`financing` 8.5% of 117 events (+5.1 against main, 0.8 to 10.2); overall `financing` adds +1.2 (-1.0 to 3.4).
The letter of rule (b) is met, but by one event over the control (+0.9, -3.6 to 5.5). Decision: not adopted, a
departure from the rule, for Avinash to overrule. Counting 8-Ks alone gives nearly all of the gain (6 events
gained and 1 lost, against 7 and 1), so the borrowing and share-sale signals themselves add little. The gain
under $10m is mostly bankruptcies (6 caught against 1, of 54), so it is not only an effect of finding defaults
through 8-Ks. A 2% list of companies under $10m does not improve (22.2% against 23.1%).

**2026-12-22: a separate list for very small companies, exploratory.** Asked for by Avinash, written before the
run. Already known: a 2% list of only companies under $10m of assets catches about 23% of their events, and
about 8% of its rows lead to one. Scores of the main model are unchanged. `two_lists` is the usual 2% list plus
the riskiest 2% of companies with assets under $10m on that date. It reviews more companies, so it is compared
with `longer`, one list of all companies with the same number of reviews on every date. The separate list helps
if it catches more events in total than `longer` (interval above zero). If it only catches more very small ones
and fewer others, that is a trade-off for Avinash to decide, and is reported as such.

**2026-12-22: separate small list, result.** `two_lists` catches 52.8% of all events and `longer` 51.6%, both with
99 reviews a date (+1.2, -0.6 to 3.0), so it does not meet the test. It is a trade-off: under $10m 23.1% against
7.7%, at $10m or more 58.3% against 60.9%. Avinash decides whether to use it; the main list is unchanged.

**2026-12-22: extra list adopted.** Avinash chose to add the separate list for companies under $10m of assets.
It is reported beside the main 2% list and never merged into its results. The main list, the headline capture
and the confirmatory vault test do not change.

**2026-12-22: tuning the main model, exploratory.** Asked for by Avinash, written before the run. The first
tuning (old labels, no prices, 25 random settings, log loss) did not beat the fixed settings. This one replaces
it. The outer test stays the rolling 2015-2022 dates, which the search never uses for a choice.

- **Search inside the past only.** For test year Y, settings are judged on scoring dates whose label windows had
  closed by the first date of Y, each scored by a model trained on windows closed by that date. The choice is
  made once a year. A year with fewer than four such dates (2015) keeps the fixed settings.
- **Bayesian optimisation.** 32 settings that cover the space evenly (the fixed ones included), then 12 more for
  each test year proposed by a Gaussian process fitted to results known by that year.
- **Space.** Learning rate 0.01-0.2, depth 2-8, rows per leaf 20-1000, L2 penalty 0.1-100, share of inputs per
  split 0.2-1, trees 50-600, and how fast old training rows lose weight (none, down to a half-life of one year).
  Risk directions stay fixed. The model for companies without a price keeps the fixed settings.
- **Target.** Average precision per date, weighted by events: it rewards putting failures at the top of the
  list, which is the task, and is less jumpy than capture. Capture is never used to choose.
- **Choice.** The scores of the five best settings are averaged, because the single best of many is partly luck.
  The single best is reported beside it.
- **Rule.** The tuned model replaces the fixed one only if the 95% interval of the difference in capture at 2%
  (five-setting average minus fixed) lies above zero on 2015-2022. Otherwise the fixed settings stay.

**2026-12-22: tuning restarted with XGBoost.** Avinash asked for XGBoost instead of scikit-learn, on the GPU. The
scikit-learn run was stopped after test year 2019; only average precision on past validation dates had been
seen, no outer result. A timing check also printed XGBoost's average precision on 21 November 2021. The plan
above holds, with these changes, written before the run:

- **Untuned XGBoost** uses the fixed settings' equivalents: learning rate 0.05, depth 3, 200 trees, L2 10, half of
  the inputs per split, same risk directions, and `min_child_weight` 3, which is about 200 rows at a 1.5% event
  rate. Companies without a price get an untuned XGBoost without prices.
- **Space:** `min_child_weight` 0.5-50 replaces rows per leaf, and the share of rows per tree (0.5-1) is added.
- **Saving time:** after each test year only the 20 best settings go on to the next year's new dates. Quality is
  average precision minus that of untuned XGBoost on the same dates, so settings seen on different dates compare.
  The five settings averaged are taken from those judged on every date known by that year.
- **Rules.** (1) XGBoost takes over as the main model's library unless untuned XGBoost catches clearly fewer events
  than the current model (interval below zero). (2) Tuned XGBoost replaces untuned XGBoost only if the interval
  of the difference in capture at 2% lies above zero.
- The plan's own ladder, the deployed-model rule and the confirmatory test keep the scikit-learn models.
- Amended before the run, for time only (a small trial was stopped before it gave any result): depth goes up to 6,
  tree counts stop where learning rate x trees reaches 20 (untuned: 10), and each of the five averaged settings
  uses three seeds.

**2026-12-22: tuning result.** 2% list, 521 events. Current model (scikit-learn) 48.6%, untuned XGBoost 48.8%
(+0.2, -0.9 to 1.3), tuned XGBoost 49.9% (+1.2 over untuned, -0.004 to 2.5), single best setting 49.7%. Rule 1:
XGBoost becomes the main model's library. Rule 2: the lower end is just below zero, so the untuned settings stay.
The gain was +0.3 in 2015-2018 and +2.7 (0.9 to 4.9) in 2019-2022, and at 5% and 10% capacity tuned caught slightly
fewer. The split by period was planned for reporting only and does not change the choice.

**2026-12-22: market value, exploratory.** Asked for by Avinash, written before the run. Prices are in the main model
but the value of all shares is not. Research since Merton (1974), Shumway (2001) and Campbell, Hilscher and
Szilagyi (2008) finds that debt against market value is among the best signs of distress.

- **Market value** is the last price before the scoring date times the share count in the latest original 10-K or
  10-Q accepted before it. Counts off by 1,000 or 1,000,000 times are put right from net income over earnings per
  share, the average count and the company's earlier filings. A change of CUSIP after the filing is read as a
  split and taken out. Coverage and scale were checked before this entry without looking at labels: about 97% of
  company-dates with a price have a value.
- **Five inputs added together:** log market value, liabilities over market value plus liabilities, net income and
  cash over the same sum, and the simple distance to default of Bharath and Shumway (2008).
- **Test.** Main model (untuned XGBoost with prices) with and without them, same settings, 2015-2022, 2% list.
- **Rule.** Added only if the 95% interval of the difference in capture lies above zero. Results by period, size,
  type of event and capacity are reported and decide nothing.
- The 2015-2022 dates have now been used for many tests, so a small gain should be read with care.

**2026-12-22: market value result.** 50.7% of events caught against 48.8% (+1.9, -0.4 to 4.2), so by the rule it is not
added. The point estimate is positive in both periods, and +3.3 (0.9 to 5.8) for events with a known market value,
but the subgroups were for reporting only. At 3% and 5% capacity there is no gain.

**2026-12-22: survival curves by risk band, descriptive.** The project plan asks for them; the method was not
written down, so it is fixed here before the run. They choose nothing.

- **Rows:** the 2015-2022 rolling scores of the main model. Bands by rank on each scoring date: bottom 80%, 80-95%,
  95-98%, and the top 2% (the review list). Time runs from the scoring date, up to five years.
- **Event:** first bankruptcy or default, as in the main label. Merging and going dark are competing exits.
- **Cut-off:** follow-up stops on 1 January 2023, so nothing after the vault starts is read. Later scoring
  dates are therefore followed for less time and are censored, not dropped.
- **Estimator:** cumulative incidence with competing exits (Aalen-Johansen). One minus Kaplan-Meier would
  overstate distress because it treats merged companies as if they could still fail (Austin, Lee and Fine 2016).
- **Uncertainty:** 95% intervals from resampling companies, because one company appears on many dates.
- **Also shown:** what became of listed companies; the yearly rate of new distress among those still at risk; each
  company counted once, from its first listing; the top 2% of the baseline and red-flag logits.
- **Check:** for dates followed a full year, the one-year curve must equal the share with the main label.

**2026-12-22: quarterly going-concern doubt and 8-K news, exploratory, the last input test.** Asked for by Avinash
after a wider literature search, written before the run. Whatever it shows, no further inputs are tested on
2015-2022 before the vault is opened.

- **Quarterly doubt.** The red flag reads only 10-Ks, so it can be a year old. EDGAR full-text search finds original
  10-Qs with "substantial doubt" (filed to the end of 2022); their text is read by a rule. Two inputs from the latest
  original 10-K or 10-Q before the scoring date: the report states doubt about going concern (for a 10-K, the
  existing red flag), and a 10-Q says plans have removed the doubt. The rule is checked by reading a random sample of
  its verdicts, without looking at labels or scores, and fixed before any model is run.
- **8-K news.** Number of original 8-Ks in the 365 days before the scoring date with Item 3.01 (listing warning), 5.02
  (executives and directors leaving or joining), 2.05 (restructuring), 2.06 (write-down), 1.02 (contract ended).
- **Directions.** Risk may only rise with stated doubt and listing warnings. The other inputs are free.
- **Test.** Main model (untuned XGBoost with prices) with and without all seven inputs, for companies with and
  without a price, same settings, 2015-2022, 2% list.
- **Rule.** Added only if the 95% interval of the difference in capture for both groups together lies above zero.
  Each group alone, periods, size, type of event and other capacities are reported and decide nothing.

**2026-12-22: quarterly doubt rule fixed.** Before any model run. Two samples of 105 verdicts were read and the rule
corrected twice: it took descriptions of the accounting standard for removed doubt, and missed doubt stated with
"unless we raise capital". In a third sample of 105, 35 of 35 `stated`, about 25 of 35 `removed` and about 30 of 35
`none` were right. Of 47,645 10-Qs, 38,413 state doubt and 1,174 say it was removed. No label was looked at.

**2026-12-22: quarterly doubt and 8-K news result.** Both together catch 48.8% of events, the same as the main model
(+0.0, -1.9 to 1.9), so by the rule they are not added. Alone: doubt -0.2 (-1.2 to 0.8), news -0.2 (-2.1 to 1.7). On a
10% list both add +2.3 (0.8 to 3.9), but that was for reporting only and one of many cells. Input tests on 2015-2022
end here, as planned.

**2026-12-22: pilot, a local language model reads the reports, exploratory.** Asked for by Avinash before the vault, so
it is an exception to the end of input tests above. Written before any answer was seen. It changes no model.

- **Question.** Do fixed answers from Qwen 3.5 4B (Q4_K_M, on this laptop, temperature 0) separate companies that
  failed from companies the main model scored the same? Only then can they add something to the model.
- **Pairs.** 300 random companies with a main event in 2015-2022, one random scoring date each with the label. The
  other half is, on the same date, the company without an event with the closest rolling score of the main model;
  no company is used twice as a comparison.
- **Text.** The latest original 10-K or 10-Q before the scoring date. Up to 12 passages on loan trouble, going-concern
  doubt, cash and rescue plans are picked by a word list, at most 9,000 characters. Names, dates and years are
  masked, because the model may know who failed. On 100 excerpts it is asked to name the company.
- **Answers.** Loan trouble 0-2, talks with lenders 0-1, cash for 12 months 0-2, going-concern doubt 0-2, sale,
  restructuring or bankruptcy considered 0-1. The model is never asked whether the company will fail. The total
  divides each by its maximum and adds them, equal weights.
- **Check.** 30 excerpts are read by hand against the answers, without seeing who failed. The questions may be
  reworded once after a trial on 10 excerpts, before the full run.
- **Rule.** Worth a larger run only if the failed company has the higher total in at least 60% of pairs (ties count half)
  and the 95% interval, resampling pairs, lies above 50%.
- **Reported only:** each answer alone, the text rule for doubt on the same pairs, weights learned by cross-validation,
  the gap in the main score left inside pairs, and pairs ranked in the top 2%, 2-10% and below.
- **After the trial on 10 excerpts** the questions were reworded, once: loans only due soon had been read as defaults,
  and "if" clauses as facts. The trial answers were thrown away. Who failed was not looked at.

**2026-12-22: language model pilot result.** The failed company has the higher total in 60.2% of 300 pairs (54.8 to
65.2), so by the rule a larger run is worth it, by a hair. Two cautions, both looked at afterwards. Signals we already
have (text rule for doubt, remaining gap in the main score) order the pairs right almost as often: adding Qwen's
answers to them gains 1.1 points (-4.1 to 6.2), averaged over 20 splits. And the text rule alone separated pairs
(56.7%) yet added nothing to the 2% list. Hand check of 30 excerpts, read through their key sentences: about nine in
ten single answers right, `doubt` = 1 often wrong. Asked for the company's name on 100 excerpts, Qwen got 1 right.

**2026-12-22: opening the vault, written before it is opened.** Avinash asked for the final test. No score exists for any
scoring date after 2022. The code is first rehearsed on 2021-2022 and must give the scores already stored for
those dates. It then runs once on the vault and refuses to run again. Whatever comes out is reported.

- **The one confirmatory test** is unchanged: red-flag logit minus baseline logit, scoring dates in 2023-2024, main label,
  2% list, whole companies resampled 2,000 times, seed from `config.yaml`. Labels are the corrected ones of 21 December.
- **BF Borgers clients:** firm 5041 signed the company's latest audit report among Form APs filed before 3 May 2024. They
  are taken out of every 2023-2024 date before the lists are made, so they are not in training for 2024 either. A
  check puts them back.
- **Training** follows the rolling tests: refitted at each date on windows closed by then, so 2023 dates are trained on
  2013 to 2021-22 and late 2024 dates also on 2023.
- **The main model, exploratory but fixed in advance:** XGBoost with prices, unchanged settings. The one question asked of
  it is whether prices hold up: its capture minus that of gradient boosting without prices, the model the plan's rule
  deployed. It is said to hold up only if the whole interval is above zero.
- **Prices** for December 2022 to November 2024 come from the same SEC files. The matching of securities to companies is
  rerun over all files into a separate table, so the 2015-2022 results stay as they are.
- **Also reported, without claims of proof:** the other models, capacities, the second label, bankruptcies and defaults apart,
  companies not already flagged, year, size, industry with healthcare shown, calibration, warning time, the extra list
  for small companies, and the plan's checks. The check on dates before 2019 cannot apply here.
- **Left out:** ideas that were tried and not adopted (market value, tuning, wording, 8-K news, quarterly doubt, the
  language model) are not scored on the vault. The break-even cost of the review policy follows separately.

**2026-12-22: the vault was opened, once.** 198 events, 126 BF Borgers clients left out. Results in
`reports/validation/vault.md`.

- **Confirmatory test:** red-flag logit 15.2%, baseline logit 1.5%, difference +13.6 points (8.8 to 18.9). The whole
  interval is above zero, so under the rule above red flags help. The baseline is weak, though: it catches fewer events than
  a random list (6.6%), and the going-concern opinion alone catches 14.6%.
- **Main model, exploratory:** XGBoost with prices 38.9%, gradient boosting without prices 25.8%, +13.1 points (6.3 to
  19.7), so the gain from prices holds up.
- No model, label or setting changes in response to these numbers. Any later idea needs new data to be tested.

**2026-12-22: review policy, written before the run.** The project plan asks for a break-even cost and gives the formula
1/(f x p). It chooses nothing: the 2% capacity, the model and the lists stay as they are. Already known: events caught at
each capacity in both periods, and that 22.9% of listed rows led to distress on 2015-2022 and 24.8% on 2023-2024. Not
known: the same for the last reviews on the list, by band, year or industry.

- **Last reviews.** For a capacity c, the companies ranked between 0.75c and 1.25c on each date. At 2% that is 1.5% to
  2.5%, as in the project plan. The average over the whole list is shown beside them.
- **Break-even.** 1/(f x p) reviews. f is the share of a failure's cost that a review avoids: 1 in the base case, and 0.5,
  0.25 and 0.1, which are examples, not estimates. There is no figure for f or for the cost of a review, so the answer
  stays in reviews, not dollars.
- **Two versions of p**, because one failing company can be listed on several dates in the year before:
  1. *Every review counts:* the share of reviews whose company fails within 12 months. This is the project plan's p.
  2. *Each failure counts once:* only the first review that catches a failure counts, and in the band only failures that
     the shorter list misses. This follows the capture rate. It is stricter: a repeat review saves nothing more.
- **Uncertainty.** 95% intervals resample whole companies with the lists held fixed, 2,000 draws.
- **Also shown:** warning time by capacity, the break-even by year and industry, the extra list for small companies, and a
  second policy that ranks by risk times total liabilities, with the share of failed companies' liabilities it reaches.
- **2023-2024** is read from the scores stored when the vault was opened. Nothing is scored again, and these numbers stand
  beside the 2015-2022 ones without choosing anything.
- **Reasons.** For each company on the 2015-2022 lists the main model is refitted as in the rolling test and its score is
  split into Shapley values, added up over groups of related inputs. The refit must give the stored scores. Four ratios are
  also placed among companies of the same industry one year earlier. There are no reasons for 2023-2024, which would need
  the vault model to be fitted again.

**2026-12-22: review policy result.** Last reviews of the 2% list, 2015-2022: a missed failure must cost more than 9.0 reviews
(7.5 to 11.0) if every review counts and 29.7 (23.0 to 41.1) if each failure counts once. On 2023-2024: 4.8 (3.7 to 6.5) and
11.2 (8.2 to 16.1). The whole list needs 10.6 (9.6 to 11.8) reviews per failure caught on 2015-2022. The refit for the reasons
gave the stored scores. Nothing changes in the model, the lists or the 2% capacity. See `docs/policy.md`.

**2026-12-23: two improvements to the review policy, exploratory, written before the run.** Avinash asked for ideas from
published work. The model, its scores, the 2% capacity and the main list do not change; nothing is adopted without his
decision. Only 2015-2022 is used, and 2023-2024 is not read, because it may not choose a policy. Already known: 2,703 reviews
caught 254 failures, and about 620 of those reviews were of a company that failed within a year, so many are repeats.

- **Rest after a review.** Alert systems suppress repeats for a set time after an alert (Sun et al., arXiv 2609.34473). Here
  a company that was reviewed is left out on the next three scoring dates and the next company takes its place, so each
  company is reviewed at most about once a year. Three dates follows from the measure: a review counts for 12 months. The
  number of reviews per date is unchanged. It helps if the 95% interval of the difference in failures caught lies above zero and
  the difference is positive in 2015-2018 and 2019-2022. Because the measure gives no credit for a second look, a
  gain is likely by construction. So the price is shown too: how long before a failure the last review was. Resting
  for one or two dates, and an early return when the risk has doubled, are reported and decide nothing.
- **Reasons against the rest of the list.** The top reasons now compare a company with the model's average, so they are
  nearly the same for all. Merrick and Taly (arXiv 1909.08128) advise choosing the comparison group on purpose. A second set
  subtracts the average of the companies listed on the same date and names what sets a company apart. It is kept beside the first
  if the most common set of three covers a smaller share of listings. The red flags on file are listed as facts.
- **Loan size.** Altman, Haldeman and Narayanan (1977, quoted in Weiss 1996) put the cost of a missed failure at 70% of the
  amount lent. The break-even is also stated as a loan size: reviews / 0.70, in review costs. Their ratio of 35 to 1 is not
  comparable with ours, because its other side is a loan not made (2%), not a review.

**2026-12-23: result of the two improvements.** With the same 2,703 reviews, resting a reviewed company for three dates catches
59.7% of failures against 48.8% (+10.9 points, 7.6 to 14.4); +13.6 (9.2 to 17.9) in 2015-2018 and +3.1 (-3.0 to 9.2) in
2019-2022. By the rule it helps, but the later gain is small and uncertain, and failures with a review in their last 180
days fall from 228 to 163. Resting for one date, which was for reporting only, gives +6.5 (3.9 to 9.1) with 240 such failures.
Not adopted: Avinash decides. Reasons against the rest of the list: 297 different sets instead of 45, and the most common
covers 12.5% of listings instead of 52.3%, so they are kept beside the first. Loan size: 42 review costs (33 to 59), counting
each failure once.

**2026-12-23: could the 2025 dates confirm the rest of one date?** Avinash asked for that test. Before scoring anything after
2024, its power was checked on 2015-2022 only (`reports/policy/rest.md`). Of 29 runs of three dates in a row, one gave an
interval above zero and 16 caught more failures. With seven dates (April 2025 to August 2026) it is 5 of 25 and 20 of 25. A test on
three dates would almost surely be inconclusive and would use up unseen data, so it was not run. No date after 2024 has been
scored, and the main list is unchanged.

**2026-12-23: the entry above was wrong about the power.** It judged each stretch with a rest list already under way, so companies
reviewed just before the stretch counted as missed by the rest list only. When both lists start without earlier reviews, 30%
of three-date runs and 73% of seven-date runs in 2015-2022 give an interval above zero. `reports/policy/rest.md` is corrected.

**2026-12-23: one test of the rest rule on unseen dates, written before any of them is scored.** Asked for by Avinash.

- **Rule tested:** a company reviewed on one scoring date is left out on the next. It was picked on 2015-2022 after the results
  were seen, so only new dates can confirm it. The model, its settings, the 2% capacity and the reviews per date do not change.
- **Dates:** the seven from 7 April 2025 to 21 August 2026. None has been scored before. They are used once: the code refuses a
  second run, and the scores may not choose anything else later.
- **Scores:** the main model, refitted at each date on windows closed by then, as in the rolling test. That includes 2023-2024 rows
  for training, as in the final test. BF Borgers clients are left out from 2023 on. Prices come from the same SEC files, to
  August 2026. The rehearsal on 2021-2022 gave the stored scores exactly.
- **Start:** both lists start without earlier reviews, as if the policy began in April 2025. The 2023-2024 lists are not used.
- **Failures:** first bankruptcies or defaults up to 30 September 2026, the last day the filings were read, within 365 days after a
  test date. The windows of the last four dates are unfinished. Both lists are judged on the same failures, so this lowers the
  count but favours neither. Failures within reach of a finished window are also shown apart, deciding nothing.
- **Pass rule:** the rule works if the 95% interval of the difference in the share of failures caught (rest minus main list; whole
  companies resampled 2,000 times) lies above zero. If it includes zero, the rule is not confirmed and stays unadopted. If it
  lies below zero, the rule is rejected.
- **If it works:** the rest list is recorded as the recommended review policy. The results of module 6 stay those of the main list.
- **What a pass does not show:** the measure gives no credit for a second look, so the test cannot say what is lost by skipping one.
- **Known gap in the labels, found while checking coverage:** Item 2.04 filings made after a company's forced delisting were never read,
  so the main label can miss a default there. It concerns about 10 companies in 2025-2026 and exists in every year. The labels are
  not changed now; both lists are judged on the same ones.

**2026-12-23: result of the test on unseen dates, run once.** 67 failures, 516 reviews for each list. Rest for one date catches 32
(47.8%), the main list 28 (41.8%): +6.0 points (1.3 to 12.3). By the pass rule it works, and it is the recommended review policy.
63 of the 67 failures are within reach of a finished window (29 against 25 caught).

- **The evidence is thin.** The gain is four companies caught only with the rest and none only without it. An exact sign test,
  not planned and added after the result, gives p = 0.125, so four companies alone would not be convincing. The resampled
  interval clears zero easily when no company is lost. The size of the gain matches 2015-2022 (+6.5).
- Failures reviewed in their last 180 days: 30 with the rest, 28 without.

**2026-12-23: how module 8 is measured, written before any outcome after the ban is examined.** The code was built and checked on
2022 and 2023 only, years that end before the ban. This part stays descriptive, as planned.

- **Clients:** the 113 companies in the universe on 7 April 2024 whose latest audit report, among Form APs filed before 3 May 2024,
  was signed by firm 5041 (114 in the first count; the panel has been rebuilt since). Companies already deregistered or gone are
  out.
- **Comparison companies:** smaller filers whose latest audit report came from a firm with at most 300 issuers that signed for no BF
  Borgers client after the ban, and that never had BF Borgers as auditor. 612 in 2024.
- **Matching:** each client gets the three closest comparison companies in log assets within its Fama-French industry, reused if
  needed. 100 clients have assets on file. Clients are far smaller than other companies, so an unmatched gap would mostly show size.
- **Year:** the 365 days after 3 May. 2022 and 2023 are measured the same way, each with the clients and firms of that day. Nothing
  filed after a year's end counts for that year, so 2024 is not favoured or harmed by being recent.
- **Late:** a 10-K or 10-Q that fell due was not filed within 30 days of its due date (45 days after a quarter, 90 after a fiscal
  year). A report never filed counts as late.
- **Stopped filing ("going dark" above):** no 10-K or 10-Q in the year, or a Form 15 or revocation, without a merger. The wait of 12
  months after a missed due date in the labels is not used, because older years would have had longer to resume.
- **How unusual:** every comparison firm with at least five clients (36 in 2024) is taken in turn as the banned one. The main p-value
  ranks the gap over its standard error, since a gap from few clients is noisier; the plain gap is shown too. The gaps of the two
  ordinary years are shown beside it. With 36 firms the smallest possible p is 0.03.
- **Scores:** the final test left the clients out, so they have no 2023-2024 score. The same model, trained on the same rows without
  them, now scores them. Every other company must get its stored score. No capture rate is computed and nothing is chosen, so the
  final test is not repeated. Dates after 2024 are not used.
- **A warning about the scores:** the ban forced every client to change auditor, which can raise two red flags by itself. A rise in
  score is therefore not evidence of worse health. The flags are shown.
- **Also shown, added today:** how many clients had a report from a new auditor within a year, first bankruptcies and defaults, and
  two checks (five matches; only companies on time the year before).

**2026-12-23: result of module 8, descriptive** (`docs/shock.md`). In the year after the ban 63.2% of matched clients had a report more
than 30 days late, against 43.7% of matched companies: +19.5 points (8.1 to 30.7), p 0.05 by pretend bans. 25.0% stopped filing,
against 15.3%: +9.7 (1.7 to 18.7), p 0.05. Neither gap existed in 2022 or 2023. Scores and the review list hardly moved.

- **Two changes after the first run.** A pretend ban with no gap at all was dropped from the scaled ranking; it now counts as not
  extreme (stopped filing, p from 0.06 to 0.05). The on-time check was repeated for the ordinary years.
