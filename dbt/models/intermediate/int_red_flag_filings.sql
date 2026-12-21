{{ config(tags=['labels']) }}
-- Red-flag filings, one row per company, flag and filing (ANALYSIS_PLAN.md, Features).
with filings as (
    select * from {{ ref('stg_label_filings') }}
)

select cik, 'restatement' as flag, filing_date::date as filing_date, accession
from filings
where form = '8-K' and items like '%4.02%'

union all

select cik,
       case auditor_change when 'resignation' then 'auditor_resignation'
                           else 'auditor_dismissal' end,
       filing_date::date, accession
from {{ source('labels', 'item401') }}
where form = '8-K' and auditor_change in ('resignation', 'dismissal')

union all

select cik, 'late_filing', filing_date, accession
from filings
where form in ('NT 10-K', 'NT 10-Q', 'NTN 10K', 'NTN 10Q')

union all

select cik, 'amended_10k', filing_date, accession
from filings
where form in ('10-K/A', '10-KT/A', '10KSB/A')
