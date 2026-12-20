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
