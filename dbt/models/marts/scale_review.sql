{{ config(location=env_var('PROJECT_ROOT') ~ '/data/marts/panel/scale_review.parquet') }}
-- Smaller filers whose total assets fell by a factor in `scale_review_fall` from their
-- previous original filing: possible thousands-as-dollars errors, listed for manual review.
-- Compares only with the *previous* filing, so the list uses no future information. Nothing
-- is removed from the panel on this basis (notebook 02, decision 3).
{%- set lo, hi = var('scale_review_fall') %}

with f as (
    select
        adsh, cik, name, afs, form, period, accepted, assets,
        lag(assets) over w as previous_assets,
        lag(adsh) over w as previous_adsh
    from {{ ref('int_filing_values') }}
    where assets > 0
    window w as (partition by cik order by accepted, adsh)
)

select *, previous_assets / assets as fall
from f
where previous_assets / assets between {{ lo }} and {{ hi }}
  and not coalesce(afs in ({% for s in var('scale_error_filer_status') %}'{{ s }}'{% if not loop.last %}, {% endif %}{% endfor %}), false)
