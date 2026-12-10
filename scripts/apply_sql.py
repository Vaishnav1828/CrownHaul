"""Run a SQL*Plus-style script (statements end with ';', PL/SQL units with '/').

    python -m scripts.apply_sql CrownHaul_schema_oracle21c.sql
    python -m scripts.apply_sql CrownHaul_advanced_oracle21c.sql

Uses the same CROWNHAUL_DB_* settings as the application.  Stops at the
first error and prints the statement that failed.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

from app.db import get_connection

PLSQL_START = re.compile(
    r"^\s*(CREATE\s+(OR\s+REPLACE\s+)?(PACKAGE|TRIGGER|PROCEDURE|FUNCTION|TYPE)\b|BEGIN\b|DECLARE\b)",
    re.IGNORECASE,
)


def split_script(text: str) -> list[str]:
    """Split a script into executable statements without trailing terminators."""

    statements: list[str] = []
    buffer: list[str] = []
    in_plsql = False
    for line in text.splitlines():
        stripped = line.strip()
        if not buffer:
            if not stripped or stripped.startswith("--"):
                continue
            in_plsql = bool(PLSQL_START.match(line))
        if in_plsql:
            if stripped == "/":
                statements.append("\n".join(buffer).strip())
                buffer = []
            else:
                buffer.append(line)
            continue
        if stripped.startswith("--"):
            continue
        buffer.append(line)
        if stripped.endswith(";"):
            statement = "\n".join(buffer).strip()
            statements.append(statement[:-1].rstrip())
            buffer = []
    if "".join(buffer).strip():
        raise ValueError("Script ends with an unterminated statement:\n" + "\n".join(buffer))
    return statements


def apply_script(path: str | Path, connection=None) -> int:
    statements = split_script(Path(path).read_text(encoding="utf-8"))
    owns = connection is None
    connection = connection or get_connection()
    try:
        with connection.cursor() as cursor:
            for number, statement in enumerate(statements, start=1):
                head = statement.split()[0].upper()
                if head in {"COMMIT"}:
                    connection.commit()
                    continue
                try:
                    cursor.execute(statement)
                    if head == "SELECT":
                        cursor.fetchall()
                except Exception:
                    print(f"Statement {number} failed:\n{statement[:400]}", file=sys.stderr)
                    raise
        connection.commit()
        return len(statements)
    finally:
        if owns:
            connection.close()


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("usage: python -m scripts.apply_sql <script.sql>")
    count = apply_script(sys.argv[1])
    print(f"Applied {count} statement(s) from {sys.argv[1]}.")
