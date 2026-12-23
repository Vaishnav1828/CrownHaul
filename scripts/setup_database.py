"""Create the whole CrownHaul database in one command.

Runs, in order: the base schema, the CSV data load, the advanced Oracle
objects (sequences, triggers, package, views, indexes, roles) and the demo
accounts (scripts/seed_accounts.py).

    python -m scripts.setup_database            # into an empty CrownHaul schema
    python -m scripts.setup_database --reset    # DROP every object in the schema first

--reset permanently deletes all tables and data owned by the configured
CROWNHAUL_DB_USER, so it asks you to type the schema name to confirm
(or pass --yes in scripts).
"""

from __future__ import annotations

import argparse
import runpy
from pathlib import Path

from app.db import get_connection
from scripts import seed_accounts
from scripts.apply_sql import apply_script

ROOT = Path(__file__).resolve().parent.parent

DROP_ALL = """
BEGIN
    FOR o IN (SELECT object_name, object_type FROM user_objects
               WHERE object_type IN ('MATERIALIZED VIEW', 'VIEW', 'PACKAGE', 'SEQUENCE',
                                     'PROCEDURE', 'FUNCTION', 'TRIGGER')
                 AND object_name NOT LIKE 'ISEQ$$%'
               ORDER BY DECODE(object_type, 'MATERIALIZED VIEW', 1, 'VIEW', 2, 3)) LOOP
        EXECUTE IMMEDIATE 'DROP ' || o.object_type || ' "' || o.object_name || '"';
    END LOOP;
    FOR t IN (SELECT table_name FROM user_tables WHERE table_name NOT LIKE 'MLOG$%') LOOP
        EXECUTE IMMEDIATE 'DROP TABLE "' || t.table_name || '" CASCADE CONSTRAINTS PURGE';
    END LOOP;
END;
"""


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--reset", action="store_true", help="drop every object in the schema first")
    parser.add_argument("--yes", action="store_true", help="skip the --reset confirmation prompt")
    args = parser.parse_args()

    seed_accounts.admin_password()  # stop before touching the database if it is unsafe

    connection = get_connection()
    cursor = connection.cursor()
    cursor.execute("SELECT USER FROM dual")
    schema = cursor.fetchone()[0]
    cursor.execute("SELECT COUNT(*) FROM user_tables")
    existing_tables = cursor.fetchone()[0]

    if existing_tables and not args.reset:
        raise SystemExit(f"Schema {schema} already has {existing_tables} table(s). "
                         "Use --reset to drop everything and rebuild it.")
    if args.reset:
        if not args.yes:
            answer = input(f"This permanently deletes ALL tables and data in schema {schema}. "
                           f"Type {schema} to continue: ")
            if answer.strip().upper() != schema:
                raise SystemExit("Cancelled; nothing was changed.")
        cursor.execute(DROP_ALL)
        print(f"Dropped all objects in {schema}.")
    connection.close()

    print("1/4 base schema ...")
    apply_script(ROOT / "CrownHaul_schema_oracle21c.sql")
    print("2/4 loading dataset/*.csv ...")
    runpy.run_path(str(ROOT / "load_data.py"), run_name="__main__")
    print("3/4 advanced objects (sequences, triggers, package, views, indexes, roles) ...")
    apply_script(ROOT / "CrownHaul_advanced_oracle21c.sql")
    print("4/4 demo accounts and password hashes ...")
    counts = seed_accounts.seed()
    print(f"    admin + {counts['vendors']} vendor accounts; {counts['rehashed']} passwords hashed")

    connection = get_connection()
    cursor = connection.cursor()
    cursor.execute("SELECT object_type || ' ' || object_name FROM user_objects WHERE status <> 'VALID'")
    invalid = [row[0] for row in cursor]
    connection.close()
    if invalid:
        raise SystemExit("Setup finished but these objects are INVALID: " + ", ".join(invalid))
    print(f"\nCrownHaul database ready in schema {schema}.")


if __name__ == "__main__":
    main()
