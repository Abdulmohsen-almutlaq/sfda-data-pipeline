"""Full-population manufacturer rankings using the existing dbt portfolio view."""

from typing import Literal, get_args

Metric = Literal["registrations", "products", "scientific_names", "trade_names"]
Scope = Literal["global", "saudi", "foreign", "saudi_vs_foreign", "by_country"]

# Only fixed SQL fragments can enter the query. Unknown origins stay separate.
_SCOPES = {
    "global": ("'Global'", "true"),
    "saudi": ("origin", "origin = 'Saudi Arabia'"),
    "foreign": ("origin", "origin = 'Foreign'"),
    "saudi_vs_foreign": ("origin", "origin <> 'Unknown'"),
    "by_country": ("country", "country <> 'Unknown'"),
}


def ranking_sql(metric: Metric, scope: Scope, top_n: int) -> str:
    if metric not in get_args(Metric) or scope not in _SCOPES:
        raise ValueError("Choose a supported manufacturer metric and scope.")
    if type(top_n) is not int or not 1 <= top_n <= 20000:
        raise ValueError("top_n must be between 1 and 20000.")
    group, condition = _SCOPES[scope]
    return f"""
    WITH portfolio AS (
        SELECT manufacturer_id, manufacturer_name, drug_id,
            CASE WHEN lower(trim(manufacturer_country)) NOT IN ('', 'null', 'unknown')
                 THEN trim(manufacturer_country) ELSE 'Unknown' END AS country,
            CASE WHEN lower(trim(detail_register_number)) NOT IN ('', 'null', 'unknown')
                 THEN trim(detail_register_number) END AS registration,
            CASE WHEN lower(trim(scientific_name)) NOT IN ('', 'null', 'unknown')
                 THEN upper(trim(scientific_name)) END AS ingredient,
            CASE WHEN lower(trim(trade_name)) NOT IN ('', 'null', 'unknown')
                 THEN upper(trim(trade_name)) END AS brand
        FROM manufacturer_portfolio
    ), classified AS (
        SELECT *, CASE WHEN lower(country) = 'saudi arabia' THEN 'Saudi Arabia'
                       WHEN country = 'Unknown' THEN 'Unknown'
                       ELSE 'Foreign' END AS origin
        FROM portfolio
    ), scoped AS (
        SELECT *, {group} AS comparison_group FROM classified WHERE {condition}
    ), coverage AS (
        SELECT comparison_group, count(*) AS relationships,
               count(*) - count(manufacturer_id) AS missing_id_rows
        FROM scoped GROUP BY comparison_group
    ), totals AS (
        SELECT comparison_group, manufacturer_id, min(manufacturer_name) AS manufacturer_name,
               string_agg(DISTINCT country, ', ' ORDER BY country) AS manufacturer_country,
               count(DISTINCT registration) AS registrations,
               count(DISTINCT drug_id) AS products,
               count(DISTINCT ingredient) AS scientific_names,
               count(DISTINCT brand) AS trade_names
        FROM scoped WHERE manufacturer_id IS NOT NULL
        GROUP BY comparison_group, manufacturer_id
    ), ranked AS (
        SELECT *, rank() OVER (PARTITION BY comparison_group ORDER BY {metric} DESC) AS position,
               count(*) OVER (PARTITION BY comparison_group) AS manufacturers_evaluated,
               count(*) OVER (PARTITION BY comparison_group, {metric}) AS tied_at_position
        FROM totals
    )
    SELECT comparison_group, position, manufacturer_id, manufacturer_name, manufacturer_country,
           {metric},
           manufacturers_evaluated, tied_at_position, relationships, missing_id_rows
    FROM ranked JOIN coverage USING (comparison_group)
    WHERE position <= {top_n}
    ORDER BY comparison_group, position, manufacturer_id
    """
