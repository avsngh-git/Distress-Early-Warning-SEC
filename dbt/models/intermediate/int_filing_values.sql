-- One row per original 10-K or 10-Q: balance sheet at the period end, trailing-twelve-month
-- flows, and the values derived from the same filing. Method sources: docs/method_sources.md.
{%- set instants = instant_items() %}
{%- set durations = duration_items() %}
{%- set th = var('scale_error_threshold') %}

with f as (
    select * from {{ ref('stg_original_filings') }}
),

li as (
    select * from {{ ref('int_line_items') }}
),

wide as (
    select
        adsh,
        {%- for i in instants %}
        max(value) filter (item = '{{ i }}' and period_role = 'current') as {{ i }},
        {%- endfor %}
        {%- for d in durations %}
        max(value) filter (item = '{{ d }}' and period_role = 'current') as {{ d }}_ytd,
        max(value) filter (item = '{{ d }}' and period_role = 'prior_year') as {{ d }}_comparative,
        {%- endfor %}
    from li
    group by adsh
),

base as (
    select f.*, w.* exclude (adsh), s.annual_adsh, s.prior_adsh
    from f
    left join wide as w using (adsh)
    left join {{ ref('int_ttm_sources') }} as s using (adsh)
),

ttm as (
    select
        b.*,
        {%- for d in durations %}
        -- 10-K: the full year. 10-Q: last full year + this year to date - same stretch a year
        -- earlier, from the original 10-Q, else the comparative in this 10-Q (flagged).
        case
            when b.ytd_quarters = 4 then b.{{ d }}_ytd
            else a.{{ d }}_ytd + b.{{ d }}_ytd - coalesce(p.{{ d }}_ytd, b.{{ d }}_comparative)
        end as {{ d }}_ttm,
        (b.ytd_quarters < 4 and a.{{ d }}_ytd is not null and b.{{ d }}_ytd is not null
         and p.{{ d }}_ytd is null and b.{{ d }}_comparative is not null) as {{ d }}_ttm_comparative,
        {%- endfor %}
    from base as b
    left join wide as a on a.adsh = b.annual_adsh
    left join wide as p on p.adsh = b.prior_adsh
)

select
    adsh, cik, name, sic, countryba, afs, form, period, fy, fp, filed, accepted, ytd_quarters,
    annual_adsh, prior_adsh,
    {%- for i in instants %}
    {{ i }},
    {%- endfor %}
    {%- for d in durations %}
    {{ d }}_ytd, {{ d }}_ttm, {{ d }}_ttm_comparative,
    {%- endfor %}

    -- Liabilities: reported first; otherwise total - equity (incl. noncontrolling interest)
    -- - temporary equity (DQC_0004). Temporary equity summed from its two parts when the
    -- total is not tagged (our step).
    coalesce(
        liabilities_reported,
        total_liab_equity
        - coalesce(equity_total, equity_parent + coalesce(minority_interest, 0))
        - coalesce(temp_equity_total,
                   coalesce(temp_equity_parent, 0) + coalesce(redeemable_nci, 0))
    ) as liabilities,
    liabilities_reported is null
        and total_liab_equity is not null
        and coalesce(equity_total, equity_parent) is not null as liabilities_derived,

    coalesce(equity_total, equity_parent + coalesce(minority_interest, 0)) as equity,
    cur_assets - cur_liab as working_capital,

    -- EBIT: operating income; where absent, pretax income + interest expense (UCLouvain thesis).
    coalesce(op_income_ttm, pretax_income_ttm + interest_expense_ttm) as ebit_ttm,
    op_income_ttm is null
        and pretax_income_ttm is not null
        and interest_expense_ttm is not null as ebit_derived,

    -- DQC_0192: a large or accelerated filer with no balance sheet value above the threshold
    -- reported in the wrong scale. Such a filing is not used; the previous one takes its place.
    coalesce(
        afs in ({% for s in var('scale_error_filer_status') %}'{{ s }}'{% if not loop.last %}, {% endif %}{% endfor %})
        and greatest({% for i in instants %}abs(coalesce({{ i }}, 0)){% if not loop.last %}, {% endif %}{% endfor %}) <= {{ th }}
        and coalesce(assets, total_liab_equity) is not null,
        false
    ) as scale_error
from ttm
