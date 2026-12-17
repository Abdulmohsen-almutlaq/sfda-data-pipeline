SELECT 'dim_drug' AS table_name, COUNT(*) AS row_count
FROM public.dim_drug
UNION ALL
SELECT 'dim_manufacturer', COUNT(*)
FROM public.dim_manufacturer
UNION ALL
SELECT 'bridge_drug_manufacturer', COUNT(*)
FROM public.bridge_drug_manufacturer;
