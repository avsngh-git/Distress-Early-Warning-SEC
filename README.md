# Which companies should we review this quarter?

An early-warning model for bankruptcies and defaults of US public companies, built only from free public SEC filings.
Four times a year it ranks about 4,000 companies and picks the 2% an analyst should look at first, about 80 names.

**On 2023-2024, held back for one final test, the list caught 38.9% of the companies that failed in the next 12 months**
(95% interval 32.2% to 45.5%). A random list of the same length caught 6.6%.

![Share of companies that went bankrupt or defaulted in the five years after a scoring date, by risk band](reports/validation/survival_by_band.png)

*Scoring dates 2015 to 2022, followed to the end of 2022. Shaded areas are 95% intervals. After five years 43.7% of the listed companies had gone
bankrupt or defaulted, against 2.5% of the companies the model ranked in the bottom 80%.*

## Results

"Caught" means the company was on the 2% list at some date in the 12 months before its first bankruptcy or default.

| | 2015-2022 (521 failures) | 2023-2024, final test (198 failures) |
|---|---|---|
| **Main model: XGBoost with filings and share prices** | **48.8%** | **38.9%** |
| Same inputs without share prices (gradient boosting) | 33.4% | 25.8% |
| Ohlson's 1980 score, refitted | 21.7% | 19.2% |
| Logit with financial ratios and red flags | 20.0% | 15.2% |
| Logit with financial ratios only | 8.3% | 1.5% |

- **The planned test:** do red flags, such as late filings or an auditor resigning, add to financial ratios? Yes: +13.6 points (8.8 to 18.9) in
  the final test. The ratios alone are a weak model, though. On top of gradient boosting the same flags added
  almost nothing in 2015-2022 (+0.6, -1.6 to 2.8).
- **Share prices help most:** +13.1 points (6.3 to 19.7) in the final test.
- **Most listed companies do not fail within a year.** About one in four did in the final test.
- **Warning time:** half of the caught companies were first listed at least 172 days before they failed.

### What became of listed companies

![What happened to companies on the 2% list over five years: bankrupt or in default, went dark, merged, or still filing](reports/validation/survival_outcomes.png)

| Years after listing | Bankrupt or in default | Went dark | Merged | Still filing |
|---|---|---|---|---|
| 1 | 22.8% | 5.4% | 2.8% | 69.0% |
| 3 | 37.8% | 11.0% | 6.6% | 44.6% |
| 5 | 43.7% | 14.0% | 9.3% | 33.0% |

"Went dark" means the company stopped filing reports without a merger. A company is counted at every date it was listed. Counted once, from its first
listing, 36.2% had failed after five years. More in [the survival report](reports/validation/survival.md).

### Using the list

- **When it pays off:** in 2015-2022 the last names on the list were worth reviewing if a missed failure costs more than about 9 reviews. If each
  failure counts only once, it is about 30.
- **Skip a company for one date after its review.** The free places go to other companies. On seven dates from April 2025 to August 2026, never scored
  before, this caught 47.8% of 67 failures instead of 41.8% (+6.0 points, 1.3 to 12.3). Only four companies make that difference.

### When an audit firm is banned

On 3 May 2024 the SEC barred the audit firm BF Borgers. In the year after, its clients filed late and stopped filing more often than
companies of similar size and industry with other small audit firms. In 2022 and 2023 there was no clear gap.

| Year after 3 May 2024 | Clients | Similar companies | Gap in points (95% interval) |
|---|---|---|---|
| A report more than 30 days late | 63.2% | 43.7% | +19.5 (8.1 to 30.7) |
| Stopped filing | 25.0% | 15.3% | +9.7 (1.7 to 18.7) |

This does not prove that the ban caused the gap: only 113 clients could be studied, and a new auditor had to redo work first. Their risk
scores hardly moved. More in [`docs/shock.md`](docs/shock.md).

## How it works

1. **What was known on the day.** Each company is described using only filings the SEC had accepted before the scoring date: 7 April, 22 May,
   21 August and 21 November.
2. **Failures are read, not assumed.** A bankruptcy or default notice can concern a subsidiary or a routine repayment. Claude read the filings, and each
   verdict is kept in [`labels/`](labels/README.md).
3. **Inputs:** financial ratios, size, industry, six red flags, and share prices from the SEC's fails-to-deliver files.
4. **Tests move forward in time.** The model is refitted at each date on outcomes already known by then.
5. **Rules came first.** [`ANALYSIS_PLAN.md`](ANALYSIS_PLAN.md) records the rules and every later change, with dates. The final test ran once.

## Limits

- It covers US non-financial companies that file with the SEC. Banks, insurers and foreign filers are left out.
- **Very small companies are hard:** in 2015-2022 the main list caught 4.9% of failures among companies with under $10m of assets.
- Share prices, XGBoost and the resting rule were added after the 2015-2022 results had been seen. The later periods are the fair test of them.
- The model ranks risk. It does not explain why a company fails, and it is not investment advice.
- Avinash checked samples of the default and going-concern readings by hand, but not the bankruptcy readings.

## Run it

You need conda, and a name and contact email in `.env` (copy `.env.example`), because the SEC asks automated clients to identify themselves.
An NVIDIA GPU is optional: set `models.device` to `cpu` in `config.yaml` without one, and scores shift slightly.

```
make setup                    # create the environment
make data                     # download the SEC and PCAOB files
make panel                    # what was known about each company on each date
python -m src.labels.fetch    # filing texts, about 2 hours, resumable
make labels                   # failures, exits and red flags
make prices                   # share prices
make models                   # rolling tests, 2015-2022
make survival                 # the two charts above
make test
```

Run the `python` line inside the `distress-ew` environment. `make policy` and `make shock` also need the stored final-test scores, which are not in the repository.

## Find your way around

| Read | For |
|---|---|
| [`docs/brief.md`](docs/brief.md) | The decision this supports, in one page. Written before there were results |
| [`docs/models.md`](docs/models.md) | Models, experiments that did and did not help, and the final test |
| [`docs/policy.md`](docs/policy.md) | Break-even costs, reasons for each name, and the resting rule |
| [`docs/shock.md`](docs/shock.md) | Clients of BF Borgers after the ban |
| [`docs/labels.md`](docs/labels.md), [`docs/panel.md`](docs/panel.md) | How failures and company data are built |
| [`docs/method_sources.md`](docs/method_sources.md) | Published source for each method |
| [`reports/validation/`](reports/validation) | Full result tables |

Code is in `src/`, the data models in `dbt/`, early exploration in `notebooks/`. Still to come: a project website.

Licensed under [Apache 2.0](LICENSE).
