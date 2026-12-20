"""Orchestrate the existing SFDA scraper and dbt project."""

from datetime import datetime, timedelta, timezone

from airflow.providers.standard.operators.bash import BashOperator
from airflow.sdk import DAG

DBT = "/opt/airflow/jobs/bin/dbt"


with DAG(
    dag_id="sfda_pipeline",
    description="Full SFDA scrape, PostgreSQL upload, dbt build and quality checks.",
    start_date=datetime(2026, 1, 1, tzinfo=timezone.utc),
    schedule=None,
    catchup=False,
    max_active_runs=1,
    tags=["sfda", "dbt"],
    default_args={"do_xcom_push": False, "retries": 0},
) as dag:
    check_connection = BashOperator(
        task_id="check_connection",
        bash_command=f"{DBT} debug --connection",
        cwd="/opt/sfda/dbt",
        retries=1,
        retry_delay=timedelta(seconds=30),
        execution_timeout=timedelta(minutes=2),
    )

    # One invocation creates one archived run. Never retry a scrape automatically.
    scrape_and_load = BashOperator(
        task_id="scrape_and_load",
        bash_command="PYTHONPATH=/opt/sfda/src /opt/airflow/jobs/bin/python -m drug_registry.cli.scrape",
        cwd="/opt/sfda",
        execution_timeout=timedelta(hours=3),
    )
    build_and_test = BashOperator(
        task_id="build_and_test",
        bash_command=f"{DBT} build",
        cwd="/opt/sfda/dbt",
        execution_timeout=timedelta(minutes=30),
    )

    check_connection >> scrape_and_load >> build_and_test
