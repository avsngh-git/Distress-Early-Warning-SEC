-- Same-submission values: each line item comes from the filing it describes, at that
-- filing's period end (or exactly one year earlier, for the 10-Q comparative).
select l.adsh, l.item, l.period_role
from {{ ref('int_line_items') }} as l
left join {{ ref('stg_original_filings') }} as f on f.adsh = l.adsh
where f.adsh is null
   or (l.period_role = 'prior_year' and f.ytd_quarters = 4)
