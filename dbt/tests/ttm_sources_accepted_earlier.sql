-- The 10-K and prior-year 10-Q in a trailing-twelve-month sum were public before the 10-Q
-- that uses them, belong to the same company, and cover the right periods.
select s.adsh
from {{ ref('int_ttm_sources') }} as s
inner join {{ ref('stg_original_filings') }} as q on q.adsh = s.adsh
left join {{ ref('stg_original_filings') }} as a on a.adsh = s.annual_adsh
left join {{ ref('stg_original_filings') }} as p on p.adsh = s.prior_adsh
where a.accepted >= q.accepted
   or p.accepted >= q.accepted
   or a.cik <> q.cik
   or p.cik <> q.cik
   or a.ytd_quarters <> 4
   or p.ytd_quarters <> q.ytd_quarters
   or datediff('month', a.period, q.period) <> 3 * q.ytd_quarters
   or datediff('month', p.period, q.period) <> 12
