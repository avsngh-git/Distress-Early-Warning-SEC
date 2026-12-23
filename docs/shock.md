# BF Borgers clients after the ban (module 8)

On 3 May 2024 the SEC barred the audit firm BF Borgers. Reports filed from that day on could not include its work
([staff statement](https://www.sec.gov/newsroom/speeches-statements/staff-statement-borgers-05032024), read), so every client
needed a new auditor at once. This page describes what followed. It does not prove the ban caused it: there are too few clients
for that, as decided before any outcome was seen.

`make shock` runs it. Full tables: `reports/shock/shock.md`. Method: `ANALYSIS_PLAN.md`, 23 December 2026.

## Who is compared

113 clients in the universe in April 2024. They are very small, so each of the 100 with assets on file is matched to the three
comparison companies closest in assets in its industry. These are clients of other small audit firms that took on no BF Borgers
client. The two groups had similar losses, revenue, equity and going-concern doubts before the ban. Clients are still
somewhat smaller, and fewer of them had filed late the year before (26% against 36%).

## What happened in the year after

| | Clients | Matched companies | Gap in points (95% interval) | Gap in 2022 | Gap in 2023 | p, pretend bans |
|---|---|---|---|---|---|---|
| A report more than 30 days late | 63.2% | 43.7% | +19.5 (8.1 to 30.7) | +2.9 | -5.9 | 0.05 |
| Stopped filing | 25.0% | 15.3% | +9.7 (1.7 to 18.7) | +2.6 | +1.2 | 0.05 |

- **Clients filed late and stopped filing more often than similar companies.** In 2022 and 2023 there was no such gap.
- **How unusual:** p says how often pretending that another small audit firm had been banned gives a gap as large, relative to its
  noise. One of 36 firms does, for each outcome. By the plain size of the gap it is less unusual (0.24 and 0.49),
  because firms with few clients give large gaps by chance.
- **Companies with no late report the year before:** 56.9% of these clients then filed late, against 14.9% of their matches. For
  stopping it is 17.9% against 3.0%. In the ordinary years these gaps were near zero or below it.
- **New auditor:** 55 of 113 clients (49%) had an audit report signed by another firm within a year.
- **Failures:** 4 of 105 clients at risk had a first bankruptcy or default (3.8%), against 15 of 556 comparison companies (2.7%). Too
  few to compare.

## Risk scores and the review list

- **The scores hardly moved.** Clients rose 3.7 percentile points from April to November 2024 while matched companies fell 0.6, a gap
  of 4.2 (1.1 to 7.5). In May and August the gap was not clear. The same date showed +2.1 in 2022 and -0.1 in 2023.
- **Few clients were on the 2% list:** 2 in April, 1 in May, 4 in August and 1 in November 2024.
- **A rise is not evidence of worse health.** The ban forced a change of auditor, and 76% of clients had the "auditor dismissed" flag
  by August, against 13% of comparison companies. Late-filing flags rose from 51% to 80%.
- The model looks for bankruptcies and defaults. It was not built to foresee companies that stop filing.

## Limits

- One banned firm, 36 pretend bans: the smallest possible p is 0.03, so 0.05 is close to the strongest this design can show.
- Being late is partly built into the ban: a new auditor had to redo work before a report could be filed. Late filing shows
  disruption, not hidden distress.
- 13 clients without assets on file are not matched. Without matching, all 113 clients give the same direction (29.2% stopped
  filing, against 14.4%).
- Companies chose BF Borgers. Matching covers size and industry, not why they did.
- "Stopped filing" is judged after one year; some companies may have come back since.
