-- Every 10-K and 10-Q in the EDGAR index, with or without machine-readable numbers.
-- Decides whether a company filed (notebook 03, decision 1). One row per company and
-- accession: a filing listed under several entities counts for each of them.
select distinct
    cik,
    accession,
    form,
    filing_date
from {{ source('staged', 'edgar_index') }}
where form in ('10-K', '10-KT', '10-Q', '10-QT', '10KSB')
