-- Scoring dates from config.yaml (panel.scoring_days, first_date, last_date).
with years as (
    select range as y
    from range(year(date '{{ var("first_date") }}'), year(date '{{ var("last_date") }}') + 1)
),

days as (
    select * from (values
        {%- for d in var('scoring_days') %}
        ('{{ d }}'){% if not loop.last %},{% endif %}
        {%- endfor %}
    ) as t(md)
)

select strptime(y::varchar || '-' || md, '%Y-%m-%d')::date as scoring_date
from years cross join days
where strptime(y::varchar || '-' || md, '%Y-%m-%d')::date
      between date '{{ var("first_date") }}' and date '{{ var("last_date") }}'
