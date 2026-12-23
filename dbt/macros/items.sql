{# Line items by kind. Must match the items in seeds/tag_map.csv (a test checks this). #}

{% macro instant_items() %}
{{ return(['assets', 'total_liab_equity', 'liabilities_reported', 'equity_total', 'equity_parent',
           'minority_interest', 'temp_equity_total', 'temp_equity_parent', 'redeemable_nci',
           'cur_assets', 'cur_liab', 'cash', 'retained', 'lease_rou']) }}
{% endmacro %}

{% macro duration_items() %}
{{ return(['revenue', 'op_income', 'pretax_income', 'interest_expense', 'net_income', 'op_cash',
           'dna']) }}
{% endmacro %}

{# Columns the panel carries forward from the latest filing that has them. #}
{% macro panel_items() %}
{{ return(['assets', 'liabilities', 'equity', 'cur_assets', 'cur_liab', 'working_capital', 'cash',
           'retained', 'lease_rou', 'revenue_ttm', 'op_income_ttm', 'ebit_ttm', 'pretax_income_ttm',
           'interest_expense_ttm', 'net_income_ttm', 'op_cash_ttm', 'dna_ttm']) }}
{% endmacro %}
