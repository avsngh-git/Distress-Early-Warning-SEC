-- Every item in seeds/tag_map.csv is in macros/items.sql with the same kind, and back.
{%- set listed = [] %}
{%- for i in instant_items() %}{% do listed.append((i, 'instant')) %}{% endfor %}
{%- for i in duration_items() %}{% do listed.append((i, 'duration')) %}{% endfor %}
with listed as (
    select * from (values
        {%- for i, k in listed %}
        ('{{ i }}', '{{ k }}'){% if not loop.last %},{% endif %}
        {%- endfor %}
    ) as t(item, period_type)
),

seeded as (
    select distinct item, period_type from {{ ref('tag_map') }}
)

(select * from listed except select * from seeded)
union all
(select * from seeded except select * from listed)
