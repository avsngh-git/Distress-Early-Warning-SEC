# Readings and hand labels

These files are made by reading, so `make labels` cannot rebuild them. They are kept in git
as the record of each verdict. Filings are identified by `reading_id` (a hash of the
accession number, from `src/labels/item204.py`), so those files never name a company or a date.
`bankruptcy_readings.csv` uses accession numbers, because one filing can be one company's own
bankruptcy and another's parent's.

| File | Made by | Contents |
|---|---|---|
| `item204_readings.csv` | Claude, reading masked excerpts in the project thread | `reading_id`, `verdict` (distress, not_distress, unclear), `reason` (short category), `quote` (the deciding words, masked) |
| `item204_rereadings.csv` | Claude, rereading filings whose first excerpt was too short | same columns; a rereading replaces the first verdict |
| `bankruptcy_readings.csv` | Claude, reading Item 1.03 8-Ks and the hits of `src/labels/bankruptcy_search.py` (not masked) | `cik`, `accession`, `verdict` (see below), `found_by` (item103, amended_8k, search), `petition_date` (search only; dates the event) |
| `hand_labels_item204.csv` | Avinash, on the hand-label page, without seeing Claude's readings | `reading_id`, `answer`, `note` |
| `going_concern_readings.csv` | Claude, reading 150 masked going-concern excerpts | `reading_id`, `verdict` (going_concern, no_going_concern, unclear), `reason` |
| `going_concern_qwen3_5_4b_text_q4_k_m.csv` | Qwen 3.5 4B in local Ollama, same excerpts (`src/labels/local_llm.py`) | `reading_id`, `verdict`, `reason`, `seconds` |
| `hand_labels_going_concern.csv` | Avinash, on the going-concern hand-label page, blind to the other readers | `reading_id`, `answer`, `note` |
| `merger_check.csv` | Claude, reading the signal filing of 50 sampled merger exits | `reading_id`, `verdict` (merger, not_merger, unclear), `note` |

Item 2.04 definition (notebook 01, section 12): the company missed a payment, broke a loan
term, or was forced to repay because its condition got worse. Mergers, voluntary
repayments, refinancings and asset sales do not count.

Bankruptcy verdicts (`bankruptcy_readings.csv`). `own` and `main` are distress events; the rest
are not. Each company's filings were read in date order until the first event. Avinash has not
hand-labelled these, so there is no agreement score.

| Verdict | Meaning |
|---|---|
| `own` | the company itself is in bankruptcy, receivership or an assignment for creditors, or firmly announces that it will file |
| `main` | only a subsidiary filed, but it is the company's main operating business |
| `subsidiary` | a subsidiary that is only part of the business |
| `affiliate` | a parent, sponsor or other related company |
| `considered` | bankruptcy is only being considered |
| `none` | the filing reports no bankruptcy (often a wrong item number) |

Going concern (`src/labels/going_concern.py`): `going_concern` means the auditor's report
raises substantial doubt, or the company or an auditor's consent says it does.
`no_going_concern` covers ASU 2014-15 descriptions, auditing-standard boilerplate,
hypotheticals, doubt that was resolved, and loan terms. `unclear` is management's doubt with
no auditor visible, unaudited statements, or another company's report.
