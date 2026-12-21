-- Defaults come only from Item 2.04 filings read as distress, never from the raw tag.
select e.*
from {{ ref('int_distress_events') }} as e
left join {{ source('labels', 'item204') }} as i using (accession)
where e.event_type = 'default' and coalesce(i.verdict, '') <> 'distress'
