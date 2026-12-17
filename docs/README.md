# SFDA Data Pipeline guide

[Project overview](../README.md) · [Database reference](database-reference.md)

Run commands from the project root. Choose a section based on what you want to do.

| Task | Guide |
| --- | --- |
| Orchestrate and monitor runs | [Airflow walkthrough](../airflow/README.md) |
| Run the pipeline | [Windows quickstart](#run-the-first-page-on-windows) · [Docker and Linux](#docker-and-unattended-vps-runs) · [Local Python](#run-locally) |
| Understand the reports | [dbt views](#dbt-views) · [Registration dates](#inferred-registration-dates) · [Manufacturing growth](#foreign-manufacturing-growth) |
| Work on the scraper | [Project structure](#project-structure) · [Code walkthrough](#learn-the-code) · [Where to make a change](#where-to-make-a-change) · [SFDA requests](#endpoint-behavior) |
| Manage data | [Saved results](#saved-results) · [PostgreSQL setup](#start-postgresql-with-docker) · [Scrape history](#drug-scrape-history) · [Integration tests](#database-integration-tests) |
| Use the analytics tools | [Local MCP and CSV](#local-dbt-mcp-and-csv-downloads) · [ChatGPT on Windows](#temporary-chatgpt-connection-from-windows) · [MCP maintenance](#maintaining-dbt-mcp) |

## Run the first page on Windows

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

## Docker and unattended VPS runs

The root [compose.yaml](../compose.yaml) manages all SFDA containers. Docker
Compose v2 groups them in one project. A fresh checkout starts only PostgreSQL.

| Profile | Services | When to use it |
| --- | --- | --- |
| Default | `postgres` | Keep registry data in a persistent volume. |
| `airflow` | `airflow` | Run the dashboard using a separate database on the registry PostgreSQL server. |
| `mcp` | `dbt-mcp` | Query the registry through the local read-only server. |
| `jobs` | `scraper`, `dbt` | Run one job at a time with `docker compose run --rm`. |
| `chatgpt` | `gateway`, `tunnel` | Use the [temporary connection helper](#temporary-chatgpt-connection-from-windows) to supply the temporary URL and key. |

After [Airflow setup](../airflow/README.md#first-time-setup) and
[MCP setup](#local-dbt-mcp-and-csv-downloads), set `COMPOSE_PROFILES=airflow,mcp`
in your local `.env` to manage all three long-running services together.

```sh
docker compose up -d --wait
docker compose ps
docker compose logs --tail 30 airflow
docker compose stop
```

Keep `jobs` and `chatgpt` out of automatic startup. Enabling all profiles
can launch a full scrape. Avoid `docker compose down -v` because it deletes
the project's named volumes. Stop any temporary tunnel with the helper first.

### Linux and scheduled runs

For a new Linux/VPS checkout, run from the project folder:

```sh
test -f .env || cp .env.example .env
# Edit .env and choose POSTGRES_PASSWORD before starting a fresh database.
mkdir -p output
export APP_UID="$(id -u)"
export APP_GID="$(id -g)"
docker compose build scraper dbt

# First test: scrape page zero, upload it, then build and test the reports.
sh scripts/run_pipeline.sh --end 0

# Full scrape and reports:
sh scripts/run_pipeline.sh
```

Keep an existing `.env` instead of overwriting it. The runner sets container
UID/GID to the invoking Linux user, allowing that user to own the output files.
When calling Compose jobs directly on Linux, export `APP_UID` and `APP_GID` as
shown above, or set them in `.env` for the owner of `output/`.

The runner starts PostgreSQL and waits for its health check. It then runs the
scraper and runs `dbt build` only after scraping and database uploads succeed.
A failure returns a nonzero exit code, which a scheduler can detect. It does
not install or schedule a cron job automatically.

The jobs can also be run separately, including from PowerShell:

```sh
docker compose up -d --wait postgres
docker compose run --rm -T scraper --start 0 --end 0 --concurrency 20
docker compose run --rm -T dbt build
```

Omit `--end` to scrape all remaining pages. The output defaults to
`output/sfda_drugs.csv`. The `output/` bind mount preserves CSVs, dimension IDs,
run archives and success receipts on the host. The existing PostgreSQL volume
continues to hold database records. Both jobs connect to the Compose hostname
`postgres` on internal port 5432; `.env`'s `POSTGRES_PORT` controls the host port
for local tools, and `DATABASE_URL` applies to host Python runs only. The jobs
use explicit `POSTGRES_*` settings and do not copy `.env` into their images.

To run the same unattended Python entry point without Docker, install the
project dependencies and use:

```sh
python scrape.py --start 0 --end 0 --concurrency 20
# Or after installation:
drug-registry-scrape --end 0
```

The interactive `python -m drug_registry` menu remains available. The unattended
entry point archives successful scrapes, imports dimensions and uploads Bronze
and history records. It exits with code 1 on failure and 130 on Ctrl+C. A
`*.scrape.lock` file prevents two unattended jobs from overwriting the same CSV.
After a forced termination, remove a leftover lock only after checking that its
process/container has stopped. Partial scrape records remain recoverable through
the existing CSV/staging files. Successful archives remain available after an
upload failure; retry them without creating a new scrape run:

```sh
docker compose run --rm -T --entrypoint python scraper scripts/import_dimensions.py output
docker compose run --rm -T --entrypoint python scraper scripts/upload_bronze.py output/runs/RUN_ID/sfda_drugs.csv
docker compose run --rm -T dbt build
```

### dbt views

dbt reads the tables populated by the scraper and creates views in the analytics schema.

| View | Meaning |
| --- | --- |
| `analytics.registration_dates` | Inferred full date or year for every descriptive drug ID, independent of scrape history |
| `analytics.latest_drugs` | Latest observation for each descriptive drug ID |
| `analytics.drugs_by_registration_year` | Latest drug counts by inferred registration year, including an unknown year group |
| `analytics.drugs_by_manufacturing_country` | Latest drug counts per manufacturing country, counting each drug once per country |
| `analytics.manufacturer_portfolio` | Latest drug descriptions and their recorded manufacturers |
| `analytics.drug_categories_by_country` | Latest drug counts per recorded ATC code and manufacturing country |
| `analytics.saudi_manufactured_drugs` | Latest drugs with at least one Saudi manufacturer in that drug's latest scrape |
| `analytics.foreign_manufactured_drugs` | Latest drugs whose manufacturing countries in that drug's latest scrape are all known and foreign |
| `analytics.saudi_drugs_by_agent` | Counts of those drug descriptions per complete agent field |
| `analytics.saudi_manufacturers_product_counts` | Products per manufacturer where all recorded manufacturing countries are Saudi, plus the total qualifying manufacturer count |
| `analytics.drug_manufacturers_by_run` | Drug/manufacturer relationships observed in each individual raw scrape |
| `analytics.foreign_manufacturing_counts` | Distinct foreign manufacturers and products per country per run, including zero counts |
| `analytics.foreign_manufacturing_growth` | Country counts and changes from the previous confirmed full scrape |

All are views, so new source data becomes visible without copying it. Running
`dbt build` creates or updates the view definitions and runs thirty-four data tests
and eleven fixture-based unit tests.
The Saudi and foreign drug views use manufacturers observed in each drug's
latest scrape. Mixed Saudi/foreign production belongs in the Saudi view.
Missing manufacturers or unknown countries are excluded from the foreign view;
the two groups therefore need not cover every drug. These views report location,
not manufacturer ownership or Marketing Company (MAH) location.
The bridge still reflects accumulated relationships for other reports.
Registration numbers can repeat; these reports count descriptive drug IDs.
Multiple agents in one source value remain grouped together.

```sql
SELECT * FROM analytics.saudi_manufactured_drugs;
SELECT * FROM analytics.foreign_manufactured_drugs;
```

```sql
SELECT *
FROM analytics.saudi_drugs_by_agent
ORDER BY drug_count DESC;
```

Edit SQL under `dbt/models/`; rebuild the dbt image after changing models.
Adapter/engine versions are pinned in `dbt/requirements.txt`. dbt artifacts and
logs are temporary inside each job container, while console output can be
captured by the host. A first-ever dbt build needs the source tables: run a
successful scrape first, or create empty tables with the initialization script.

### Reproduce the manufacturing comparison

After a full scrape and a successful dbt build, run this query in PostgreSQL.
It matches the complete scientific name after trimming spaces and normalizing
case. Combination products with additional ingredients have separate names.

```sql
SELECT
    upper(trim(d.scientific_name)) AS scientific_name,
    count(*) AS drug_descriptions,
    count(s.drug_id) AS includes_saudi,
    count(f.drug_id) AS foreign_only,
    count(*) - count(s.drug_id) - count(f.drug_id) AS unclassified
FROM analytics.latest_drugs AS d
LEFT JOIN analytics.saudi_manufactured_drugs AS s USING (drug_id)
LEFT JOIN analytics.foreign_manufactured_drugs AS f USING (drug_id)
WHERE upper(trim(d.scientific_name)) IN (
    'PARACETAMOL', 'IBUPROFEN', 'DARBEPOETIN ALFA'
)
GROUP BY 1
ORDER BY drug_descriptions DESC;
```

The query counts each drug description once, even if the registry lists
several manufacturers. The [project overview](../README.md) shows the results
from 28 November 2026. Later scrapes can change these counts.

### Inferred registration dates

The summary views can be queried directly:

```sql
SELECT * FROM analytics.drugs_by_registration_year
ORDER BY registration_year NULLS LAST;

SELECT * FROM analytics.drugs_by_manufacturing_country
ORDER BY drug_count DESC, manufacturer_country;
```

Year counts use inferred registration years, not scrape years; unknown years
form a SQL `NULL` group. Country counts use each drug's latest scrape. A drug
made in several countries counts once in each, so country totals are not
additive. Missing manufacturing countries appear as `Unknown`.

`analytics.registration_dates` contains `drug_id`, `detail_register_number`, and
the nullable TEXT column `registration_date_inferred`. It reads the drug
dimension directly, so it can be reused without requiring scrape history.
`analytics.latest_drugs` joins this model and also exposes the inferred column.
Exactly ten-digit registration numbers encode `DDMMYY` in their first six
positions, assuming `20YY`. Valid calendar dates become `YYYY-MM-DD`; invalid
dates return SQL `NULL`. For example, `1807245616` becomes `2024-07-18`.

Numeric legacy numbers such as `28-149-91` use the final two-digit segment to
produce a year only: `1991`. Segment widths may vary, as in `1-585-09` (`2009`).
The fixed century assumption maps `00-49` to `2000-2049` and `50-99` to
`1950-1999`. Unknown, H, missing and unrecognized formats return SQL `NULL`.
These interpretations are inferred from the dataset, not officially confirmed
by SFDA. The original registration number is preserved.

```sql
SELECT drug_id, detail_register_number, registration_date_inferred
FROM analytics.registration_dates;
```

Other dbt models can reuse it with `ref()`:

```sql
SELECT drug_id, registration_date_inferred
FROM {{ ref('registration_dates') }}
```

### Foreign manufacturing growth

The growth report reads manufacturer slots from `bronze.sfda_drugs` for each
run, rather than using the cumulative bridge. `drug_manufacturers_by_run`
handles all numbered manufacturer slots and removes repeated relationships.
Countries are trimmed and case-normalized. Unknown countries and Saudi Arabia
are excluded from foreign counts. Country means manufacturing location, not
manufacturer ownership, MAH location or ingredient origin.

```sql
SELECT scraped_at, manufacturer_country,
       manufacturer_count, previous_manufacturer_count, manufacturer_growth,
       product_count, previous_product_count, product_growth, product_growth_pct,
       comparison_status
FROM analytics.foreign_manufacturing_growth
WHERE manufacturer_country = 'India'
ORDER BY scraped_at;
```

Each row represents one country during one run. Manufacturer counts use distinct
manufacturer IDs; product counts use distinct descriptive drug IDs. A product
with several manufacturers in one country counts once for that country, and a
product made in several countries can count once in each. Country totals are
therefore not additive. Names/spellings remain distinct manufacturer identities
unless reviewed and consolidated separately.

The scraper now saves `is_full_scrape` in each success receipt and database run.
Starting at zero with automatic last-page discovery records `true`. Explicit
page ranges record `false`, conservatively, even if they happen to cover all
pages. Older receipts remain compatible and default to unknown scope. Confirmed
historical scope is retained on retry, and conflicting known scope is rejected.

Growth uses only confirmed full scrapes, ordered by collection time with stable
ties. Partial and unknown-scope runs still have counts but no growth calculation.
The first full run is a baseline with NULL growth. If a previous country count
is zero, absolute growth is reported but the percentage remains NULL. A country
absent in a run has zero counts, so a disappearance can show a decrease.
`comparison_status` distinguishes `first_full_scrape`, `comparable`,
`partial_scrape`, and `scope_unknown`.

```powershell
docker compose build scraper dbt
docker compose run --rm -T --entrypoint python scraper scripts/initialize_database.py
docker compose run --rm -T dbt build --select +foreign_manufacturing_growth
```

The initialization command adds the nullable scope column to existing databases
and creates missing source tables. It does not infer historical collection
coverage or create invented runs. Collect another successful full scrape to
compare it with the baseline; retrying an archived CSV is the same observation.

For example, to run daily at 03:00 in the VPS server's configured timezone,
add this to that user's crontab after replacing the project path:

```cron
0 3 * * * /usr/bin/flock -n /tmp/drug-registry-pipeline.lock /bin/sh /opt/drug-registry/scripts/run_pipeline.sh >> /opt/drug-registry/output/pipeline.log 2>&1
```

The user must be able to run Docker, and `output/` must exist before cron writes
its log. This example uses Linux `flock` to prevent overlapping full workflows.
When moving an existing installation to a VPS, transfer a PostgreSQL backup and
the matching `output/` directory to preserve history and CSV-assigned IDs; copying
the source code alone does not transfer the local Docker database volume.

## Run locally

Use Python 3.10 or later. Run these commands from this project folder in PowerShell.

```powershell
py -m venv .venv
.venv\Scripts\python.exe -m pip install -e .
.venv\Scripts\python.exe -m drug_registry
```

The editable install links the environment to the source files, so your Python edits take effect on the next run.

You can also start the installed command with `.venv\Scripts\drug-registry.exe`, or use the checkout launcher with `.venv\Scripts\python.exe run.py`.

Choose **Start scraping**, then **All pages** or **Custom range**. Page numbers start at zero and both ends are included. Enter `0` for both ends to try a single page.

New exports go to `output/sfda_drugs.csv` by default, relative to your current terminal directory. The CSV appears when the run finishes. During scraping, completed records are saved to a temporary JSONL file. The menu accepts a different output path.

Each new run generates one unique `scrape_run_id` and a UTC `scraped_at` timestamp at collection start. Every collected drug row carries the same two values, including rows with failed detail requests and records exported after cancellation. The terminal summary displays them too.

The `scrape()` function raises `IncompleteScrapeError` if any list pages or drug details fail after retries, or if the run finds no records. It saves collected records before raising. The exception exposes `summary` and `output` for inspection. Successful runs finish normally. Network and file errors also propagate.

In an async Python application, call `await scrape(...)` and let exceptions propagate to report failed runs. The interactive CLI displays errors and returns to its menu.

When retrying a PostgreSQL upload, reuse the exported CSV and its run metadata. Starting the scraper again creates a fresh observation with a new run ID. These fields belong to source observations and facts, and are excluded from drug dimension identity.

Existing exports keep their original contents. Their historical collection timestamps have not been inferred or filled in. New exports include two additional columns. The PostgreSQL uploader creates its schema automatically.

## Project structure

```text
src/
  drug_registry/
    api/
      client.py         AJAX requests, response decoding and HTTP retries
      pages.py          Fetch list pages and enrich their drug records
    parsers/
      drugs.py          Extract drug fields and pagination from HTML fragments
    exports/
      files/
        safe_write.py   Coordinate file locks and replace dimension CSVs safely
        scrape.py       Write the final CSV safely
        archive.py      Archive successful runs and validate saved CSVs
      dimensions/
        drugs.py        Maintain drug IDs and drug/manufacturer links in CSVs
        manufacturers.py Maintain manufacturer IDs in CSVs
      postgres/
        dimensions.py   Import dimension CSVs into PostgreSQL
        bronze.py       Upload raw scrape records
        history.py      Store run metadata and drug observations
    cli/
      menu.py           Interactive prompts and user input
      console.py        Shared terminal output
    pipeline.py         Coordinate requests, deduplication and export
    schema.py           Field definitions and manufacturer column names
    __main__.py         Entry point for python -m drug_registry
data/                   Earlier complete dataset
output/                 Generated exports, archived runs and reports
dbt/                    PostgreSQL analytical models and tests
dbt_mcp_service/        Read-only analytics, SQL validation and CSV downloads
scripts/                Database setup, pipeline jobs and temporary ChatGPT access
tests/                  Scraper, export and PostgreSQL tests
docs/                   Database reference
scrape.py               Unattended scraper launcher
run.py                  Launcher for a source checkout
pyproject.toml          Package metadata, build setup and installed command
requirements.txt        Dependency versions used by pyproject.toml
compose.yaml            PostgreSQL, scraper, dbt and MCP services
.env.example            PostgreSQL connection settings
.gitignore              Generated files excluded from future Git commits
```

Each package directory also has an `__init__.py`. It identifies that directory as a Python package.

## Learn the code

Start at `src/drug_registry/cli/menu.py`. Its `main()` function gathers the page range, request limit and output path, then calls `scrape()` in `pipeline.py`.

Read `pipeline.py` next. It creates an HTTP client, discovers pagination, schedules page work and collects completed records. It deduplicates records by their detail URL and saves them to a temporary JSONL file. The final export uses the largest manufacturer count to decide how many manufacturer columns to create.

Then follow the work into `api/pages.py`. A page task downloads a list, parses its rows and fetches details for each drug. The shared semaphore limits how many HTTP requests can be active at once. This is useful because the scraper spends much of its time waiting for the server.

`api/client.py` handles sending requests and decoding the AJAX response. `parsers/drugs.py` receives HTML text and returns Python dictionaries. Keeping parsing separate makes it possible to inspect saved HTML without making another network request.

Finally, read `exports/files/scrape.py` and `schema.py`. The exporter expands manufacturer pairs into columns, writes missing values as `null` and replaces the destination CSV after conversion succeeds.

A module is a Python file. A package is a directory of related modules. For example, `drug_registry.api.client` means the `client.py` module inside the `api` package.

The name `drug-registry` is the installable project and terminal command. Python imports use `drug_registry` because import names use underscores.

### How the functions are organized

`main()` controls the menu. Its helpers prompt for a page range, build `ScrapeOptions` and confirm the run. The frozen options dataclass gives each setting a name and prevents accidental changes after configuration.

`scrape()` manages the HTTP client and output lifecycle. `_collect_pages()` schedules page tasks, `_save_records()` deduplicates and stages their records, and `_print_summary()` displays the totals. `ScrapeSummary` groups the counters shared by those steps.

Function names use `snake_case` and describe actions. A leading underscore marks a helper intended for use inside its module. Type hints describe inputs and outputs, and docstrings explain behavior that callers need to understand.

When a function becomes difficult to read, identify a complete operation within it and give that operation a descriptive name. Keep the code together when splitting it would force readers to jump between tiny helpers. For example, AJAX response decoding is a complete operation that can be checked using a saved response, independently of request retries.

## Where to make a change

| Change | File to start with |
| --- | --- |
| Menu labels or defaults | `cli/menu.py` |
| Request retries or AJAX decoding | `api/client.py` |
| Fetching details for each drug | `api/pages.py` |
| A website table or label changed | `parsers/drugs.py` |
| Export columns | `schema.py` |
| CSV encoding or missing values | `exports/files/scrape.py` |
| Scheduling or deduplication | `pipeline.py` |

For a first exercise, change the default concurrent request selection in `cli/menu.py`, then restart the menu. For a parsing change, run one page and inspect the generated CSV before running all pages.

## Endpoint behavior

List requests use `GET https://www.sfda.gov.sa/en/drugs-list?page=0&_wrapper_format=drupal_ajax`. Detail requests follow each returned link, preserve its registration parameters and add the same wrapper parameter.

The JSON contains Drupal commands. Each `insert` command carries an HTML fragment containing the table. The client extracts that fragment for the parser. Each drug still requires a detail request.

A live check returned 30,243 bytes for the AJAX list response and 4,169 bytes
for one AJAX detail response. The corresponding full pages contained 73,819
and 54,919 decoded bytes. Compression matters: the full pages used gzip and
transferred about 14,591 and 12,449 bytes, while those AJAX responses were not
compressed. AJAX therefore saved bandwidth for the tested detail request,
but not for the tested list request.

The AJAX response is JSON containing HTML fragments, not structured drug rows.
The tested detail endpoint returned HTTP 406 for `_format=json`; a supported
JSON-only drug endpoint has not been established. HTTPX fetches only the
requested response, without downloading referenced images, CSS or JavaScript.

The parser builds only table elements for lists and table bodies for details.
An offline comparison on captured responses returned identical records and
reduced list parsing from about 5.63 ms to 4.15 ms. Detail parsing changed only
slightly, from 1.12 ms to 1.10 ms; network time remains the main cost.

The menu defaults to 20 concurrent requests. In a sequential spot check, the
same 20 drug detail requests took 2.86 seconds at concurrency 10 and 1.21
seconds at concurrency 20, with all requests succeeding. Connection reuse,
server caching and network conditions affect these figures; they do not establish
a full-run speedup. Lower concurrency remains selectable in the menu.

Automatic pagination reuses the initial page-zero response instead of downloading
it again. Transient HTTP failures are retried up to five total attempts;
permanent failures such as HTTP 404 stop immediately. Detail parsing failures
can be retried three times, but exhausted HTTP retries are not repeated by
the detail-fetching function.

Run the scraper checks without network access or a database:

```powershell
.venv\Scripts\python.exe -m unittest discover -s tests -p test_scraper.py -v
```

## Saved results

After a successful interactive scrape, the CLI archives the CSV under
`output/runs/<run-id>/` with a success receipt and uploads it to PostgreSQL
`bronze.sfda_drugs`. The schema and table are created on the first upload.

### Start PostgreSQL with Docker

Start Docker Desktop, then run from the project folder:

```powershell
# For a new checkout; if .env already exists, add settings from .env.example.
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
.venv\Scripts\python.exe -m pip install -e .
docker compose up -d --wait postgres
.venv\Scripts\python.exe scripts\initialize_database.py
.venv\Scripts\python.exe scripts\check_postgres_connection.py
.venv\Scripts\python.exe -m drug_registry
```

The database is `drug_registry`, with user `drug_registry` and local password
`drug_registry_local`, listening on `127.0.0.1:5432`. Override these defaults
with the `POSTGRES_*` variables in `.env`. The Python uploader also accepts
`DATABASE_URL`, which takes precedence over its `POSTGRES_*` settings.
Compose uses `.env` from this project; Python reads that same file. Environment
variables take precedence. Changing credentials after the volume is initialized
does not change existing database users; use SQL to update their passwords.

Data persists in the `postgres_data` Docker volume. `docker compose stop` stops
the database and `docker compose up -d --wait` starts it again.
`docker compose down` removes the container but keeps the database volume.

If an upload fails, retry the same archived CSV without scraping again. Import
its dimension CSVs first if the earlier dimension import failed:

```powershell
.venv\Scripts\python.exe scripts\upload_bronze.py output\runs\<run-id>\sfda_drugs.csv
```

The receipt records the run ID, time, row count and file hash. Each database row
has a source row number and hash. The primary key `(scrape_run_id,
source_row_number)` prevents duplicates on retries. Uploads verify existing
hashes, and conflicting data causes an error. Each upload runs in one transaction,
so any failure rolls back the whole upload. A database table lock serializes
uploads across processes and machines. Keep the archive until its upload succeeds.
If a process is interrupted, remove its `.upload.lock` only after confirming the
process has stopped.

Raw drug fields are stored as text, preserving registration numbers, source
`null` markers, prices and units without coercion. `scraped_at` uses
`TIMESTAMPTZ`, and `source_row_number` uses `BIGINT`. New manufacturer slots
are added as text columns automatically. Existing CSV exports and dimensions
remain available. After successful CLI scrapes, the dimension CSVs are imported
into `public.dim_drug`, `public.dim_manufacturer`, and
`public.bridge_drug_manufacturer` before the Bronze upload. Their existing IDs
are preserved. The bridge has foreign keys to both dimensions and a composite
primary key preventing duplicate relationships.
The programmatic `scrape()` function returns the successful summary. The CLI
performs the archive and upload after that function succeeds. Historical CSVs
without run metadata and a success receipt are not uploaded automatically.

### Drug scrape history

Successful uploads now populate two additional tables:

| Table | Stored information |
| --- | --- |
| `public.scrape_run` | Run ID, original collection timestamp, source row count, CSV SHA-256 and database import timestamp |
| `public.drug_scrape_history` | One row per source CSV row per run, linked to its drug description, with price, authorization status, marketing status, detail status and source row hash |

`drug_scrape_history` has primary key `(scrape_run_id, source_row_number)` and
foreign keys to `scrape_run` and `dim_drug`. Different source rows can point to
the same drug. Drug matching uses the complete trimmed description, since
registration numbers repeat in the source. Prices and statuses retain the source
text, including `null` markers and non-numeric prices. Collection time is stored
once in `scrape_run`; `imported_at` records when the database import occurred.

Bronze, run metadata and history rows are saved in the same transaction.
Repeating an upload adds no duplicates and rejects conflicting run metadata or
history values. The dimension import commits separately before the upload.
An upload with no matching `dim_drug` row fails and rolls back; import the
dimension CSVs and retry the archived run. Only complete successful scrapes are
uploaded, so these tables do not currently track incomplete or cancelled runs.

To create dimension and history tables without scraping or importing records:

```powershell
.venv\Scripts\python.exe scripts\initialize_database.py
```

This command keeps existing data. The historical CSV without run metadata is
not backfilled, because its original collection time is unknown. New successful
scrapes populate history automatically. To query a drug's observations:

```sql
SELECT r.scraped_at, h.drug_id, d.trade_name,
       h.price, h.authorization_status, h.marketing_status
FROM public.drug_scrape_history AS h
JOIN public.scrape_run AS r USING (scrape_run_id)
JOIN public.dim_drug AS d USING (drug_id)
WHERE h.drug_id = 1
ORDER BY r.scraped_at, h.scrape_run_id, h.source_row_number;
```

The upload code is split by responsibility under `src/drug_registry/exports/`:

| File | Responsibility |
| --- | --- |
| `files/scrape.py` | Write staged records to the final CSV |
| `files/archive.py` | Archive CSVs and validate receipts, rows and hashes |
| `dimensions/drugs.py` | Maintain drug IDs and manufacturer links in CSVs |
| `dimensions/manufacturers.py` | Maintain manufacturer IDs in CSVs |
| `postgres/dimensions.py` | Import dimension CSVs in one transaction |
| `postgres/bronze.py` | Coordinate validation and one transaction for Bronze and history |
| `postgres/history.py` | Match drugs and save run metadata and history records |

Table definitions and queries live in `src/drug_registry/sql/bronze/`,
`sql/dimensions/`, and `sql/history/`. All three SQL directories are packaged
with the application. The CLI and `scripts/upload_bronze.py` use the same upload
function, so retries also populate history.

To create the three dimension tables and import existing CSVs without scraping:

```powershell
.venv\Scripts\python.exe scripts\import_dimensions.py output
```

The importer creates all three tables and imports their rows in one transaction.
Repeating it adds no duplicate rows. Existing rows and links are retained, and
reusing an ID for a different description causes an error. Keep using the same
dimension CSVs across runs to preserve ID continuity.

The dimension importer is organized into:

```text
scripts/import_dimensions.py                 Command-line entry point
src/drug_registry/exports/postgres/dimensions.py
                                            CSV validation and import workflow
src/drug_registry/sql/dimensions/
  create_tables.sql                         Table definitions and transaction lock
  select_dimension.sql                      Read existing IDs and descriptions
  select_incoming.sql                       Check IDs supplied by an import
  insert_dimension.sql                      Insert dimensions without duplicates
  insert_links.sql                          Insert drug/manufacturer relationships
  count_rows.sql                            Report database row counts
```

SQL files are included in the installed Python package. Named braces such as
`{table}` are query templates filled with safely quoted SQL identifiers; row
values are passed separately as parameters. Edit `create_tables.sql` for table
definitions and the corresponding `DRUG_FIELDS`/CSV schema when adding drug
fields. `CREATE TABLE IF NOT EXISTS` creates new tables; changing its definitions
does not migrate existing tables, which require an explicit `ALTER TABLE`.

### Database integration tests

Run the suite in PowerShell with PostgreSQL running.

```powershell
$env:TEST_DATABASE_URL = .venv\Scripts\python.exe -c "from drug_registry.database import connection_string; print(connection_string())"
.venv\Scripts\python.exe -m unittest discover -s tests -v
Remove-Item Env:TEST_DATABASE_URL
```

Tests create and remove an isolated temporary database. The connection user must
have permission to create databases; the local Docker user has this permission.

### Persistent dimension files

The export folder also contains `dim_drug.csv` and `bridge_drug_manufacturer.csv`. Every scrape updates all three dimension-related CSVs automatically.

`dim_drug.csv` assigns a persistent `drug_id` to each distinct set of drug descriptions. It includes registration number, names, strength, dosage form, packaging and the other descriptive fields. Price, scrape status, authorization status, marketing status and manufacturer slots stay outside this dimension. Only records with successful detail fetches are added.

Registration numbers repeat in the source, including conflicting descriptions. Exact duplicate descriptions share an ID, while different descriptions receive separate IDs. A future description change therefore creates a new descriptive version. These rows have no validity dates yet.

`bridge_drug_manufacturer.csv` contains unique `drug_id, manufacturer_id` pairs. A drug with three manufacturers has three links. Existing IDs and previously observed links are retained during later and partial runs. The bridge represents accumulated observed relationships. It does not record when a relationship started or ended.

Updates use file locks and atomic replacement of individual CSVs. They write dimensions before links, so an interrupted update can be rerun to finish the related files. Keep all dimension files together between runs.

Every scrape also updates `dim_manufacturer.csv` beside the drug export. Existing manufacturer IDs are preserved. New, trimmed name-and-country pairs receive IDs above the current maximum, and pairs absent from a later run remain in the dimension. Repeating the same run adds no duplicate manufacturers.

All manufacturer slots are read automatically. Missing names are skipped and missing countries are stored as `null`. Matching uses the exact trimmed name and country, so a changed spelling or country creates a separate entry that may need review. The updater preserves either an existing `manufacturer_id` or `manufacturer_key` column.

The dimension is replaced after conversion succeeds. A lock prevents simultaneous dimension updates from assigning conflicting IDs. An interrupted process can leave a `.lock` file. Remove it only after confirming the updating process has stopped, then retry the update. Keep the dimension between runs because its saved IDs provide continuity.

## Local dbt MCP and CSV downloads

After loading the registry and building the dbt views, run these commands
from the project root. The setup script uses the Python dependencies from
[Run locally](#run-locally). Activate that environment first.

```powershell
python scripts/setup_dbt_mcp.py
docker compose up -d --build --wait dbt-mcp
docker compose exec -T dbt-mcp python dbt_mcp_service/smoke.py
```

Connect a local Streamable HTTP client to `http://127.0.0.1:8000/mcp`.
The service has no client authentication. Keep the port on loopback.
Download links work on this computer. Stop with `docker compose stop dbt-mcp`.

Setup uses the POSTGRES_* settings to grant a dedicated reader SELECT on
the current analytics views. It saves DBT_MCP_PASSWORD in the ignored
.env file. Rerun setup after rebuilding or adding views to refresh grants.
Rebuild the service after changing dbt files so its copy matches the project.

The MCP server exposes `list`, `get_node_details_dev`, `get_lineage_dev`
and `execute_readonly_sql` backed by the official dbt-mcp package. Use `model.drug_registry.latest_drugs` as an example node ID.
Refresh the tool list in an existing client after upgrading.

Use `rank_manufacturers` for registry-wide or geographic manufacturer rankings.
For clients that only expose `query_csv`, pass the following arguments to
get the leading Saudi and non-Saudi manufacturers by distinct registered
products, including ties. This calls the same ranking logic. The registry
does not measure the number of units manufactured.

```json
{
  "model": "manufacturer_rankings",
  "filters": {"scope": "saudi_vs_foreign", "metric": "products", "top_n": "1"}
}
```

With the dedicated `rank_manufacturers` tool, pass arguments directly.
For example, `{"metric":"registrations","scope":"global","top_n":1}`
returns every manufacturer tied for the most distinct registration numbers.
The query groups the full latest portfolio by manufacturer ID before ranking.
Each row includes the number of manufacturers evaluated, the tie count and
the number of relationships excluded due to missing manufacturer IDs.
The preview cap applies after ranking. Refresh the client tool list after upgrades.

Other metrics are `products` (distinct drug IDs), `scientific_names` and
`trade_names` (distinct trimmed, uppercased labels). Other scopes are `saudi`,
`foreign`, `saudi_vs_foreign` and `by_country`. These use manufacturing
location. A Saudi manufacturer can participate in a mixed-origin product.
The separate `saudi_manufacturers_product_counts` view restricts its product
set to exclusively Saudi manufacturing. Neither measure estimates sales.

Use `execute_readonly_sql` for custom metrics, joins, rankings and analytical CSVs.
Reserve `query_csv` for raw single-model downloads.
The client guidance is in `dbt_mcp_service/prompts.py`.

Provide a single PostgreSQL SELECT or
WITH query in `sql_query`. The service validates the query and turns approved
model names into dbt references before calling native dbt show. For example,

```sql
SELECT manufacturer_country, count(DISTINCT drug_id) AS product_count
FROM {{ ref('manufacturer_portfolio') }}
GROUP BY manufacturer_country
ORDER BY product_count DESC, manufacturer_country
LIMIT 10
```

The answer and CSV come from one execution. ChatGPT receives up to 100 rows
or 48 KB inline. Check `inline_complete` for preview coverage and
`limit_reached` for truncation by the tool's optional limit. Empty analytical
results have no download. The default maximum is 20,000 rows with a 16 MiB
budget for both PostgreSQL row JSON and the CSV. Queries run as the read-only
reader with a 15-second PostgreSQL statement timeout. Only approved models,
functions, expressions and simple ref calls are accepted.

For the [top 30 localization opportunities](../dbt_mcp_service/examples/localization_supply.sql),
call `query_csv` with `{"model": "localization_opportunities"}`. Omit columns and
filters so the scoring uses all eligible scientific names. Any Saudi or unknown
manufacturing origin disqualifies the entire group.

The screening weights are manufacturer scarcity (30%), country dependency
(25%), distinct registrations (20%), comparable median price (15%) and
dosage form and strength diversity (10%). Groups without a comparable price
pair receive zero price points. These weights are analytical choices.
Registration data alone cannot establish demand or commercial feasibility.

For ordinary dbt models, `query_csv` returns five preview rows, column names, a row count
and a download_url. Share that link with the user. For example, call
`query_csv` with the following arguments.

```json
{
  "model": "manufacturer_portfolio",
  "columns": ["trade_name", "scientific_name", "manufacturer_country"],
  "filters": {"manufacturer_country": "Saudi Arabia"}
}
```

Omit columns for the default business fields. All three export tools omit
`drug_id`, `manufacturer_id`, `scrape_run_id`, `previous_run_id` and
`source_row_number` from previews and CSVs by default. Public registration
numbers remain available. Set `include_internal_ids` to true for a technical
export. This is a presentation default based on output column names, not
an access restriction. Joins and calculations still use the original IDs.

Filters are exact matches combined
with AND. Each request returns the complete matching CSV or an error above
20,000 rows or 16 MiB. Empty results include headers. CSV uses UTF-8 with a
BOM and preserves raw field values. Import untrusted fields as text in
spreadsheet software. Links are private and expire after 15 minutes, on
restart, or earlier if the 64 MiB cache fills.

### Temporary ChatGPT connection from Windows

Open Docker Desktop, then open a PowerShell terminal in the project root.
Run `start` only when you need a new URL. It replaces the previous test
connection. Both start and status open an MCP session, check the tools,
count records in latest_drugs through SQL and download the result as CSV.

```powershell
.\.venv\Scripts\python.exe scripts\chatgpt_tunnel.py start
Get-Content .venv\chatgpt-mcp-url.txt -Raw | Set-Clipboard
```

In [ChatGPT Plugins](https://chatgpt.com/plugins), select **+** and
**Add custom MCP server**. Use the public URL option, paste the entire URL,
choose **No authentication**, review the warning and create the plugin.
Confirm that `execute_readonly_sql`, `rank_manufacturers` and `query_csv`
are listed. Start a new chat with this connection enabled.

Anyone with the full URL can use the read-only tools. Keep it private.
The free Pinggy tunnel terminates HTTPS and can see forwarded traffic.
Use it for testing with public data only. Access lasts up to one hour and
can end earlier if the host sleeps, Docker stops or the domain rotates.
After a restart, paste the new URL into ChatGPT. Use these commands to
check the connection or stop public access while keeping local MCP running.

```powershell
.\.venv\Scripts\python.exe scripts\chatgpt_tunnel.py status
.\.venv\Scripts\python.exe scripts\chatgpt_tunnel.py stop
```

### Maintaining dbt MCP

The service requires Python 3.13. The server serializes dbt CLI calls and
limits simultaneous raw CSV exports to four. The exports module
uses PostgreSQL COPY for CSV formatting. Timestamps use PostgreSQL offsets
such as `+00`. The downloads module owns the temporary file cache.

The Docker build uses uv and the Linux dependency lock. After changing
either requirements.txt file, rerun the command at the top of
`dbt_mcp_service/requirements.lock` from the project root, then rebuild.
The builder strips debug symbols and removes selected test data and headers.
Keep the smoke test in the release checks when upgrading native dependencies.

Rust-backed dependencies include dbt-extractor for parsing, pydantic-core
for validation and rpds-py for persistent data structures. The build uses
uv and the development checks use Ruff. Neither tool ships in the runtime.

Run these checks from the project root with the service dependencies installed.

```powershell
uvx ruff check dbt_mcp_service
uvx ruff format --check dbt_mcp_service
python -m unittest discover -s dbt_mcp_service/tests
docker compose exec -T dbt-mcp python dbt_mcp_service/smoke.py
```
