INSERT INTO public.bridge_drug_manufacturer (drug_id, manufacturer_id)
VALUES (%s, %s)
ON CONFLICT (drug_id, manufacturer_id) DO NOTHING;
