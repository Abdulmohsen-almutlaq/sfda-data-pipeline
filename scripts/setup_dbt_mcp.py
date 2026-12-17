"""Grant the local CSV reader access to the current dbt views after a build."""
import os
import secrets
from pathlib import Path

import psycopg
from dotenv import dotenv_values, set_key
from psycopg import sql

ROOT = Path(__file__).resolve().parents[1]


def provision(conn, password):
    if not conn.execute("SELECT 1 FROM pg_roles WHERE rolname='sfda_csv_reader'").fetchone():
        conn.execute(sql.SQL("CREATE ROLE sfda_csv_reader LOGIN NOINHERIT PASSWORD {}")
                     .format(sql.Literal(password)))
    conn.execute("ALTER ROLE sfda_csv_reader SET default_transaction_read_only = on")
    conn.execute("GRANT USAGE ON SCHEMA analytics TO sfda_csv_reader")
    for model in sorted((ROOT / "dbt/models").glob("*.sql")):
        conn.execute(sql.SQL("GRANT SELECT ON analytics.{} TO sfda_csv_reader")
                     .format(sql.Identifier(model.stem)))


if __name__ == "__main__":
    env = ROOT / ".env"
    settings = {**dotenv_values(env), **os.environ}
    password = settings.get("DBT_MCP_PASSWORD")
    with psycopg.connect(
        host=settings.get("POSTGRES_HOST", "127.0.0.1"),
        port=settings.get("POSTGRES_PORT", "5432"),
        dbname=settings.get("POSTGRES_DB", "drug_registry"),
        user=settings.get("POSTGRES_USER", "drug_registry"),
        password=settings.get("POSTGRES_PASSWORD", "drug_registry_local"),
    ) as conn:
        if not password:
            if conn.execute("SELECT 1 FROM pg_roles WHERE rolname='sfda_csv_reader'").fetchone():
                raise SystemExit("Restore DBT_MCP_PASSWORD for the existing reader first.")
            password = secrets.token_urlsafe(32)
            set_key(env, "DBT_MCP_PASSWORD", password)
        provision(conn, password)
    print("Granted access to the current analytics views.")
