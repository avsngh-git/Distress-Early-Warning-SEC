select scoring_date, cik, count(*) as n
from {{ ref('panel') }}
group by all
having count(*) > 1
