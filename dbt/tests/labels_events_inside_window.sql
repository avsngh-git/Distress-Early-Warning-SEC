-- A positive label must have its event in [S, S + window_days), never before S.
select *
from {{ ref('labels') }}
where (label_main and not (first_main_date >= scoring_date
                           and first_main_date < scoring_date + {{ var('window_days') }}))
   or (label_second and not (first_second_date >= scoring_date
                             and first_second_date < scoring_date + {{ var('window_days') }}))
