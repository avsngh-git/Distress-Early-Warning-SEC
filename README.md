# Which companies should we review this quarter?

An early-warning model for bankruptcies and defaults of US public companies, built only from free public data.
Four times a year it ranks about 4,000 companies and picks the 2% an analyst should look at first, about 80 names.

**On 2023-2024, held back for one final test, the list caught 38.9% of the companies that failed in the next 12 months**
(95% interval 32.2% to 45.5%). A random list of the same length caught 6.6%.

![Share of companies that went bankrupt or defaulted in the five years after a scoring date, by risk band](reports/validation/survival_by_band.png)

*Scoring dates 2015 to 2022, followed to the end of 2022. Shaded areas are 95% intervals. After five years 43.7% of the listed companies had gone
bankrupt or defaulted, against 2.5% of the companies the model ranked in the bottom 80%.*

**Contents:** [The problem](#the-problem) · [How it works](#how-it-works) · [Results](#results) · [Using the list](#using-the-list) ·
[When an audit firm is banned](#when-an-audit-firm-is-banned) · [Limits](#limits) · [Run it](#run-it) · [Documents](#documents)

## The problem

A lender, investor or supplier follows thousands of companies but has time to look closely at only a few. A missed company fails without warning. A
healthy one on the list uses up a review that another company needed. So the question is not "will this company fail?" but **"which 2% should we look
at now?"**

Failures are rare: about 1.3% of companies have a first bankruptcy or default in the next 12 months. A model that always says "no failure" is
right almost every time and useless. That is why results here are given as the **capture rate**: of the companies that failed, the share that
had been on the list in the 12 months before.

The project also asks a research question: do warning signs in *how* a company reports, such as late filings or an auditor resigning, catch
failures that financial ratios miss?

The team and its budget of 2% are made up. The filings, companies and failures are real. The decision is described in the
[one-page brief](docs/brief.md).

## How it works

```mermaid
flowchart LR
    A[SEC filings and<br/>share prices] --> B[What was known<br/>on each date]
    A --> C[Failures, confirmed<br/>by reading]
    B --> D[Model ranks<br/>every company]
    C --> D
    D --> E[Riskiest 2%<br/>go on the list]
    E --> F[Check who failed in<br/>the next 12 months]
```

### 1. Collect the data

| Source | Used for |
|---|---|
| SEC Financial Statement Data Sets, from 2009 | Balance sheets, profits and cash flows as first reported |
| SEC EDGAR filing index and filing texts | Who filed what and when, red flags, bankruptcies and defaults |
| SEC fails-to-deliver files | Share prices, which these files carry on days with failed trades |
| Audit firm records of the PCAOB, the US audit regulator | Which audit firm each company used |

### 2. Rebuild what was known on each date

The scoring dates are 7 April, 22 May, 21 August and 21 November, shortly after the usual filing deadlines. For each one, a company is described using
only filings the SEC had accepted **before** that day. Later corrections are ignored, because nobody could have seen them. Automated tests check this.
The result is [the panel](docs/panel.md): 55 dates from 2013 to 2026.

### 3. Confirm the failures

A failure is a company's first bankruptcy or default. The form that announces one is not enough: a bankruptcy notice can be about a subsidiary, and
a default notice can be a routine repayment. Claude read the filings, and each verdict [is kept in the repository](labels/README.md).
Avinash labelled 100 default notices by hand without seeing Claude's answers. Where both decided, they agreed on 83 of 83; the
other 17 were unclear to at least one of them. The rules are in [docs/labels.md](docs/labels.md).

### 4. Score every company

The model is XGBoost, which combines many small decision trees. Its inputs are:

- **Financial ratios:** profit, debt, working capital, past losses, operating income and sales, each compared with total assets
- **Background:** size, industry, and how old the latest filing is
- **Six red flags:** a restatement, an auditor resigning, an auditor dismissed, a late filing, an amended annual report, and an auditor's doubt that the company can
  continue
- **Nine share price inputs,** such as how far the price has fallen. Companies without a price are scored without them

### 5. Test it without looking ahead

For each date, the model learns only from outcomes already known by then, and then ranks the companies of that day. The rules were written into the
[analysis plan](ANALYSIS_PLAN.md) first, and every later change is dated there.

| Period | Role |
|---|---|
| 2015-2022 | Rolling tests, used to choose the model |
| 2023-2024 | Final test, run once after the model was fixed |
| April 2025 to August 2026 | One test of the rule for skipping reviewed companies |

## Results

| Failures caught by a 2% list | 2015-2022 (521 failures) | 2023-2024, final test (198 failures) |
|---|---|---|
| **Main model: XGBoost with filings and share prices** | **48.8%** | **38.9%** |
| Same inputs without share prices (gradient boosting) | 33.4% | 25.8% |
| Ohlson's 1980 score, refitted | 21.7% | 19.2% |
| Logit with financial ratios and red flags | 20.0% | 15.2% |
| Logit with financial ratios only | 8.3% | 1.5% |

- **The planned test:** do red flags add to financial ratios? Yes: +13.6 points (8.8 to 18.9) in the final test. The ratios alone are a weak model,
  though. On top of gradient boosting the same flags added almost nothing in 2015-2022 (+0.6, -1.6 to 2.8).
- **Share prices help most:** +13.1 points (6.3 to 19.7) in the final test.
- **Most listed companies do not fail within a year.** About one in four did in the final test.
- **Warning time:** half of the caught companies were first listed at least 172 days before they failed.

**What did not help enough to be used:** market value, automatic tuning, more ratios and trends, wording of annual reports, quarterly going-concern
doubt, news filings, and a small language model reading the reports. Each test is described in [docs/models.md](docs/models.md).

### What became of listed companies

![What happened to companies on the 2% list over five years: bankrupt or in default, went dark, merged, or still filing](reports/validation/survival_outcomes.png)

| Years after listing | Bankrupt or in default | Went dark | Merged | Still filing |
|---|---|---|---|---|
| 1 | 22.8% | 5.4% | 2.8% | 69.0% |
| 3 | 37.8% | 11.0% | 6.6% | 44.6% |
| 5 | 43.7% | 14.0% | 9.3% | 33.0% |

"Went dark" means the company stopped filing reports without a merger. A company is counted at every date it was listed. Counted once, from its first
listing, 36.2% had failed after five years. More in [the survival report](reports/validation/survival.md).

## Using the list

- **When it pays off:** in 2015-2022 the last names on the list were worth reviewing if a missed failure costs more than about 9 reviews. If each
  failure counts only once, it is about 30. This supposes that a review in time avoids the whole cost.
- **Skip a company for one date after its review.** The free places go to other companies. On seven dates from April 2025 to August 2026, never scored
  before, this caught 47.8% of 67 failures instead of 41.8% (+6.0 points, 1.3 to 12.3). Only four companies make that difference.
- **Reasons come with each name,** such as high debts or a falling share price, so an analyst knows where to start.

More in [docs/policy.md](docs/policy.md).

## When an audit firm is banned

On 3 May 2024 the SEC barred the audit firm BF Borgers. In the year after, its clients filed late and stopped filing more often than
companies of similar size and industry with other small audit firms. In 2022 and 2023 there was no clear gap.

| Year after 3 May 2024 | Clients | Similar companies | Gap in points (95% interval) |
|---|---|---|---|
| A report more than 30 days late | 63.2% | 43.7% | +19.5 (8.1 to 30.7) |
| Stopped filing | 25.0% | 15.3% | +9.7 (1.7 to 18.7) |

This does not prove that the ban caused the gap: only 113 clients could be studied, and a new auditor had to redo work first. Their risk
scores hardly moved. More in [docs/shock.md](docs/shock.md).

## Limits

- **Who is covered:** US non-financial companies that file with the SEC. Banks, insurers and foreign filers are left out.
- **Very small companies are hard:** in 2015-2022 the main list caught 4.9% of failures among companies with under $10m of assets.
- **Some failures are missing.** Default notices filed after a company was forced off its exchange were not read, and a few bankruptcies may not have been
  found. Avinash checked samples of the default and going-concern readings, but not the bankruptcy readings.
- **The highest scores are too high.** In the final test the model expected 31.5% of listed companies to fail within a year, and 24.7% did.
- **Some choices came late.** Share prices, XGBoost and the skipping rule were added after the 2015-2022 results had been seen. The later periods are
  the fair test of them.
- The model ranks risk. It does not explain why a company fails, and it is not investment advice.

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

Run the `python` line inside the `distress-ew` environment. `make policy` and `make shock` also need the stored final-test scores, which are not in the
repository.

## Documents

Start with the brief, then the models page.

| Read | For |
|---|---|
| [Brief](docs/brief.md) | The decision this supports, in one page. Written before there were results |
| [Models and evaluation](docs/models.md) | Every model, the experiments that did and did not help, and the final test |
| [Review policy](docs/policy.md) | Break-even costs, reasons for each name, and the skipping rule |
| [BF Borgers](docs/shock.md) | Clients of the banned audit firm, and who they are compared with |
| [Labels](docs/labels.md) | How bankruptcies, defaults, exits and red flags are decided |
| [Panel](docs/panel.md) | How "what was known on the day" is built and tested |
| [Data dictionary](docs/data_dictionary.md) | The source tables and their traps |
| [Method sources](docs/method_sources.md) | The published source for each method |
| [Analysis plan](ANALYSIS_PLAN.md) | The rules, and every change to them with its date |
| [Result tables](reports/validation) | Full output of every test |

| Folder | Holds |
|---|---|
| `src/` | Python code, one folder per step |
| `dbt/` | The data models that build the panel and labels, run on DuckDB |
| `labels/` | Every reading and hand label |
| `notebooks/` | Early exploration, kept as a record |
| `reports/` | Results and charts |
| `tests/` | Automated tests |

Licensed under [Apache 2.0](LICENSE).
