select scoring_date, cik, count(*) as n
from {{ ref('labels') }}
group by all
having count(*) > 1
