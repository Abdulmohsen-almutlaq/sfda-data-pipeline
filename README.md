# SFDA Data Pipeline

**Which medicines registered in Saudi Arabia have no recorded Saudi manufacturer?**

This project collects public registrations from the [Saudi Food and Drug Authority (SFDA) drug list](https://www.sfda.gov.sa/en/drugs-list) and turns them into a searchable history of products, manufacturers and manufacturing locations. Analysts can compare suppliers, track changes between registry snapshots and export their findings as CSV files.

## What the data shows

The 28 November 2026 snapshot contained **9,210 drug descriptions** across **9,208 distinct registration numbers**. Here are three examples grouped by scientific name.

| Scientific name | Drug descriptions | At least one Saudi manufacturer | Only foreign manufacturers |
|---|---:|---:|---:|
| Paracetamol | 59 | 18 | 41 |
| Ibuprofen | 44 | 17 | 27 |
| Darbepoetin alfa | 11 | 0 | 11 |

Looking only at the 41 foreign-manufactured paracetamol records would miss the 18 that list a Saudi manufacturer. The pipeline checks the entire group before flagging a potential gap. Of these three names, only **darbepoetin alfa** qualifies. All 11 records list foreign manufacturers and every manufacturing country is known.

[Reproduce this comparison in SQL](docs/README.md#reproduce-the-manufacturing-comparison) · [View the full localization ranking query](dbt_mcp_service/examples/localization_supply.sql)

## How it works

1. **Collect.** The Python scraper reads SFDA listing pages and opens each product record to collect details such as strength, dosage form, registered price and manufacturers.
2. **Keep a history.** Each successful run produces a CSV archive. PostgreSQL links each observation to its scrape date, drug description and manufacturers so earlier records remain available.
3. **Build and test reports.** dbt creates views for manufacturer portfolios, registration trends and manufacturing countries. Growth reports compare complete scrapes so a partial run cannot look like a sudden drop in products.
4. **Ask a question.** Analysts can query PostgreSQL directly or connect an AI assistant through the read-only MCP server. The server can run analytical SQL and return the results as a downloadable CSV.

> The registry records manufacturing locations. It cannot establish production volumes, sales demand or whether local manufacturing would be commercially viable.

## Get started

[Windows quickstart](docs/README.md#run-the-first-page-on-windows) · [Linux and Docker](docs/README.md#docker-and-unattended-vps-runs) · [Connect ChatGPT](docs/README.md#temporary-chatgpt-connection-from-windows) · [Database reference](docs/database-reference.md) · [Full guide](docs/README.md)
