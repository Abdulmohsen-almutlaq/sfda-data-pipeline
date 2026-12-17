# SFDA Data Pipeline

This pipeline collects drug registrations from the Saudi Food and Drug Authority (SFDA), tracks changes in PostgreSQL and builds analytical views with dbt. A read-only MCP server lets you query the views and download CSV reports.

```text
SFDA registry → Python scraper → PostgreSQL → dbt views → MCP and CSV reports
```

Use it to compare manufacturers by registration count, identify drugs with only foreign manufacturers, or track manufacturing trends across full registry snapshots. Registration counts measure product listings, not sales or production volume.

## Run the first page

Install Docker with Compose v2. From the project root, create a local configuration if you don't already have one.

```powershell
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
```

Set `POSTGRES_PASSWORD` in `.env` before starting a new database. Then run these commands in PowerShell, continuing only if each step succeeds.

```powershell
docker compose build scraper dbt
docker compose up -d --wait postgres
docker compose run --rm -T scraper --end 0
docker compose run --rm -T dbt build
```

Check `output/sfda_drugs.csv` for the first page and `analytics.latest_drugs` in PostgreSQL for the latest observation of each drug description. Each successful scrape is archived under `output/runs/`.

For a **full registry run**, repeat the last two commands without `--end 0`. Use a full run before drawing registry-wide conclusions.

## Documentation

- [Pipeline guide](docs/README.md) — Linux deployment, local Python setup, testing and code walkthrough
- [Database reference](docs/database-reference.md) — tables, identifiers and joins
- [Analytics and CSV exports](docs/README.md#local-dbt-mcp-and-csv-downloads) — read-only SQL, manufacturer rankings and localization reports
- [Connect ChatGPT](docs/README.md#temporary-chatgpt-connection-from-windows) — temporary access from Windows
