-- Preserve date precision: either a full calendar date or a year, never a label.
SELECT drug_id, registration_date_inferred
FROM {{ ref('registration_dates') }}
WHERE registration_date_inferred IS NOT NULL
  AND NOT (
      registration_date_inferred ~ '^[0-9]{4}$'
      OR (
          registration_date_inferred ~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}$'
          AND pg_input_is_valid(registration_date_inferred, 'date')
      )
  )
