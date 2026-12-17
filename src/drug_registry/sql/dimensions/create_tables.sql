-- Serialize dimension importers until the surrounding transaction completes.
SELECT pg_advisory_xact_lock(724915351);

CREATE TABLE IF NOT EXISTS public.dim_drug (
    drug_id BIGINT PRIMARY KEY CHECK (drug_id > 0),
    scientific_name TEXT NOT NULL,
    trade_name TEXT NOT NULL,
    strength TEXT NOT NULL,
    dosage_form TEXT NOT NULL,
    detail_register_number TEXT NOT NULL,
    detail_strength_unit TEXT NOT NULL,
    detail_route_of_administration TEXT NOT NULL,
    detail_size TEXT NOT NULL,
    detail_size_unit TEXT NOT NULL,
    detail_package_type TEXT NOT NULL,
    detail_package_size TEXT NOT NULL,
    detail_legal_status TEXT NOT NULL,
    detail_product_control TEXT NOT NULL,
    detail_distribution_site TEXT NOT NULL,
    detail_shelf_life TEXT NOT NULL,
    detail_storage_conditions TEXT NOT NULL,
    detail_marketing_company TEXT NOT NULL,
    detail_country_of_marketing_company TEXT NOT NULL,
    detail_agents TEXT NOT NULL,
    detail_atc_code_1 TEXT NOT NULL,
    detail_atc_code_2 TEXT NOT NULL,
    detail_description_code TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS public.dim_manufacturer (
    manufacturer_id BIGINT PRIMARY KEY CHECK (manufacturer_id > 0),
    manufacturer_name TEXT NOT NULL,
    manufacturer_country TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS public.bridge_drug_manufacturer (
    drug_id BIGINT NOT NULL REFERENCES public.dim_drug(drug_id),
    manufacturer_id BIGINT NOT NULL REFERENCES public.dim_manufacturer(manufacturer_id),
    PRIMARY KEY (drug_id, manufacturer_id)
);
