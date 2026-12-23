{{ config(location=env_var('PROJECT_ROOT') ~ '/data/marts/panel/panel.parquet') }}
-- The point-in-time panel: one row per company and scoring date, for every company that filed
-- a 10-K or 10-Q in the previous `active_months`. Everything in a row was accepted by EDGAR
-- strictly before the scoring date (fsds `accepted` is US Eastern, compared with midnight
-- Eastern of the scoring date).
--
-- Not here: distress events, exits and red flags (module 5), clipping and median fills,
-- which need the training period (module 6). `in_universe` applies the rules that need only
-- filing data; the at-risk set also drops companies after a distress event or exit.
{%- set items = panel_items() %}
{%- set ttm_flagged = ['revenue_ttm', 'op_income_ttm', 'pretax_income_ttm', 'interest_expense_ttm',
                       'net_income_ttm', 'op_cash_ttm', 'dna_ttm'] %}

with dates as (
    select * from {{ ref('int_scoring_dates') }}
),

reports as (
    select * from {{ ref('stg_periodic_reports') }}
),

filings as (
    select * from {{ ref('int_filing_values') }}
),

-- Who is active: filed a 10-K or 10-Q, by the EDGAR index, in the previous active_months.
active as (
    select
        d.scoring_date,
        r.cik,
        max(r.filing_date) as last_report_date,
        count(distinct r.accession) as reports_in_window
    from dates as d
    inner join reports as r
        on r.filing_date < d.scoring_date
       and r.filing_date >= d.scoring_date - to_months({{ var('active_months') }})
    group by all
),

-- The as-of join: each company's latest original filing in the financial data accepted
-- before the scoring date. Identity (SIC, country, filer status) is taken as filed here.
latest as (
    select
        a.scoring_date,
        a.cik,
        f.adsh as latest_adsh,
        f.name,
        f.sic,
        f.countryba,
        f.afs,
        f.form as latest_form,
        f.fp as fiscal_quarter,
        f.period as latest_period,
        f.accepted as latest_accepted,
        f.scale_error as latest_scale_error
    from active as a
    inner join filings as f
        on f.cik = a.cik
       and f.accepted < a.scoring_date::timestamp
    qualify row_number() over (
        partition by a.scoring_date, a.cik order by f.accepted desc, f.adsh desc) = 1
),

-- Values per item: the latest usable filing with the item, within carry_forward_days.
long_values as (
    unpivot (
        select
            cik, adsh, accepted,
            {%- for i in items %}
            struct_pack(
                v := {{ i }}::double,
                flag := {{ (i[:-4] ~ '_ttm_comparative') if i in ttm_flagged else 'false' }}
            ) as {{ i }}{% if not loop.last %},{% endif %}
            {%- endfor %}
        from filings
        where not scale_error
    )
    on {{ items | join(', ') }}
    into name item value val
),

picked as (
    select
        a.scoring_date,
        a.cik,
        l.item,
        arg_max(l.val.v, l.accepted) as v,
        arg_max(l.val.flag, l.accepted) as ttm_comparative,
        arg_max(l.adsh, l.accepted) as source_adsh,
        max(l.accepted) as source_accepted
    from active as a
    inner join long_values as l
        on l.cik = a.cik
       and l.accepted < a.scoring_date::timestamp
       and l.accepted >= a.scoring_date::timestamp - to_days({{ var('carry_forward_days') }})
       and l.val.v is not null
    group by all
),

wide as (
    select
        scoring_date,
        cik,
        {%- for i in items %}
        max(v) filter (item = '{{ i }}') as {{ i }},
        max(source_adsh) filter (item = '{{ i }}') as {{ i }}_src,
        {%- endfor %}
        {%- for i in ttm_flagged %}
        bool_or(ttm_comparative) filter (item = '{{ i }}') as {{ i[:-4] }}_ttm_comparative,
        {%- endfor %}
        max(source_accepted) as max_source_accepted,
        min(source_accepted) as min_source_accepted
    from picked
    group by all
),

ff12 as (
    select * from {{ ref('ff12_sic') }}
)

select
    a.scoring_date,
    a.cik,
    l.name,
    l.sic,
    coalesce(i.ff12, case when l.sic is not null then 12 end) as ff12,
    coalesce(i.ff12_name, case when l.sic is not null then 'Other' end) as ff12_name,
    l.countryba,
    l.afs,

    -- Universe rules that need only filing data (ANALYSIS_PLAN.md, Data).
    l.latest_adsh is not null as has_financial_data,
    coalesce(l.countryba = 'US', false) as is_us,
    coalesce(l.sic between 6000 and 6999, false) as is_financial,
    l.latest_adsh is not null
        and coalesce(l.countryba = 'US', false)
        and not coalesce(l.sic between 6000 and 6999, false) as in_universe,

    -- Staleness and timing.
    a.last_report_date,
    a.scoring_date - a.last_report_date as days_since_last_filing,
    a.reports_in_window,
    l.latest_adsh,
    l.latest_form,
    l.fiscal_quarter,
    l.latest_period,
    l.latest_accepted,
    a.scoring_date - l.latest_accepted::date as days_since_financials,
    l.latest_scale_error,
    w.max_source_accepted,
    w.min_source_accepted,

    -- Values, each from the latest usable filing that has it, at most carry_forward_days old.
    -- `<item>_carried` marks a value not taken from the latest filing.
    {%- for i in items %}
    w.{{ i }},
    w.{{ i }}_src is not null and w.{{ i }}_src <> l.latest_adsh as {{ i }}_carried,
    {%- endfor %}
    {%- for i in ttm_flagged %}
    coalesce(w.{{ i[:-4] }}_ttm_comparative, false) as {{ i[:-4] }}_ttm_comparative,
    {%- endfor %}
    w.liabilities is not null and coalesce(src.liabilities_derived, false) as liabilities_derived,
    w.ebit_ttm is not null and coalesce(src_e.ebit_derived, false) as ebit_derived
from active as a
left join latest as l using (scoring_date, cik)
left join wide as w using (scoring_date, cik)
left join ff12 as i on l.sic between i.sic_low and i.sic_high
left join filings as src on src.adsh = w.liabilities_src
left join filings as src_e on src_e.adsh = w.ebit_ttm_src
