"""The audit log. Plain parameterized SQL, no ORM."""

from collections.abc import Iterator
from contextlib import contextmanager

import psycopg
from psycopg_pool import ConnectionPool, PoolTimeout

from app.errors import DatabaseUnavailable

COLUMNS = "id, vmid, action, requested_by, requested_at, status, proxmox_upid, duration_ms, error"


class AuditRepo:
    def __init__(self, pool: ConnectionPool) -> None:
        self._pool = pool

    @contextmanager
    def _connection(self) -> Iterator[psycopg.Connection]:
        try:
            with self._pool.connection() as conn:
                yield conn
        except (psycopg.OperationalError, PoolTimeout) as exc:
            raise DatabaseUnavailable() from exc

    def create(self, vmid: int, action: str, requested_by: str) -> int:
        with self._connection() as conn:
            row = conn.execute(
                "INSERT INTO operations (vmid, action, requested_by) "
                "VALUES (%s, %s, %s) RETURNING id",
                (vmid, action, requested_by),
            ).fetchone()
        return row["id"]

    def finish(
        self,
        operation_id: int,
        status: str,
        upid: str | None,
        duration_ms: int,
        error: str | None,
    ) -> None:
        with self._connection() as conn:
            conn.execute(
                "UPDATE operations SET status = %s, proxmox_upid = %s, duration_ms = %s, "
                "error = %s WHERE id = %s",
                (status, upid, duration_ms, error, operation_id),
            )

    def list(self, vmid: int | None, limit: int) -> list[dict]:
        # Two fixed statements, so the filtered one can use the (vmid, requested_at) index.
        with self._connection() as conn:
            if vmid is None:
                query = f"SELECT {COLUMNS} FROM operations ORDER BY id DESC LIMIT %s"
                return conn.execute(query, (limit,)).fetchall()
            query = (
                f"SELECT {COLUMNS} FROM operations WHERE vmid = %s "
                "ORDER BY requested_at DESC, id DESC LIMIT %s"
            )
            return conn.execute(query, (vmid, limit)).fetchall()

    def ping(self) -> None:
        with self._connection() as conn:
            conn.execute("SELECT 1")
