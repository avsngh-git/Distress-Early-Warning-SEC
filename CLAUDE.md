# Distress Early Warning (SEC)

Which 2% of US public companies should an analyst review each quarter? A 12-month
corporate-distress model built from point-in-time SEC filings, then stress-tested on the
SEC's May 2024 ban of the audit firm BF Borgers.

Full plan (source of truth for definitions): https://claude.ai/artifact/GEXygTiWrM7HGgccusyJzS
It is a Claude Doc: read it with the Claude Docs connector. If this file and the plan
disagree, say so and ask; don't silently pick one.

## Status

Modules 1 to 8 are done (`docs/models.md`, `docs/policy.md`, `docs/shock.md`). Next: **9, README and Quarto site**. Update this line when a module is done.

Nothing in modules 3-9 starts until modules 1 and 2 are done.

| # | Module | Command | Code |
|---|---|---|---|
| 1 | Data acquisition | `make data` | `src/ingest` |
| 2 | Exploration | `make eda` | `src/eda` |
| 3 | `docs/brief.md` and `ANALYSIS_PLAN.md` | none | |
| 4 | Point-in-time panel (dbt + DuckDB) | `make panel` | `dbt/` |
| 5 | Labels and red flags | `make labels` | `src/labels` |
| 6 | Models and evaluation | `make models` | `src/models` |
| 7 | Review policy | `make policy` | `src/policy` |
| 8 | BF Borgers shock | `make shock` | `src/shock` |
| 9 | README and Quarto site | `make report` | `site/` |

Only the targets for modules 1, 2 and 4 to 8 exist so far. Each module reads the previous module's Parquet
and has its own tests. Dates, thresholds and dataset versions live in `config.yaml`,
never in code.

## Commands

- `make setup`: create or update the `distress-ew` conda environment (`environment.yml`;
  Python packages pinned in `requirements.txt`). Every target runs in it through `conda run`
- `make data`: download, then stage everything (resumable, safe to re-run)
- `make eda`: fetch sample filing texts, then re-run the exploration notebook (about 2 minutes)
- `make panel`: build the point-in-time panel with dbt (about 3 minutes); see `docs/panel.md`
- `make labels`: build labels, exits and red flags from the downloaded texts and the readings
  in `labels/`; see `docs/labels.md`. Download the texts first with `python -m src.labels.fetch`
- `make models`: rolling 2015-2022 tests of every model; never reads the vault. See `docs/models.md`.
  The main model is XGBoost on the GPU (`models.device` in `config.yaml`; set `cpu` without one)
- `make prices`: share prices from SEC fails-to-deliver files (`src/prices`); run before `make models`
- `make policy`: break-even cost of the reviews and reasons for each name (about 5 minutes, after
  `make models`); see `docs/policy.md`. Reads the stored vault scores, scores nothing there
- `make survival`: distress over five years by risk band, with charts; run after `make models`
- `make tune`, `make errors`, `make features`, `make price-test`, `make unpriced`,
  `make financing`, `make small-list`, `make wording`, `make market`, `make last-inputs`:
  exploratory tuning check, missed events, new inputs, prices, companies without one, 10-K wording, market value,
  quarterly going-concern doubt and 8-K news
- `make test`, `make lint`

## Hard rules

These protect the validity of the results. Don't relax one without asking.

**Analysis order**
- Until `ANALYSIS_PLAN.md` is committed, never relate a feature to later distress and never
  look at post-ban outcomes of BF Borgers clients. Distributions, coverage and label counts
  are fine.
- The vault (scoring dates in 2023-2024) was opened once, on 22 December 2026 (`src/models/vault.py`,
  `reports/validation/vault.md`). Never rerun it, and never choose a model, input or setting by it.
- The scoring dates from April 2025 to August 2026 were scored once, on 23 December 2026, to test the rest rule
  (`src/policy/confirm.py`, `reports/policy/confirm.md`). Never rerun it, and never choose anything else by it.
- Report results as they come out. Small or null effects are acceptable.

**No future information**
- Features use only filings with an EDGAR acceptance timestamp strictly before the scoring date.
- Original filings only: no values from amendments, `prevrpt`, or later restated comparatives.
  Exception: if the original prior-year year-to-date figure is missing, the comparative in the
  10-Q being used may replace it in a trailing-twelve-month sum, with a flag. That 10-Q must be
  an original filing accepted before the scoring date.
- Never use the SEC `companyfacts` or `frames` APIs: they return restated values.
- SIC code and name in `submissions_companies` are today's values. For history use
  `fsds_sub`, which holds them as filed.
- Acceptance times: `submissions_filings.acceptance_raw` is UTC, `fsds_sub.accepted` is US
  Eastern. Convert before comparing. 13 companies are mislabelled: see the data dictionary.
- Time-based splits only. No SMOTE or other class rebalancing.

**Data handling**
- Never modify files in `data/raw`. Every raw file has a row with its SHA-256 in `manifests/`.
- 8-K Item 2.04 is not a clean default signal: about 30% are routine redemptions, refinancings
  or mergers. Never use the raw item as a label; see `src/eda/item204.py`.
- 8-K Item 1.03 can report a subsidiary's or a parent's bankruptcy. Never use the raw item as a
  label; use `labels/bankruptcy_readings.csv`.
- `submissions_filings` includes SEC test accounts. Only filings whose accession number is in
  `edgar_index` are real.
- Read `docs/data_dictionary.md` before querying a staged table; it lists the known traps.
- Formulas and data treatments come from published sources, listed in `docs/method_sources.md`.
  Add the source there before using a new one; if none is found, say so.
- `data/` stays out of git; `manifests/` is committed.
- SEC requests: at most 5 a second, through `src/ingest/http.py`, with the contact from
  `SEC_USER_AGENT` in `.env`. Never commit or print that value, and never fake a browser
  User-Agent.

## Key definitions

- **Unit**: company x scoring date. Scoring dates: 7 Apr, 22 May, 21 Aug, 21 Nov.
- **Distress**: first bankruptcy or default (Item 2.04 read as distress); the second label adds
  an exchange-filed Form 25-NSE under Rule 12d2-2(b) for the common stock.
- **Label**: first distress event within 365 days after the scoring date.
- **Going dark**: Form 15 with no merger, a Section 12(j) revocation, or no 10-K/10-Q in the
  12 months after the last one was due. A competing exit, so the label stays 0.
- **Primary metric**: share of distress events whose company was reviewed in the prior 12
  months, reviewing 2% of the at-risk set per scoring date.
- **Universe**: US non-financial operating companies (excludes SIC 6000-6999, shells, ABS
  issuers, funds). Companies with no revenue stay in; a check reports results without them.

## Experiments

Explorations live in numbered notebooks in `notebooks/`, committed with their outputs as a
record. Each section asks a question, shows evidence and says what it means; the last section
logs decisions. Reusable logic goes in `src/` with tests. Findings so far:
`notebooks/01_data_feasibility.ipynb`.

## Out of scope

A/B testing, forecasting, market prices beyond the SEC fails-to-deliver files (added at Avinash's request, 2026-12-22), extra model families, paid data, APIs, apps and
cloud deployment.
