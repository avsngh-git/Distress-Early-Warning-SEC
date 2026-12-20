# Data dictionary: staged tables

`make data` builds these Parquet tables in `data/staged` from the raw files listed in
`manifests/`. Row counts per table are in `manifests/staged_row_counts.csv`. Staging sets
types and, where noted, filters by form. It does not clean: data-quality decisions are made
in module 2.

## How the tables join

| From | To | Key |
|---|---|---|
| `fsds_num`, `fsds_pre` | `fsds_sub` | `adsh` |
| `fsds_num`, `fsds_pre` | `fsds_tag` | `tag`, `version`, `source_quarter` |
| `fsds_sub` | `edgar_index`, `submissions_filings` | `adsh` = `accession` |
| `pcaob_form_ap` | all others | `issuer_cik` = `cik` |

## fsds_sub, fsds_num, fsds_tag, fsds_pre

SEC Financial Statement Data Sets, one Parquet file per quarter. All source columns are kept,
plus `source_quarter`. The SEC's own description of every column is in
`data/raw/fsds/documentation.pdf`. The columns this project relies on:

| Table | Column | Type | Meaning |
|---|---|---|---|
| sub | `adsh` | text | Accession number, one row per filing |
| sub | `cik`, `name`, `sic` | int, text, int | Company as recorded **at the filing date** |
| sub | `afs` | text | Filer status: 1-LAF large accelerated, 2-ACC accelerated, 3-SRA smaller reporting accelerated, 4-NON non-accelerated, 5-SML smaller reporting; null if not assigned |
| sub | `form`, `period`, `fy`, `fp` | | Form type, balance sheet date, fiscal year, fiscal period |
| sub | `filed`, `accepted` | date, timestamp | Filing date and EDGAR acceptance time, **US Eastern** |
| sub | `prevrpt` | int | 1 if the filing was **later** amended. Future information: never a feature |
| sub | `nciks`, `aciks` | int, text | Number of co-registrants and their CIKs |
| num | `tag`, `version` | text | Line item. `version` is the taxonomy, or the accession number for a custom tag |
| num | `ddate`, `qtrs` | date, int | Period end, and length in quarters (0 = point in time) |
| num | `uom`, `value` | text, double | Unit and unscaled value |
| num | `segments`, `coreg` | text | Both null for the consolidated company total |
| tag | `custom`, `abstract`, `iord`, `crdr` | | Custom tag flag, non-numeric flag, instant or duration, credit or debit |
| pre | `stmt`, `report`, `line`, `plabel` | | Statement (BS, IS, CF, EQ, CI, SI, UN), position and label as shown |

Traps:
- `period` and `ddate` are rounded to the nearest month-end.
- A filing also reports prior-period values. Select the current period with `ddate` and `qtrs`.
- `accepted` is rounded to the minute.
- A few filings report thousands as if they were dollars (for example Liberator Medical, 10-K filed
  in 2013). Assets then seem to fall about 1,000 times. See `notebooks/02_data_exploration.ipynb`.
- 10-Q cash flow is year-to-date (3, 6 or 9 months), not quarterly. Check `qtrs` before comparing.
- Total minus equity overstates liabilities when redeemable preferred stock or minority stakes sit
  between the two (`TemporaryEquity*`, `RedeemableNoncontrollingInterest*` tags).
- Some filed 10-Ks are absent here. Use `edgar_index` to decide whether a company filed. See
  `notebooks/03_joining_sources.ipynb`.
- Four filings in 2013 Q1 (1,953 rows of `fsds_num`) have no row in `fsds_sub`; the gap is in
  the SEC's file. An inner join drops them.
- 2009 Q1 is an empty file at the source, and 2009-2010 hold few filings (XBRL phase-in).

## edgar_index

EDGAR quarterly master indexes, filtered to the forms in `config.yaml` and their amendments.

| Column | Type | Meaning |
|---|---|---|
| `cik`, `company` | int, text | Entity the filing is listed under |
| `form` | text | Form type |
| `filing_date` | date | Filing date |
| `accession`, `filename` | text | Accession number and path on sec.gov |

Traps:
- A filing with several entities has one row per entity. A Form 25-NSE is listed under both
  the exchange and the issuer. Count distinct `accession`, not rows.
- `15-12B` stops in June 2022 and `15-12G` rises at the same time. Treat all Form 15 types
  together; never use one of them alone as a trend.

## submissions_filings, submissions_companies

EDGAR submissions bulk file, including the overflow files that hold older filings. Filings
have the same form filter as `edgar_index`.

| Table | Column | Type | Meaning |
|---|---|---|---|
| filings | `cik`, `accession`, `form` | int, text, text | Filing |
| filings | `filing_date`, `report_date` | date | Filing date; period or event date |
| filings | `acceptance_raw` | text | Acceptance time exactly as the SEC gives it, **UTC** |
| filings | `items` | text | 8-K item numbers, comma separated |
| filings | `primary_document` | text | Main document file name |
| companies | `sic_current`, `name`, `category`, ... | text | Company details **as of the snapshot** |

Traps:
- `submissions_companies` describes companies today. Use `fsds_sub` for history.
- `acceptance_raw` is UTC and `fsds_sub.accepted` is US Eastern. For the same filing they
  differ by 4 or 5 hours, depending on daylight saving. Convert to one time zone before any
  as-of join.
- For 13 companies, some or all `acceptance_raw` values are really US Eastern despite the `Z`
  suffix (366 of the 10-K, 10-Q and other filings that can be checked against `fsds_sub`).
  Reading them as UTC makes a filing look 4 to 5 hours too early, which could leak future
  information. Use `fsds_sub.accepted` where it exists. For other forms, such as 8-Ks, read
  the value as Eastern for these CIKs, which can only make a filing look later: 80424, 95572,
  354963, 828944, 849145, 1049502, 1234006, 1289308, 1512673, 1668397, 1938569, 2012383,
  2028935.
- The bulk file includes SEC test accounts (for example "EDGAR Test Co 1"). From 2009 to
  2026 Q3, 42,689 rows from 66 CIKs are not in `edgar_index`, most of them in 2019, 2024 and
  2025. Keep only filings whose `accession` is in `edgar_index`; counting without this
  filter inflates 8-K and amendment counts.
- 31 (`cik`, `accession`) pairs are repeated. Deduplicate before joining.
- The snapshot runs past the last index quarter, so the newest filings are not in
  `edgar_index` yet.

## pcaob_form_ap

PCAOB Form AP filings, from 2017 onward. All source columns except signers' phone numbers and
email addresses.

| Column | Type | Meaning |
|---|---|---|
| `form_filing_id` | text | One row per Form AP filing |
| `firm_id`, `firm_name` | int, text | Audit firm. BF Borgers is firm 5041 |
| `issuer_cik`, `issuer_name` | int, text | Audited company; CIK is sometimes missing |
| `audit_report_type` | text | Operating issuer, investment company or employee benefit plan |
| `audit_report_date`, `fiscal_period_end_date` | date | Audit report date and period audited |
| `filing_date` | timestamp | When the Form AP was filed, which is after the audit report |
| `latest_form_ap_filing`, `amends_firm_form_id` | text | Amendment tracking |

Traps:
- `fiscal_period_end_date` is exact but `fsds_sub.period` is rounded to a month-end. Match within
  20 days: an exact match finds 91% of 10-Ks, the tolerance 98%.
- A year can have a later report by a second firm. Use only forms filed before the scoring date.

## sic_codes

SEC list of industry codes: `sic`, `office` (reviewing office), `title`.

## Raw only

`data/raw/form25nse/`: one text file per Form 25-NSE filing, listed in
`manifests/form25nse.csv`. Parsed in module 5 for the Rule 12d2-2 paragraph.
