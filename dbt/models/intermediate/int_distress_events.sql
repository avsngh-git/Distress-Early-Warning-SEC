{{ config(tags=['labels']) }}
-- Distress events, one row per company, event and filing (ANALYSIS_PLAN.md, Data).
--   bankruptcy: an original 8-K with Item 1.03.
--   default:    an Item 2.04 8-K read as distress (labels/item204_readings.csv). The raw
--               Item 2.04 tag is never a label on its own.
--   delisting:  a Form 25-NSE under Rule 12d2-2(b) for a class of common equity (second label).
with filings as (
    select * from {{ ref('stg_label_filings') }}
)

select cik, 'bankruptcy' as event_type, filing_date::date as event_date, accession
from filings
where form = '8-K' and items like '%1.03%'

union all

select cik, 'default', filing_date::date, accession
from {{ source('labels', 'item204') }}
where verdict = 'distress'
  and items not like '%1.03%'

union all

select issuer_cik, 'delisting', filed::date, accession
from {{ source('labels', 'form25') }}
where rule = '(b)' and is_common
