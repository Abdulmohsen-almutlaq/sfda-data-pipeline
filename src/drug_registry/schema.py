import re

BASE_URL = "https://www.sfda.gov.sa/en/drugs-list"

CORE_FIELDS = [
    "scientific_name", "trade_name", "strength", "dosage_form", "price"
]

RUN_FIELDS = ["scrape_run_id", "scraped_at"]

DETAIL_LABELS = [
    "Register Number", "Trade Name", "Scientific Name", "Strength",
    "Strength Unit", "Dosage Form", "Route of Administration", "Size",
    "Size Unit", "Package Type", "Package Size", "Legal Status",
    "Product Control", "Distribution Site", "Shelf Life",
    "Storage Conditions", "Manufacturers", "Marketing Company",
    "Country of marketing company", "Agents", "ATC Code 1",
    "ATC Code 2", "Description Code", "Authorization Status",
    "Marketing Status", "Price",
]

MANUFACTURER_REGEX = re.compile(
    r"Name\s*:\s*(.*?)\s*\|\s*Country\s*:\s*(.*?)"
    r"(?=\s*Name\s*:|$)",
    re.IGNORECASE | re.DOTALL,
)


def normalize_key(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")


def manufacturer_fields(index: int) -> tuple[str, str]:
    prefix = "Manufacturer" if index == 1 else f"Manufacturer_{index}"
    return f"{prefix}_name", f"{prefix}_country"


def csv_fields(manufacturer_count: int) -> list[str]:
    fields = CORE_FIELDS.copy()
    for label in DETAIL_LABELS:
        key = normalize_key(label)
        if key in CORE_FIELDS:
            continue  # One column rather than duplicated detail_ columns.
        if key == "manufacturers":
            for index in range(1, manufacturer_count + 1):
                fields.extend(manufacturer_fields(index))
        else:
            fields.append(f"detail_{key}")
    fields.append("detail_status")
    fields.extend(RUN_FIELDS)
    return fields
