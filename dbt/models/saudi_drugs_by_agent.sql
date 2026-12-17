SELECT
    COALESCE(NULLIF(NULLIF(TRIM(detail_agents), ''), 'null'), 'Unknown') AS agent,
    COUNT(*) AS drug_count
FROM {{ ref('saudi_manufactured_drugs') }}
GROUP BY 1
