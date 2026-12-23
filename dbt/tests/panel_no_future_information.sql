-- Every filing a panel row uses was accepted strictly before the scoring date, and no value
-- is older than carry_forward_days. Returns offending rows.
select scoring_date, cik, latest_accepted, max_source_accepted, min_source_accepted
from {{ ref('panel') }}
where latest_accepted >= scoring_date::timestamp
   or max_source_accepted >= scoring_date::timestamp
   or min_source_accepted < scoring_date::timestamp - to_days({{ var('carry_forward_days') }})
