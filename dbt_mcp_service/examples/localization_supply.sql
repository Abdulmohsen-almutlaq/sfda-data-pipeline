-- SFDA screening query for execute_readonly_sql. A registration contributes once.
-- A manufacturer join is used for eligibility before any price calculations.
WITH source_rows AS (
 SELECT drug_id, upper(replace(replace(trim(scientific_name), ', ', ','),' ,',',')) AS formulation,
        trim(detail_register_number) AS reg, nullif(upper(trim(dosage_form)), 'NULL') AS form,
        CASE WHEN lower(trim(strength)) NOT IN ('','null','unknown')
             AND lower(trim(detail_strength_unit)) NOT IN ('','null','unknown')
             THEN trim(strength) || ' ' || trim(detail_strength_unit) END AS dose,
        nullif(upper(trim(detail_route_of_administration)), 'NULL') AS route,
        nullif(upper(trim(detail_size)), 'NULL') AS unit_size,
        nullif(upper(trim(detail_size_unit)), 'NULL') AS size_unit,
        nullif(upper(trim(detail_package_type)), 'NULL') AS pack,
        nullif(upper(trim(detail_package_size)), 'NULL') AS pack_count,
        upper(trim(detail_atc_code_1)) AS code1, upper(trim(detail_atc_code_2)) AS code2,
        price::numeric AS sar
 FROM latest_drugs
 WHERE lower(trim(scientific_name)) NOT IN ('','null','unknown')
), ingredients AS (
 -- Build a canonical key without changing the original order of strengths.
 SELECT DISTINCT formulation, trim(string_to_table(formulation, ',')) AS part
 FROM source_rows
), normalized AS (
 SELECT formulation, string_agg(part, ', ' ORDER BY part) AS ingredient
 FROM ingredients WHERE part <> '' GROUP BY formulation
), drugs AS (
 SELECT s.*, n.ingredient FROM source_rows s JOIN normalized n USING (formulation)
), eligible AS (
 SELECT d.ingredient, count(DISTINCT m.manufacturer_id) AS manufacturer_count,
        string_agg(DISTINCT m.manufacturer_name, ' | ' ORDER BY m.manufacturer_name) AS manufacturers,
        count(DISTINCT m.manufacturer_country) AS country_count,
        string_agg(DISTINCT m.manufacturer_country, ' | ' ORDER BY m.manufacturer_country) AS countries
 FROM drugs d LEFT JOIN manufacturer_portfolio m USING (drug_id)
 GROUP BY d.ingredient
 HAVING bool_and(lower(trim(coalesce(m.manufacturer_country,''))) NOT IN ('saudi arabia','unknown','null',''))
    AND bool_and(m.manufacturer_id IS NOT NULL)
), numbered AS (
 SELECT d.*, row_number() OVER (PARTITION BY reg ORDER BY drug_id DESC) AS copy_no
 FROM drugs d JOIN eligible USING (ingredient)
 WHERE lower(reg) NOT IN ('','null','unknown')
), products AS (
 SELECT *, CASE WHEN dose IS NULL THEN NULL
                WHEN formulation LIKE '%,%' THEN formulation || ' = ' || dose
                ELSE dose END AS dose_label
 FROM numbered WHERE copy_no=1
), diversity AS (
 SELECT ingredient, count(*) AS registered_products,
        count(DISTINCT form) AS dosage_form_count, string_agg(DISTINCT form, ' | ' ORDER BY form) AS dosage_forms,
        count(DISTINCT dose) AS strength_count, string_agg(DISTINCT dose_label, ' | ' ORDER BY dose_label) AS strengths
 FROM products GROUP BY ingredient
), price_groups AS (
 SELECT ingredient, formulation, form, dose, route, unit_size, size_unit, pack, pack_count,
        count(*) AS n, min(sar) AS low, max(sar) AS high,
        round((percentile_cont(0.5) WITHIN GROUP (ORDER BY sar))::numeric,3) AS mid
 FROM products
 WHERE sar > 0 AND form IS NOT NULL AND dose IS NOT NULL AND route IS NOT NULL
   AND pack IS NOT NULL AND pack_count IS NOT NULL
   AND ((unit_size IS NOT NULL AND size_unit IS NOT NULL)
        OR (unit_size IS NULL AND size_unit IS NULL AND (form LIKE '%TABLET%' OR form LIKE '%CAPSULE%')))
 GROUP BY ingredient, formulation, form, dose, route, unit_size, size_unit, pack, pack_count
 HAVING count(*) >= 2
), comparable AS (
 SELECT *, row_number() OVER (PARTITION BY ingredient ORDER BY n DESC,form,dose,route,unit_size,size_unit,pack,pack_count,formulation) AS choice
 FROM price_groups
), codes AS (
 SELECT ingredient, code1 AS code FROM products
 UNION SELECT ingredient, code2 FROM products
), labels AS (
 SELECT ingredient, code, CASE left(code,1)
 WHEN 'A' THEN 'Alimentary tract and metabolism'
 WHEN 'B' THEN 'Blood and blood forming organs'
 WHEN 'C' THEN 'Cardiovascular system'
 WHEN 'D' THEN 'Dermatologicals'
 WHEN 'G' THEN 'Genito urinary system and sex hormones'
 WHEN 'H' THEN 'Systemic hormonal preparations excluding sex hormones and insulins'
 WHEN 'J' THEN 'Antiinfectives for systemic use'
 WHEN 'L' THEN 'Antineoplastic and immunomodulating agents'
 WHEN 'M' THEN 'Musculo-skeletal system'
 WHEN 'N' THEN 'Nervous system'
 WHEN 'P' THEN 'Antiparasitic products, insecticides and repellents'
 WHEN 'R' THEN 'Respiratory system'
 WHEN 'S' THEN 'Sensory organs'
 WHEN 'V' THEN 'Various' ELSE 'Unclassified' END AS category
 FROM codes WHERE code NOT IN ('','NULL','UNKNOWN')
), classifications AS (
 SELECT ingredient, string_agg(DISTINCT code,' | ' ORDER BY code) AS atc_codes,
        string_agg(DISTINCT category,' | ' ORDER BY category) AS therapeutic_category
 FROM labels GROUP BY ingredient
), measures AS (
 SELECT d.*, e.manufacturer_count,e.manufacturers,e.country_count,e.countries,
        c.low,c.high,c.mid,
        CASE WHEN c.n IS NOT NULL THEN concat_ws(' | ',c.formulation,c.form,c.dose,c.route,
          trim(c.unit_size || ' ' || c.size_unit),c.pack,'pack count ' || c.pack_count,
          c.n || ' registrations') ELSE 'No comparable pair' END AS basis,
        1.0 / e.manufacturer_count AS scarcity, 1.0 / e.country_count AS dependency,
        dosage_form_count + strength_count AS diversity
 FROM diversity d JOIN eligible e USING (ingredient)
 LEFT JOIN comparable c ON c.ingredient=d.ingredient AND c.choice=1
), scored AS (
 SELECT *,
    30 * (scarcity-min(scarcity) OVER ()) / nullif(max(scarcity) OVER ()-min(scarcity) OVER (),0)
  + 25 * (dependency-min(dependency) OVER ()) / nullif(max(dependency) OVER ()-min(dependency) OVER (),0)
  + 20.0 * (registered_products-min(registered_products) OVER ()) / nullif(max(registered_products) OVER ()-min(registered_products) OVER (),0)
  + coalesce(15 * (mid-min(mid) OVER ()) / nullif(max(mid) OVER ()-min(mid) OVER (),0),0)
  + 10.0 * (diversity-min(diversity) OVER ()) / nullif(max(diversity) OVER ()-min(diversity) OVER (),0) AS score
 FROM measures
)
SELECT row_number() OVER (ORDER BY score DESC,registered_products DESC,ingredient) AS rank,
       ingredient AS scientific_name,registered_products, manufacturer_count,manufacturers,
       country_count,countries,dosage_form_count,dosage_forms,strength_count,strengths,
       low AS min_price_sar,high AS max_price_sar,mid AS median_price_sar,
       basis AS price_comparison_basis,atc_codes,coalesce(therapeutic_category,'Unclassified') AS therapeutic_category,
       CASE WHEN manufacturer_count=1 THEN 'Single manufacturer and country'
            WHEN country_count=1 THEN 'Single country'
            ELSE 'Multiple recorded sources' END AS supply_vulnerability,
       round(score,2) AS opportunity_score
FROM scored LEFT JOIN classifications USING (ingredient)
ORDER BY rank LIMIT 30
