SELECT drug_id
FROM {{ ref('saudi_manufactured_drugs') }}
INTERSECT
SELECT drug_id
FROM {{ ref('foreign_manufactured_drugs') }}
