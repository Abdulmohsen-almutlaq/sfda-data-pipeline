-- Read only identities supplied by this import, using the primary-key index
-- when PostgreSQL finds that cheaper than a table scan.
SELECT {columns}
FROM public.{table}
WHERE {primary_key} = ANY(%s);
