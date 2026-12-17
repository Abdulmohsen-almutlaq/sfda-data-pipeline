INSERT INTO public.{table} ({columns})
VALUES ({values})
ON CONFLICT ({primary_key}) DO NOTHING;
