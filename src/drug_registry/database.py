"""PostgreSQL connection settings and packaged SQL queries."""

import os
from importlib.resources import files
from pathlib import Path

from dotenv import load_dotenv
from psycopg import sql
from psycopg.conninfo import make_conninfo


def load_query(group: str, filename: str, **identifiers: sql.Composable) -> sql.Composed:
    """Load packaged SQL with safely quoted identifiers and separate row values."""
    resource = files("drug_registry").joinpath("sql").joinpath(group).joinpath(filename)
    return sql.SQL(resource.read_text(encoding="utf-8")).format(**identifiers)


def connection_string() -> str:
    """Use DATABASE_URL or the same POSTGRES_* settings as Docker Compose."""
    load_dotenv(Path(__file__).resolve().parents[2] / ".env")
    if url := os.getenv("DATABASE_URL"):
        return url
    return make_conninfo(
        host=os.getenv("POSTGRES_HOST", "127.0.0.1"),
        port=os.getenv("POSTGRES_PORT", "5432"),
        dbname=os.getenv("POSTGRES_DB", "drug_registry"),
        user=os.getenv("POSTGRES_USER", "drug_registry"),
        password=os.getenv("POSTGRES_PASSWORD", "drug_registry_local"),
    )
