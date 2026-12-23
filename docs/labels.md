# Labels and red flags (module 5)

`make labels` turns downloaded filing texts and the readings in `labels/` into
`data/marts/labels/labels.parquet`: one row per company and scoring date, with the labels,
the exits, the at-risk flags and the red flags. Dates and thresholds are in the `labels`
section of `config.yaml`.

```
make labels   # prepare form25 item401 going_concern bankruptcy item204, then dbt build --select tag:labels+
```

The texts are downloaded once by `python -m src.labels.fetch` (resumable; about 40,000
files). `make panel` skips the label models, so the panel builds without them.

## Steps

| Step | Code | Output in `data/marts/labels/` |
|---|---|---|
| Form 25 rule and security class | `src/labels/prepare.py form25` | `form25.parquet` |
| Auditor resigned or was dismissed (Item 4.01) | `prepare.py item401`, rules in `texts.py` | `item401.parquet` |
| Going-concern language in the 10-K | `prepare.py going_concern`, rule in `texts.py` | `going_concern.parquet` |
| Bankruptcy verdicts | `prepare.py bankruptcy`, readings in `labels/bankruptcy_readings.csv` | `bankruptcy.parquet` |
| Item 2.04 verdicts | `prepare.py item204`, readings in `labels/item204_readings.csv` | `item204.parquet` |
| Events, exits, flags, labels | dbt models tagged `labels` | `labels.parquet` |

## Distress events (`int_distress_events`, `int_first_distress`)

- **Bankruptcy**: a filing read as the company's own bankruptcy, or its main operating
  business's (`labels/bankruptcy_readings.csv`, verdicts explained in `labels/README.md`). The
  raw Item 1.03 is never used; the test `bankruptcy_raw_tag_not_a_label` checks that.
  Some bankruptcies have no Item 1.03; see below.
- **Default**: an Item 2.04 8-K that Claude read as `distress`. The raw item is never used;
  the test `item204_raw_tag_not_a_label` checks that.
- **Forced delisting** (second label only): a Form 25-NSE under Rule 12d2-2(b) for common
  stock, unless a merger closed within `merger_delisting_days` (14) of it.

`label_main` uses the first bankruptcy or default; `label_second` adds forced delisting. An
event counts when it falls in [S, S + 365 days). A company with an earlier event is no longer
at risk.

### Reading bankruptcies

Until 21 December 2026 every Item 1.03 counted. Claude then read, in date order and unmasked,
the Item 1.03 8-Ks of all 794 panel companies that have one. 65 of them never had a bankruptcy
of their own: the filing was about a subsidiary, a parent or a sponsor (19 are drilling
partnerships run by Atlas), or reported none. Avinash has not hand-labelled these.

`src/labels/bankruptcy_search.py` then looked for bankruptcies filed without that item. It
searched EDGAR's full text for 2009 to 2026, downloaded 4,600 documents of panel companies and
listed the sentences where a company seems to report its own bankruptcy. Reading them added
12 companies with no confirmed bankruptcy (Toys "R" Us, Noranda Aluminum and Orchids Paper
among them) and moved 4 to an earlier date (ACETO and three Energy Future companies). Three more
came from Item 1.03 in amended 8-Ks. These steps are run by hand, not by `make labels`:

```
python -m src.labels.bankruptcy_search   # search, fetch, snippets; then add verdicts to labels/
```

Limits:

- The search finds common wording only, and reads each company's first two and last matching
  10-K or 10-Q, so a few bankruptcies may still be missing.
- Bankruptcies before 2009 are not in the data. Companies that emerged as a new registrant do not
  inherit the old company's bankruptcy.
- Companies of one group that file separately (iHeart, Windstream, Energy Future) each count.
- A default at a subsidiary counts under the Item 2.04 definition; a subsidiary's bankruptcy
  counts only if it is the main business.

### Reading Item 2.04

Claude read 1,370 filings with company names, people and dates masked (`src/labels/item204.py`),
under the definition in `labels/README.md`. Avinash hand-labelled 100 of them on the local
page (`src/labels/hand_label.py`) without seeing Claude's verdicts.

| | Result |
|---|---|
| Cohen's kappa, three classes | 0.76 |
| Agreement where both decided (distress or not) | 83 of 83 |
| Disagreements | all involve `unclear`, mostly defaults under toxic-lender or registration-rights terms |

Verdicts after rereading unclear short excerpts: 497 distress, 749 not distress, 124 unclear. Unclear does not count as distress.

## Exits (`int_exits`)

A company exits when its last 10-K or 10-Q is followed by no report for `going_dark_months`
(12) after the next one was due (last report + 92 days). The exit is a **merger**, dated to the signal, when, within
`merger_days` (90) of that due date, there is a Form 25 under Rule 12d2-2(a) for common stock
or an 8-K with Item 2.01 plus Item 5.01 or 3.01. Otherwise it is **going dark**, dated to the
day that became known: a Form 15 or revocation after the last report, or else the end of the 12
silent months. Events after the exit date do not count, and the company is not at risk after it.

Until 21 December 2026 going dark was dated to the missed due date. That dropped companies which
were only late on the scoring date, and ignored bankruptcies filed soon after reports stopped
(about 100 companies with scoring dates in 2015-2022). It was corrected before any model was fitted.

Spot-check of 50 mergers (`src/labels/merger_check.py`, verdicts in `labels/merger_check.csv`):
45 were mergers. The 5 that were not: two reverse mergers into shells, one change of control
through a loan, one partnership reorganised into a corporation, and one Chapter 11 plan that
cancelled the shares. All five still left EDGAR, so only the exit type is wrong, not the
at-risk set. Two of the 50 (a Chapter 11 plan cancellation and a merger under a Chapter 11
plan) are exits that follow distress; neither was checked for an earlier Item 1.03.

## Red flags (`int_red_flag_filings`, `int_late_filing_streaks`)

Counted over filings in [S - 365 days, S), so only past filings are used
(test `red_flags_before_scoring_date`).

| Column | Filing |
|---|---|
| `n_restatement` | 8-K Item 4.02 |
| `n_auditor_resignation`, `n_auditor_dismissal` | 8-K Item 4.01, read by rule |
| `n_late_filing` | NT 10-K, NT 10-Q |
| `late_streak` | length of the current run of late notices; a gap over `late_streak_gap_days` (120) starts a new run |
| `n_amended_10k` | 10-K/A, 10-KT/A, 10KSB/A |
| `going_concern` | the latest 10-K before S has going-concern language from the auditor |

### Going concern: regex, Claude and a local model against hand labels

The rule (`texts.going_concern`) looks for "substantial doubt" inside the auditor's report, or
a sentence where the company says its auditor raised the doubt (hedged sentences and
auditing-standard boilerplate do not count). On all 26,417 searched 10-Ks it finds 20,350
going-concern opinions.

A stratified sample of 150 masked excerpts (60 rule-positive, 60 with doubt outside the
report, 30 with no report found, drawn with the first version of the rule;
`src/labels/going_concern.py`) was read three ways: by Avinash on the hand-label page, by
Claude in the project thread, and by Qwen 3.5 4B (Q4_K_M) running locally in Ollama
(`src/labels/local_llm.py`, temperature 0, no thinking). Scores against the 140 hand labels
that are not unclear, weighted back to all 26,417 10-Ks:

| Reader | Accuracy | Precision | Recall |
|---|---|---|---|
| Claude | 0.999 | 1.000 | 0.999 |
| Regex, final | 0.955 | 0.950 | 0.991 |
| Regex, first version | 0.943 | 0.949 | 0.975 |
| Qwen 3.5 4B | 0.907 | 0.930 | 0.945 |

The final regex was revised after looking at the first version's misses on this same
sample, so its score is optimistic. Qwen never answered unclear, and combining it with the
final regex (AND, OR, or Qwen only where no report was found) did not beat the regex alone.
The flag uses the final regex: better than the local model, fast, and reproducible.

## Readings kept in git

See `labels/README.md`. The masked texts and samples stay in `data/`.
