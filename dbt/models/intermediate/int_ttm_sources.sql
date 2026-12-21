-- For each original 10-Q, the two earlier original filings its trailing-twelve-month sum needs:
--   annual  the 10-K for the fiscal year before this year-to-date period
--   prior   the 10-Q one year earlier with the same year-to-date length
-- Both must have been accepted before this 10-Q. Periods are rounded to month-ends in the
-- source, so a 52/53-week year still lines up. If several qualify, the latest accepted wins.
with f as (
    select * from {{ ref('stg_original_filings') }}
),

q as (
    select * from f where ytd_quarters between 1 and 3
),

annual as (
    select q.adsh, a.adsh as annual_adsh
    from q
    inner join f as a
        on a.cik = q.cik
       and a.ytd_quarters = 4
       and a.period = last_day(q.period - to_months(3 * q.ytd_quarters))
       and a.accepted < q.accepted
    qualify row_number() over (partition by q.adsh order by a.accepted desc, a.adsh desc) = 1
),

prior as (
    select q.adsh, p.adsh as prior_adsh
    from q
    inner join f as p
        on p.cik = q.cik
       and p.ytd_quarters = q.ytd_quarters
       and p.period = last_day(q.period - interval 12 month)
       and p.accepted < q.accepted
    qualify row_number() over (partition by q.adsh order by p.accepted desc, p.adsh desc) = 1
)

select q.adsh, annual.annual_adsh, prior.prior_adsh
from q
left join annual using (adsh)
left join prior using (adsh)
