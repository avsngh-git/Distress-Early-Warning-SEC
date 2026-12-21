{{ config(location=env_var('PROJECT_ROOT') ~ '/data/marts/labels/labels.parquet', tags=['labels']) }}
-- Labels and red flags for every panel row (company x scoring date S).
--   Labels look forward: an event counts when S <= event date < S + window_days.
--   Red flags look back: a filing counts when S - red_flag_days <= filing date < S.
-- Event and filing dates are EDGAR filing dates (acceptance times are not in the submissions
-- data), so a filing made on the scoring date is a label event, never a red flag.
-- `at_risk` is the modelling set: in the universe, no earlier distress event, not exited and
-- not deregistered before S. A company that merges or goes dark keeps label 0 (an event after
-- its exit date does not count).
with panel as (
    select scoring_date, cik, in_universe
    from {{ ref('panel') }}
),

first_distress as (
    select * from {{ ref('int_first_distress') }}
),

exits as (
    select * from {{ ref('int_exits') }}
),

flags as (
    select
        p.scoring_date,
        p.cik,
        count(*) filter (where r.flag = 'restatement') as n_restatement,
        count(*) filter (where r.flag = 'auditor_resignation') as n_auditor_resignation,
        count(*) filter (where r.flag = 'auditor_dismissal') as n_auditor_dismissal,
        count(*) filter (where r.flag = 'late_filing') as n_late_filing,
        count(*) filter (where r.flag = 'amended_10k') as n_amended_10k
    from panel as p
    inner join {{ ref('int_red_flag_filings') }} as r
        on r.cik = p.cik
       and r.filing_date < p.scoring_date
       and r.filing_date >= p.scoring_date - {{ var('red_flag_days') }}
    group by all
),

-- The longest run of late-filing notices reached inside the red-flag window.
streaks as (
    select
        p.scoring_date,
        p.cik,
        max(s.position_in_run) as late_streak
    from panel as p
    inner join {{ ref('int_late_filing_streaks') }} as s
        on s.cik = p.cik
       and s.filing_date < p.scoring_date
       and s.filing_date >= p.scoring_date - {{ var('red_flag_days') }}
    group by all
),

-- The latest original 10-K filed before S, and whether its text has going-concern doubt.
-- 10-Ks the full-text search did not find have no such language.
latest_10k as (
    select
        p.scoring_date,
        p.cik,
        f.accession as latest_10k_accession,
        f.filing_date as latest_10k_date
    from panel as p
    inner join {{ ref('stg_label_filings') }} as f
        on f.cik = p.cik
       and f.form in ('10-K', '10-KT', '10KSB')
       and f.filing_date < p.scoring_date
    qualify row_number() over (
        partition by p.scoring_date, p.cik order by f.filing_date desc, f.accession desc) = 1
),

going_concern as (
    select distinct accession
    from {{ source('labels', 'going_concern') }}
    where going_concern_rule = 'going_concern'
),

-- Deregistered: a Form 15 or a revocation before S with no 10-K or 10-Q after it.
deregistered as (
    select distinct p.scoring_date, p.cik
    from panel as p
    inner join {{ ref('stg_label_filings') }} as d
        on d.cik = p.cik
       and d.form in ('15-12B', '15-12G', '15-15D', 'REVOKED')
       and d.filing_date < p.scoring_date
    where not exists (
        select 1 from {{ ref('stg_periodic_reports') }} as r
        where r.cik = p.cik and r.filing_date > d.filing_date and r.filing_date < p.scoring_date)
)

select
    p.scoring_date,
    p.cik,

    -- Labels.
    coalesce(fd.first_main_date >= p.scoring_date
         and fd.first_main_date < p.scoring_date + {{ var('window_days') }}
         and (e.exit_date is null or fd.first_main_date <= e.exit_date), false) as label_main,
    coalesce(fd.first_second_date >= p.scoring_date
         and fd.first_second_date < p.scoring_date + {{ var('window_days') }}
         and (e.exit_date is null or fd.first_second_date <= e.exit_date), false) as label_second,
    fd.first_main_date,
    fd.first_main_type,
    fd.first_second_date,
    fd.first_second_type,
    e.exit_type,
    e.exit_date,

    -- The at-risk set.
    coalesce(fd.first_main_date < p.scoring_date, false) as prior_distress,
    coalesce(fd.first_second_date < p.scoring_date, false) as prior_distress_second,
    coalesce(e.exit_date < p.scoring_date, false) as exited,
    d.cik is not null as deregistered,
    p.in_universe
        and not coalesce(fd.first_main_date < p.scoring_date, false)
        and not coalesce(e.exit_date < p.scoring_date, false)
        and d.cik is null as at_risk,
    p.in_universe
        and not coalesce(fd.first_second_date < p.scoring_date, false)
        and not coalesce(e.exit_date < p.scoring_date, false)
        and d.cik is null as at_risk_second,

    -- Red flags.
    coalesce(f.n_restatement, 0) as n_restatement,
    coalesce(f.n_auditor_resignation, 0) as n_auditor_resignation,
    coalesce(f.n_auditor_dismissal, 0) as n_auditor_dismissal,
    coalesce(f.n_late_filing, 0) as n_late_filing,
    coalesce(f.n_amended_10k, 0) as n_amended_10k,
    coalesce(s.late_streak, 0) as late_streak,
    k.latest_10k_accession,
    k.latest_10k_date,
    k.latest_10k_accession is not null and g.accession is not null as going_concern
from panel as p
left join first_distress as fd using (cik)
left join exits as e using (cik)
left join flags as f using (scoring_date, cik)
left join streaks as s using (scoring_date, cik)
left join latest_10k as k using (scoring_date, cik)
left join going_concern as g on g.accession = k.latest_10k_accession
left join deregistered as d using (scoring_date, cik)
