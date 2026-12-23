{{ config(tags=['labels']) }}
-- Every filing in the submissions data whose accession is in the EDGAR index (only those are
-- real, docs/data_dictionary.md). One row per company and accession; `items` lists the 8-K items.
select distinct
    f.cik,
    f.accession,
    f.form,
    f.filing_date,
    coalesce(f.items, '') as items
from {{ source('staged', 'submissions_filings') }} as f
where f.accession in (select accession from {{ source('staged', 'edgar_index') }})
