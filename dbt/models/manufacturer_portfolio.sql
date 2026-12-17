SELECT DISTINCT
    m.manufacturer_id,
    m.manufacturer_name,
    m.manufacturer_country,
    d.drug_id,
    d.trade_name,
    d.scientific_name,
    d.detail_register_number,
    d.dosage_form,
    d.strength,
    d.detail_atc_code_1,
    d.detail_atc_code_2
FROM {{ ref('latest_drugs') }} AS d
JOIN {{ ref('drug_manufacturers_by_run') }} AS m
    ON d.drug_id = m.drug_id
    AND d.scrape_run_id = m.scrape_run_id
