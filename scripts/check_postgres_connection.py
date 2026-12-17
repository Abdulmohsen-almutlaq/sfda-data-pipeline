

import psycopg

from drug_registry.database import connection_string


def main() -> None:
    with psycopg.connect(connection_string(), connect_timeout=10) as connection:
        with connection.cursor() as cursor:
            cursor.execute("SELECT current_database(), version()")
            database, version = cursor.fetchone()
            print(f"Connected to {database}: {version}")
            cursor.execute(
                "SELECT schemaname, tablename FROM pg_tables "
                "WHERE schemaname NOT IN ('pg_catalog', 'information_schema') "
                "ORDER BY schemaname, tablename"
            )
            for schema, table in cursor.fetchall():
                print(f"  {schema}.{table}")


if __name__ == "__main__":
    main()
