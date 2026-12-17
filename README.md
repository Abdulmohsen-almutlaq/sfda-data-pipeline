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

> The registry records manufacturing locations. It cannot establish production volumes, sales demand or whether local manufacturing would be commercially viable.

## Ask questions through ChatGPT

The Model Context Protocol (MCP) server connects ChatGPT to the registry data stored in PostgreSQL. Once connected, you can ask a question in plain language without writing SQL or uploading a spreadsheet.

> Which manufacturers have the most distinct drug registrations? Rank the top five inside Saudi Arabia and the top five abroad. Include ties and give me a CSV.

For this question, ChatGPT can call `rank_manufacturers`. The server counts distinct registrations across the full manufacturer portfolio, ranks each group by manufacturing location and returns the results in chat with a temporary CSV download link.

For custom questions, ChatGPT can inspect dbt models, join datasets and calculate metrics with `execute_readonly_sql`. The server validates SQL against approved models and uses a read-only database account.

[Connect ChatGPT](docs/README.md#temporary-chatgpt-connection-from-windows) · [Explore MCP tools and CSV examples](docs/README.md#local-dbt-mcp-and-csv-downloads)

## Technology stack

| Component | Technologies | Role in the pipeline |
|---|---|---|
| [Data ingestion](src/drug_registry/pipeline.py) | Python, asyncio, HTTPX, Beautiful Soup | Fetch SFDA pages concurrently and extract drug details, prices and manufacturers. |
| [Storage](src/drug_registry/exports/postgres/) | PostgreSQL 17, Psycopg | Preserve raw records and track drug prices and manufacturer relationships across scrapes. |
| [Data modeling](dbt/models/) | SQL, dbt Core, dbt-postgres | Build analytical views for manufacturer portfolios, registration trends and changes between complete registry snapshots. |
| [Orchestration](airflow/README.md) | Apache Airflow, LocalExecutor | Check existing data or coordinate a full scrape, database upload and dbt build from a local dashboard. |
| [Analytics and reporting](dbt_mcp_service/) | Model Context Protocol (MCP), dbt-mcp, pglast | Let AI assistants discover models, run validated read-only SQL and export results as CSV. |
| [Testing](tests/) | Python unittest, dbt tests | Check scraper behavior, database uploads, model logic and data integrity. |
| [Deployment](compose.yaml) | Docker, Docker Compose | Run PostgreSQL and the MCP server alongside on-demand scraper and dbt jobs. |

## Get started

[Windows quickstart](docs/README.md#run-the-first-page-on-windows) · [Linux and Docker](docs/README.md#docker-and-unattended-vps-runs) · [Connect ChatGPT](docs/README.md#temporary-chatgpt-connection-from-windows) · [Database reference](docs/database-reference.md) · [Full guide](docs/README.md)
