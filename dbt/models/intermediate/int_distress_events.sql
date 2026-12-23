{{ config(tags=['labels']) }}
-- Distress events, one row per company, event and filing (ANALYSIS_PLAN.md, Data).
--   bankruptcy: a filing read as the company's own bankruptcy, or its main operating
--               business's (labels/bankruptcy_readings.csv). The raw Item 1.03 tag is never a
--               label on its own: it can report a subsidiary's or a parent's bankruptcy.
--   default:    an Item 2.04 8-K read as distress (labels/item204_readings.csv). The raw
--               Item 2.04 tag is never a label on its own.
--   delisting:  a Form 25-NSE under Rule 12d2-2(b) for a class of common equity (second label),
--               unless a merger closed within merger_delisting_days of it: the exchange then
--               only removed shares that no longer existed.
select cik, 'bankruptcy' as event_type, event_date::date as event_date, accession
from {{ source('labels', 'bankruptcy') }}
where verdict in ('own', 'main')

union all

select cik, 'default', filing_date::date, accession
from {{ source('labels', 'item204') }}
where verdict = 'distress'

union all

select f.issuer_cik, 'delisting', f.filed::date, f.accession
from {{ source('labels', 'form25') }} as f
left join {{ ref('int_exits') }} as e on e.cik = f.issuer_cik and e.exit_type = 'merger'
where f.rule = '(b)' and f.is_common
  and coalesce(abs(date_diff('day', e.exit_date::date, f.filed::date))
               > {{ var('merger_delisting_days') }}, true)
