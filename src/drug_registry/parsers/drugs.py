from urllib.parse import parse_qs, urljoin, urlparse

from bs4 import BeautifulSoup, SoupStrainer, Tag

from ..schema import BASE_URL, CORE_FIELDS, MANUFACTURER_REGEX, normalize_key


def parse_page(html: str) -> list[dict]:
    soup = BeautifulSoup(
        html, "html.parser", parse_only=SoupStrainer("table")
    )
    table = soup.select_one("table.table-striped")
    if table is None:
        raise ValueError("Drug table not found")

    records = []
    for row in table.select("tbody tr"):
        cells = row.find_all("td", recursive=False)
        if len(cells) < 6:
            continue
        link = cells[5].find("a", href=True)
        if not link:
            continue
        values = [cell.get_text(" ", strip=True) for cell in cells[:5]]
        record = dict(zip(CORE_FIELDS, values))
        record["details_url"] = urljoin(BASE_URL, link["href"])
        records.append(record)
    return records


def parse_manufacturers(cell: Tag) -> list[tuple[str, str]]:
    # Each <br> separates manufacturer entries. The regex also handles
    # multiple Name/Country pairs when the HTML has no line breaks.
    raw = cell.get_text("\n", strip=True)
    return [
        (name.strip(), country.strip())
        for name, country in MANUFACTURER_REGEX.findall(raw)
        if name.strip() or country.strip()
    ]


def parse_details(html: str) -> tuple[dict, list[tuple[str, str]]]:
    soup = BeautifulSoup(
        html, "html.parser", parse_only=SoupStrainer("tbody")
    )
    tbody = soup.select_one("tbody.attachmentstr")
    if tbody is None:
        raise ValueError("Details table not found")

    fields = {}
    manufacturers = []
    for row in tbody.find_all("tr", recursive=False):
        label_cell = row.find("th")
        value_cell = row.find("td")
        if label_cell is None or value_cell is None:
            continue
        key = normalize_key(label_cell.get_text(" ", strip=True))
        if key == "manufacturers":
            manufacturers = parse_manufacturers(value_cell)
        elif key in CORE_FIELDS:
            # Prefer the corresponding field from the detail page if present.
            value = value_cell.get_text(" ", strip=True)
            if value:
                fields[key] = value
        else:
            fields[f"detail_{key}"] = value_cell.get_text(" ", strip=True)

    if not fields and not manufacturers:
        raise ValueError("Details table is empty")
    return fields, manufacturers


def discover_last_page(html: str) -> int:
    soup = BeautifulSoup(html, "html.parser")
    pages = [0]
    for link in soup.select("a[href*='page=']"):
        for page_number in parse_qs(urlparse(link["href"]).query).get("page", []):
            if page_number.isdigit():
                pages.append(int(page_number))
    return max(pages)
