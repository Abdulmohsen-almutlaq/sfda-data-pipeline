"""Provision Airflow metadata on the registry PostgreSQL server."""

import os
import secrets
from pathlib import Path
from urllib.parse import quote

import psycopg
from dotenv import dotenv_values, set_key
from psycopg import sql


def main():
    env = Path(__file__).resolve().parents[1] / ".env"
    settings = {**dotenv_values(env), **os.environ}
    password = settings.get("AIRFLOW_DB_PASSWORD")
    server = {
        "host": settings.get("POSTGRES_HOST", "127.0.0.1"),
        "port": settings.get("POSTGRES_PORT", "5432"),
        "connect_timeout": 10,
    }
    registry = settings.get("POSTGRES_DB", "drug_registry")
    if registry == "airflow":
        raise SystemExit("Choose a separate registry database name.")
    with psycopg.connect(
        **server,
        dbname=registry,
        user=settings.get("POSTGRES_USER", "drug_registry"),
        password=settings.get("POSTGRES_PASSWORD", "drug_registry_local"),
        autocommit=True,
    ) as conn:
        role = conn.execute(
            "SELECT rolsuper, rolcreatedb, rolcreaterole FROM pg_roles WHERE rolname='airflow'"
        ).fetchone()
        if role and (any(role) or not password):
            raise SystemExit("Check the existing airflow role and AIRFLOW_DB_PASSWORD.")
        if not password:
            password = secrets.token_hex(32)
            set_key(env, "AIRFLOW_DB_PASSWORD", password)
        if quote(password, safe="") != password:
            raise SystemExit("Use a URL-safe AIRFLOW_DB_PASSWORD.")
        if not role:
            conn.execute(
                sql.SQL("CREATE ROLE airflow LOGIN PASSWORD {}").format(
                    sql.Literal(password)
                )
            )
        owner = conn.execute(
            "SELECT pg_get_userbyid(datdba) FROM pg_database WHERE datname='airflow'"
        ).fetchone()
        if not owner:
            conn.execute("CREATE DATABASE airflow OWNER airflow")
        elif owner[0] != "airflow":
            raise SystemExit("The existing airflow database has a different owner.")
    with psycopg.connect(
        **server, dbname="airflow", user="airflow", password=password
    ) as conn:
        conn.execute("REVOKE ALL ON DATABASE airflow FROM PUBLIC")
    print("Airflow metadata database and login are ready.")


if __name__ == "__main__":
    main()
