-- Original 10-K and 10-Q filings in the financial data, one row per accession number.
-- Amendments (forms ending in /A) never enter. `prevrpt` is future information and is dropped.
-- `accepted` is US Eastern, rounded to the minute (docs/data_dictionary.md).
select
    adsh,
    cik,
    name,
    sic,
    countryba,
    afs,
    form,
    period,
    fy,
    fp,
    filed,
    accepted,
    -- Length in quarters of the year-to-date figures this filing reports for itself.
    case
        when form in ('10-K', '10-KT') then 4
        when form in ('10-Q', '10-QT') and fp in ('Q1', 'Q2', 'Q3') then right(fp, 1)::integer
    end as ytd_quarters
from {{ source('staged', 'fsds_sub') }}
where form in ('10-K', '10-KT', '10-Q', '10-QT')
  and period is not null
  and accepted is not null
