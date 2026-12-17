{% macro infer_registration_date(number) -%}
{# These formats and the legacy century cutoff are inferred, not SFDA rules. #}
{% set full_date -%}
    '20' || SUBSTRING({{ number }} FROM 5 FOR 2)
    || '-' || SUBSTRING({{ number }} FROM 3 FOR 2)
    || '-' || SUBSTRING({{ number }} FROM 1 FOR 2)
{%- endset %}
CASE
    WHEN {{ number }} ~ '^[0-9]{10}$' THEN
        CASE
            WHEN pg_input_is_valid({{ full_date }}, 'date')
                THEN {{ full_date }}
        END
    WHEN {{ number }} ~ '^[0-9]+-[0-9]+-[0-9]{2}$' THEN
        CASE WHEN RIGHT({{ number }}, 2)::INTEGER >= 50 THEN '19' ELSE '20' END
        || RIGHT({{ number }}, 2)
END::TEXT
{%- endmacro %}
