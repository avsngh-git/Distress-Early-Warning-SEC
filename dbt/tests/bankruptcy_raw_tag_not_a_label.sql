{{ config(tags=['labels']) }}
-- Every bankruptcy event is a filing read as the company's own bankruptcy, or its main
-- operating business's. Returns the ones that are not.
select e.*
from {{ ref('int_distress_events') }} as e
left join {{ source('labels', 'bankruptcy') }} as b
    on b.cik = e.cik and b.accession = e.accession and b.verdict in ('own', 'main')
where e.event_type = 'bankruptcy' and b.cik is null
