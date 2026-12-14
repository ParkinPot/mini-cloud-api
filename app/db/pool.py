"""PostgreSQL connection pool and schema migrations."""

from pathlib import Path

from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

MIGRATIONS = Path(__file__).resolve().parents[2] / "migrations"
# Any constant works; it only has to be the same in every process that migrates.
MIGRATION_LOCK = 7_204_113


def create_pool(database_url: str, size: int) -> ConnectionPool:
    return ConnectionPool(
        database_url,
        min_size=1,
        max_size=size,
        timeout=2.0,  # fail a request quickly rather than queue behind a dead database
        kwargs={"row_factory": dict_row, "connect_timeout": 2},
        check=ConnectionPool.check_connection,
        open=True,
    )


def apply_migrations(pool: ConnectionPool, timeout: float = 30.0) -> None:
    with pool.connection(timeout=timeout) as conn:
        conn.execute("SELECT pg_advisory_xact_lock(%s)", (MIGRATION_LOCK,))
        for script in sorted(MIGRATIONS.glob("*.sql")):
            conn.execute(script.read_text(encoding="utf-8"))
