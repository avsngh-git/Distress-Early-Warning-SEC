{{ config(tags=['labels']) }}
-- Runs of late-filing notices (gaps and islands). A notice more than late_streak_gap_days
-- after the company's previous notice starts a new run; the running sum of those starts
-- numbers the runs. Each notice carries its position in its run, so "the k-th late filing in
-- a row" can be read off as of any date.
with notices as (
    select distinct cik, filing_date
    from {{ ref('int_red_flag_filings') }}
    where flag = 'late_filing'
),

marked as (
    select
        *,
        case
            when filing_date - lag(filing_date) over (partition by cik order by filing_date)
                 <= {{ var('late_streak_gap_days') }} then 0
            else 1
        end as starts_run
    from notices
),

islands as (
    select
        *,
        sum(starts_run) over (
            partition by cik order by filing_date rows unbounded preceding) as run_id
    from marked
)

select
    cik,
    filing_date,
    run_id,
    row_number() over (partition by cik, run_id order by filing_date) as position_in_run,
    min(filing_date) over (partition by cik, run_id) as run_start
from islands
