"""Create dimension and scrape history tables without importing historical CSVs."""

import psycopg

from drug_registry.database import connection_string, load_query


def main() -> None:
    with psycopg.connect(connection_string(), connect_timeout=10) as connection:
        with connection.cursor() as cursor:
            cursor.execute(load_query("bronze", "create_tables.sql"))
            cursor.execute(load_query("dimensions", "create_tables.sql"))
            cursor.execute(load_query("history", "create_tables.sql"))
    print("Dimension, Bronze and scrape history tables are ready.")


if __name__ == "__main__":
    main()
