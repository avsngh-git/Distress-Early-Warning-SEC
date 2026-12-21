{{ config(tags=['labels']) }}
-- Each company's first distress event, for the main label (bankruptcy or default) and the
-- second label (also forced delisting). A window function picks the first event; ties on the
-- same day go to bankruptcy, then default, then delisting.
with events as (
    select
        *,
        event_type in ('bankruptcy', 'default') as is_main,
        case event_type when 'bankruptcy' then 1 when 'default' then 2 else 3 end as type_rank
    from {{ ref('int_distress_events') }}
),

ranked as (
    select
        *,
        row_number() over (
            partition by cik order by event_date, type_rank, accession) as n_second,
        row_number() over (
            partition by cik, is_main order by event_date, type_rank, accession) as n_within
    from events
)

select
    cik,
    min(case when is_main and n_within = 1 then event_date end) as first_main_date,
    min(case when is_main and n_within = 1 then event_type end) as first_main_type,
    min(case when n_second = 1 then event_date end) as first_second_date,
    min(case when n_second = 1 then event_type end) as first_second_type
from ranked
group by cik
