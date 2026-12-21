-- No amendment enters the panel's filings, directly or as a TTM source.
select f.adsh, f.form
from {{ ref('int_filing_values') }} as f
left join {{ ref('stg_original_filings') }} as a on a.adsh = f.annual_adsh
left join {{ ref('stg_original_filings') }} as p on p.adsh = f.prior_adsh
where f.form like '%/A' or a.form like '%/A' or p.form like '%/A'
