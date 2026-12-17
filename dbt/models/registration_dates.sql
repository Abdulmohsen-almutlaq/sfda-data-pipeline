-- One inferred registration date per drug description, independent of scrape history.
SELECT
    drug_id,
    detail_register_number,
    {{ infer_registration_date('detail_register_number') }} AS registration_date_inferred
FROM {{ source('registry', 'dim_drug') }}
