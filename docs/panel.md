# The point-in-time panel (module 4)

`make panel` runs the dbt project in `dbt/` on DuckDB and writes
`data/marts/panel/panel.parquet`: one row per company and scoring date, for every company
that filed a 10-K or 10-Q in the previous 15 months. Dates and thresholds come from the
`panel` section of `config.yaml`. A full build takes about 3 minutes.

Built on 21 December 2026: 437,544 rows over 55 scoring dates (7 April 2013 to 21 August
2026), of which 261,333 are `in_universe`, about 4,750 per date.

## How a row is built

1. **Original filings** (`stg_original_filings`): 10-K, 10-KT, 10-Q and 10-QT from `fsds_sub`.
   Amendments never enter. `prevrpt` is dropped.
2. **Line items** (`int_line_items`): values from the filing itself, consolidated
   (no segments, no co-registrant), in USD, at the filing's period end. Each item takes the
   first tag present in the hierarchy in `dbt/seeds/tag_map.csv`.
3. **Twelve-month flows** (`int_ttm_sources`, `int_filing_values`). A 10-K gives the full year.
   A 10-Q gives last full year + this year to date - the same stretch a year earlier. The
   earlier stretch comes from the original 10-Q of that quarter. If that is missing, it comes
   from the comparative in this 10-Q, and `<item>_ttm_comparative` is set. Both earlier filings
   must have been accepted before this 10-Q.
4. **Values derived from the same filing**: liabilities (reported, else DQC_0004), EBIT
   (operating income, else pretax income + interest expense), working capital.
5. **Scale errors**: a large or accelerated filer with no balance sheet value above $1m
   (DQC_0192) is not used, and the previous filing takes its place. Smaller filers whose assets
   fall 300 to 3,000 times from the previous filing are listed in
   `data/marts/panel/scale_review.parquet` (219 filings) for manual review. They are not removed.
6. **As-of join** (`panel`): each item comes from the latest usable filing that has it,
   accepted strictly before the scoring date, and at most 365 days earlier. Otherwise it stays
   missing. `<item>_carried` marks a value not taken from the latest filing.

## Columns

| Column | Meaning |
|---|---|
| `scoring_date`, `cik` | Key |
| `name`, `sic`, `countryba`, `afs` | As filed in the latest original filing before the date |
| `ff12`, `ff12_name` | Fama-French 12 industry from the SIC as filed (Money = 11 is outside the universe) |
| `has_financial_data`, `is_us`, `is_financial`, `in_universe` | Universe rules that need only filing data |
| `last_report_date`, `days_since_last_filing`, `reports_in_window` | From the EDGAR index, so filings without XBRL count |
| `latest_adsh`, `latest_form`, `fiscal_quarter`, `latest_period`, `latest_accepted`, `days_since_financials` | Latest original filing with financial data |
| `assets`, `liabilities`, `equity`, `cur_assets`, `cur_liab`, `working_capital`, `cash`, `retained`, `lease_rou` | Balance sheet |
| `revenue_ttm`, `op_income_ttm`, `ebit_ttm`, `pretax_income_ttm`, `interest_expense_ttm`, `net_income_ttm`, `op_cash_ttm`, `dna_ttm` | Last twelve months |
| `<item>_carried`, `<item>_ttm_comparative`, `liabilities_derived`, `ebit_derived` | Flags |
| `max_source_accepted`, `min_source_accepted` | Newest and oldest filing used, for the point-in-time test |

## Not in the panel

- **Distress events, exits and red flags** (module 5). The at-risk set also drops companies
  after a distress event or an exit, so filter on those once module 5 exists.
- **Shells, ABS issuers and funds** are excluded here only through SIC 6000-6999 (6770 blank
  checks, 6189 ABS, 67xx funds). A shell with another SIC code stays in.
- **Clipping and median fills** need the training period, so they happen in module 6.

## Coverage, share of `in_universe` rows

| Item | 2013 | 2019 | 2026 |
|---|---|---|---|
| Assets | 95.2 | 95.1 | 96.6 |
| Liabilities | 95.5 | 95.5 | 96.6 |
| Working capital | 90.1 | 91.7 | 89.8 |
| Retained earnings | 90.9 | 91.5 | 94.6 |
| Revenue, 12 months | 76.8 | 82.5 | 79.5 |
| EBIT, 12 months | 79.5 | 86.7 | 86.8 |
| Net income, 12 months | 88.8 | 92.4 | 94.4 |
| Operating cash flow, 12 months | 88.2 | 92.1 | 94.4 |

Missing revenue is mostly companies with none. Liabilities are derived for 31% of rows in
2013, falling to 13% in 2026.

## Fiscal-year artefact check

`python -m src.panel.artefact_check` (also run by `make panel`) trains a classifier to
predict the scoring date's year from the features, testing on companies it never saw, and
writes `reports/panel/fiscal_year_check.md`. The strongest year marker is the operating lease
asset (`lease_rou`), which exists only from 2019 under ASC 842: keep it out of the models, as
the analysis plan's lease limitation already implies.

## Tests

- `dbt/tests/`: one row per company and date; nothing accepted on or after the scoring date;
  no value older than 365 days; no amendment, directly or in a TTM sum; TTM sources earlier,
  same company and right periods; line items from their own filing; tag map and item lists agree.
- `tests/panel/test_panel.py`: runs dbt on hand-made filings and checks the TTM arithmetic, the
  restated-comparative rule, amendments, a filing accepted on the scoring date, carried values,
  derived liabilities and the universe.
