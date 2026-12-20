# Run the SFDA pipeline in Airflow

Airflow decides which job runs next and records its status, duration and logs.
The [scraper](../src/drug_registry/cli/scrape.py) still owns the upload, and
[dbt](../dbt/models/) still owns the analytical views and data tests.

## Open the dashboard

From the project root in PowerShell, start Docker Desktop and run the commands
below. On a fresh checkout, follow [first-time setup](#first-time-setup) first.

```powershell
docker compose up -d --wait airflow
docker compose exec -T airflow cat /opt/airflow/state/passwords.json
```

Open [Airflow](http://127.0.0.1:8080). Sign in as **sfda** using the value
beside `sfda` in the JSON file. Keep the password private.

**Every new trigger starts a full scrape.** Remove any previous automated
validation triggers before enabling this DAG. Historical runs keep their old task names.

1. Click **Dags** and open **sfda_pipeline**. Inspect **Graph** first.
2. When ready to collect every page, unpause the DAG and click **Trigger**.
3. Open **Runs**, select the new run and open **Graph**.
4. Select **build_and_test** and open **Logs** to read the dbt summary.

## Read the DAG

The [Python file](dags/sfda_pipeline.py) defines three commands. Airflow reads
the file to discover tasks. It executes the commands when a run starts.

```python
check_connection >> scrape_and_load >> build_and_test
```

Each arrow requires the previous task to succeed. The tasks share data through
PostgreSQL and the archive directory. Only task status and logs are needed in
Airflow, so the operators disable automatic output capture in XCom.

| Task | What to look for in the logs |
| --- | --- |
| `check_connection` | `dbt debug --connection` checks the connection to the registry database. It retries once after 30 seconds. |
| `scrape_and_load` | The scraper collects **all pages**, writes the latest CSV, archives the run and uploads it to PostgreSQL. |
| `build_and_test` | After a successful upload, `dbt build` builds and tests the analytical views. |

**Refresh changes the registry.** It uses the same `output/` directory and
PostgreSQL database as the command-line pipeline. Avoid running a separate
scrape or cron job at the same time. A failed dbt build does not roll back
an upload that already committed.

If a dbt task fails, read its logs, fix the cause and clear only that task to
rerun it. A new refresh creates another snapshot. If the upload fails, inspect
the archive and [recovery instructions](../docs/README.md#saved-results)
before starting another scrape.

## First-time setup

Use Docker Compose v2. After the first build, you can check the existing
data separately without triggering a scrape with `docker compose run --rm -T dbt test`.

Airflow stores task history in the `airflow` database on the same PostgreSQL
server as `drug_registry`. The setup script creates a separate login and saves
its generated password in the ignored `.env` file. The scraper and dbt jobs
still use the registry credentials. From PowerShell with the
[project Python environment](../docs/README.md#run-locally) installed, run

```powershell
docker compose up -d --wait postgres
.\.venv\Scripts\python.exe scripts/setup_airflow.py
docker compose up -d --build --wait airflow
```

Keep the metadata password in `.env`. Back up both databases when moving
the shared server. If upgrading from the separate Airflow container, stop
Airflow and restore its metadata dump into the empty `airflow` database
before starting the new service. The dashboard uses a separate
password generated on first start. The original scraper, dbt and MCP can run
without the optional Airflow profile.

## Operate locally

Run ` .\scripts\watch_airflow.ps1 ` in PowerShell from the project root.
It shows recent task output and follows new events until you press Ctrl+C.
Add `-History` to print only the matching lines from the last 500 Docker log
entries. For previous containers, open **Runs → task → Logs** in Airflow.
The scraper reports every 15 seconds during page collection. The ETA covers
fetching only. CSV export, PostgreSQL upload and dbt follow separately.

| Goal | Command from the project root |
| --- | --- |
| Check the containers | `docker compose ps airflow postgres` |
| Inspect DAG import errors | `docker compose exec -T airflow airflow dags list-import-errors` |
| Trigger a full scrape from the terminal | `docker compose exec -T airflow airflow dags trigger sfda_pipeline` |
| Rebuild after changes to scraper code, dbt models or dependencies | `docker compose up -d --build --wait airflow` |
| Stop Airflow after tasks finish | `docker compose stop airflow` |

The [DAG file](dags/sfda_pipeline.py) is mounted directly. Airflow picks up
edits without an image rebuild. The task commands use a separate Python
environment inside the slim image. No Docker socket, Redis or Celery workers
are required. Named volumes preserve task logs, login credentials and history.
Avoid `docker compose down -v` because it can also delete the registry volume.

This local learning setup uses Airflow standalone with one LocalExecutor slot.
The UI listens on loopback. It is intended for a trusted developer machine.
Only load trusted DAGs because tasks have access to registry credentials.
On Linux, the mounted output directory must be writable by container UID 50000.

The DAG is manual and accepts one active run at a time. Keep catchup disabled
because scraping today's registry cannot reproduce a past snapshot.
