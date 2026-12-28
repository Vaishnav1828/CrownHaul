"""Oracle connection helpers.

Set CROWNHAUL_DB_USER, CROWNHAUL_DB_PASSWORD, and optionally
CROWNHAUL_DB_DSN before running an application or demo.
"""

from __future__ import annotations

import os
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

import oracledb
from dotenv import load_dotenv


DEFAULT_DSN = "localhost:1521/xepdb1"
PROJECT_ROOT = Path(__file__).resolve().parent.parent

# Load local development configuration once without overriding explicitly set
# process environment variables (which remain the preferred deployment path).
load_dotenv(PROJECT_ROOT / ".env", override=False)


class DatabaseConfigurationError(RuntimeError):
    """Raised when the connection environment has not been configured."""


_pool: oracledb.ConnectionPool | None = None
_pool_lock = threading.Lock()


def _pooled_connection(user: str, password: str, dsn: str, pool_max: int) -> oracledb.Connection:
    """Borrow a connection from one shared pool; closing it returns it to the pool."""

    global _pool
    with _pool_lock:
        if _pool is None:
            _pool = oracledb.create_pool(user=user, password=password, dsn=dsn, min=0, max=pool_max, increment=1)
    return _pool.acquire()


def get_connection(
    *,
    user: str | None = None,
    password: str | None = None,
    dsn: str | None = None,
) -> oracledb.Connection:
    """Open an Oracle connection using explicit values or environment values.

    Credentials deliberately have no source-code defaults.  The DSN defaults
    to the existing local XE PDB only when CROWNHAUL_DB_DSN is not supplied.

    With CROWNHAUL_DB_POOL_MAX set, connections made from the environment
    settings are reused from a pool of at most that many. A hosted database is
    slow to connect to and limits how many sessions may be open.
    """

    resolved_user = user or os.getenv("CROWNHAUL_DB_USER")
    resolved_password = password or os.getenv("CROWNHAUL_DB_PASSWORD")
    resolved_dsn = dsn or os.getenv("CROWNHAUL_DB_DSN", DEFAULT_DSN)

    if not resolved_user or not resolved_password:
        raise DatabaseConfigurationError(
            "Set CROWNHAUL_DB_USER and CROWNHAUL_DB_PASSWORD before "
            "connecting to CrownHaul Oracle."
        )

    pool_max = int(os.getenv("CROWNHAUL_DB_POOL_MAX") or 0)
    if pool_max > 0 and not (user or password or dsn):
        return _pooled_connection(resolved_user, resolved_password, resolved_dsn, pool_max)

    return oracledb.connect(
        user=resolved_user,
        password=resolved_password,
        dsn=resolved_dsn,
    )


@contextmanager
def oracle_connection(**connection_options: str) -> Iterator[oracledb.Connection]:
    """Yield a connection and always close it after the calling operation."""

    connection = get_connection(**connection_options)
    try:
        yield connection
    finally:
        connection.close()
