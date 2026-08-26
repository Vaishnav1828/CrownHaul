"""Oracle connection helpers.

Set CROWNHAUL_DB_USER, CROWNHAUL_DB_PASSWORD, and optionally
CROWNHAUL_DB_DSN before running an application or demo.
"""

from __future__ import annotations

import os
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


def get_connection(
    *,
    user: str | None = None,
    password: str | None = None,
    dsn: str | None = None,
) -> oracledb.Connection:
    """Open an Oracle connection using explicit values or environment values.

    Credentials deliberately have no source-code defaults.  The DSN defaults
    to the existing local XE PDB only when CROWNHAUL_DB_DSN is not supplied.
    """

    resolved_user = user or os.getenv("CROWNHAUL_DB_USER")
    resolved_password = password or os.getenv("CROWNHAUL_DB_PASSWORD")
    resolved_dsn = dsn or os.getenv("CROWNHAUL_DB_DSN", DEFAULT_DSN)

    if not resolved_user or not resolved_password:
        raise DatabaseConfigurationError(
            "Set CROWNHAUL_DB_USER and CROWNHAUL_DB_PASSWORD before "
            "connecting to CrownHaul Oracle."
        )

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
