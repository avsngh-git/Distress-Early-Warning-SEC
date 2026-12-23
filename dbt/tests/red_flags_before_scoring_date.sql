-- Every red-flag input is filed strictly before the scoring date.
select *
from {{ ref('labels') }}
where latest_10k_date >= scoring_date
