-- One value per original filing, line item and period, chosen through the tag hierarchy in
-- seeds/tag_map.csv (lowest rank wins). Values come only from the filing itself
-- (same-submission), for the consolidated company (no segments, no co-registrant), in USD.
--
-- period_role:
--   current     balance sheet at the filing's period end, or year-to-date flows to it
--   prior_year  the same year-to-date flows one year earlier, as compared in this 10-Q.
--               Used only as the fallback in the trailing-twelve-month sum.
with filings as (
    select adsh, period, ytd_quarters from {{ ref('stg_original_filings') }}
),

tags as (
    select * from {{ ref('tag_map') }}
),

candidates as (
    select
        n.adsh,
        t.item,
        case when n.ddate = f.period then 'current' else 'prior_year' end as period_role,
        t.rank,
        t.tag,
        n.value
    from {{ source('staged', 'fsds_num') }} as n
    inner join tags as t on n.tag = t.tag
    inner join filings as f on n.adsh = f.adsh
    where n.uom = 'USD'
      and n.segments is null
      and n.coreg is null
      and n.value is not null
      and (
          (t.period_type = 'instant' and n.qtrs = 0 and n.ddate = f.period)
          or (t.period_type = 'duration' and n.qtrs = f.ytd_quarters
              and (n.ddate = f.period
                   or (f.ytd_quarters < 4 and n.ddate = last_day(f.period - interval 12 month))))
      )
)

select
    adsh,
    item,
    period_role,
    -- Ties within one tag (rare duplicates across taxonomy versions) resolve to the larger value,
    -- as in notebook 02, so the result does not depend on row order.
    arg_min(value, (rank, -value)) as value,
    arg_min(tag, (rank, -value)) as tag
from candidates
group by all
