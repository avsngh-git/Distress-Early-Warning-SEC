# Brief: which companies should we review this quarter?

**For:** the head of an early-warning team that watches US public companies for signs of
bankruptcy or default. The team is hypothetical; the filings and companies are real.

**Written on 20 December 2026, before any model was built.** It is kept as it was, apart from the notes in
brackets. The results are in the [README](../README.md).

## The decision

Four times a year, the team chooses which companies to examine closely. It has time for 2% of them:
about 76 of roughly 3,800 companies each time. Today's question is which 76.

Picking badly costs something either way. A missed company fails without warning, and a healthy one
uses up a review that another company needed.

## What the tool gives the team

- **A ranked list** on 7 April, 22 May, 21 August and 21 November, shortly after the usual filing
  deadlines. It uses only what was public before that day.
- **Reasons for each name**, such as heavy losses or a late filing, so an analyst knows where to start.
- **A view of other budgets**, from 0.5% to 10%, showing how many failures each would catch.

The tool decides who gets looked at first. The analyst still decides what to conclude.

## What we want to learn

Do warning signs in how a company reports, such as late filings or an auditor resigning, catch
failures that ordinary financial ratios miss?

## How we will judge it

| Measure | Meaning |
|---|---|
| **Main: capture rate** | Share of failing companies that were on the list in the 12 months before they failed. We compare the model with warning signs against the same model without them |
| Warning time | How long before the failure a company first appeared on the list |
| Break-even cost | How many reviews a missed failure must be worth before the last reviews on the list pay off |

A failure is a first bankruptcy or a genuine default on debt. Forced removal from a stock exchange is
counted in a second version.

**A good capture rate is not enough.** These must hold too:

- The list never exceeds 2% of companies on any date.
- Results hold across industries and company sizes, not only for small companies.
- The predicted risks match what happens: of companies given a 5% risk, about 5% fail.
- The tool finds companies that are not already obvious, meaning no going-concern warning and more
  assets than debts.

## What it cannot do

- **Prove small gains.** With about 199 failures in the final test, it can reliably detect an
  improvement of about 6 percentage points. A smaller one would probably be missed.
- **See market signals.** It uses company filings, not share prices. [Share prices were added on 22 December 2026.]
- **Cover banks, insurers or foreign companies.**
- **Explain why a company fails**, or estimate how much money would be lost.
- **Speak for a lender's own customers.** Public companies show that the method works, nothing more.

## Next

[All of this is done.]

Build the dataset of what was known on each date, then confirm the failure labels, then fit the models.
The final test on 2023-2024 is run once. The exact rules are in [ANALYSIS_PLAN.md](../ANALYSIS_PLAN.md).
