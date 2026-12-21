{{ config(tags=['labels']) }}
-- Exits that are not distress: the company stops filing 10-Ks and 10-Qs.
-- A company has exited when no 10-K or 10-Q follows for going_dark_months after the next one
-- was due, and that span ends inside the staged data. The exit date is that due date
-- (last report + 92 days). It is a merger if a merger signal falls within merger_days of that
-- date (then the signal date is the exit date); otherwise the company went dark.
-- Merger signals: a Form 25-NSE under Rule 12d2-2(a) for common equity (completed merger,
-- redemption), or an 8-K reporting both a completed acquisition (Item 2.01) and a change of
-- control or delisting (Item 5.01 or 3.01).
with reports as (
    select cik, max(filing_date) as last_report_date
    from {{ ref('stg_periodic_reports') }}
    group by cik
),

exits as (
    select cik, last_report_date, last_report_date + 92 as due_date
    from reports
    where last_report_date + 92 + to_months({{ var('going_dark_months') }})
          <= date '{{ var("text_end") }}'
),

signals as (
    select issuer_cik as cik, filed as signal_date
    from {{ source('labels', 'form25') }}
    where rule = '(a)' and is_common
    union all
    select cik, filing_date
    from {{ ref('stg_label_filings') }}
    where form = '8-K' and items like '%2.01%' and (items like '%5.01%' or items like '%3.01%')
),

matched as (
    select
        e.cik,
        min(s.signal_date) as merger_date
    from exits as e
    inner join signals as s
        on s.cik = e.cik
       and s.signal_date between e.due_date - {{ var('merger_days') }}
                             and e.due_date + {{ var('merger_days') }}
    group by e.cik
)

select
    e.cik,
    e.last_report_date,
    case when m.merger_date is not null then 'merger' else 'going_dark' end as exit_type,
    coalesce(m.merger_date, e.due_date) as exit_date
from exits as e
left join matched as m using (cik)
