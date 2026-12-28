"""Create the demo logins and give every account a real password hash.

* every user still holding the load_data.py placeholder gets the demo
  password, hashed with PBKDF2 (one hash shared by the demo accounts so
  seeding stays fast; real sign-ups would each get their own salt);
* one ADMIN account: admin@crownhaul.example, with CROWNHAUL_ADMIN_PASSWORD
  as its password (the demo password if unset, on a local database only);
* one VENDOR account per vendor, signing in with the vendor's email
  (vendor1@example.com ...) and linked to that vendor.

The demo password is CrownHaul@2026 unless CROWNHAUL_DEMO_PASSWORD is set.
Safe to run again: existing accounts and passwords are left alone.

    python -m scripts.seed_accounts
"""

from __future__ import annotations

import os

from app.auth import ALGORITHM, hash_password
from app.db import DEFAULT_DSN, get_connection

DEFAULT_DEMO_PASSWORD = "CrownHaul@2026"
ADMIN_EMAIL = "admin@crownhaul.example"


def admin_password() -> str:
    """The admin password; the published demo password is refused for a hosted database."""

    demo = os.getenv("CROWNHAUL_DEMO_PASSWORD", DEFAULT_DEMO_PASSWORD)
    password = os.getenv("CROWNHAUL_ADMIN_PASSWORD") or demo
    dsn = os.getenv("CROWNHAUL_DB_DSN", DEFAULT_DSN).lower()
    is_local = "localhost" in dsn or "127.0.0.1" in dsn
    if not is_local and password in (demo, DEFAULT_DEMO_PASSWORD):
        raise SystemExit("Set CROWNHAUL_ADMIN_PASSWORD to a private password first: the demo password is "
                         "published in the README, so anyone could log in as admin on a hosted database.")
    return password


def seed(connection=None) -> dict[str, int]:
    password = os.getenv("CROWNHAUL_DEMO_PASSWORD", DEFAULT_DEMO_PASSWORD)
    demo_hash = hash_password(password)
    admin_hash = hash_password(admin_password())
    owns = connection is None
    connection = connection or get_connection()
    try:
        cursor = connection.cursor()
        cursor.execute("UPDATE users SET password_hash = :h WHERE password_hash NOT LIKE :p",
                       h=demo_hash, p=f"{ALGORITHM}$%")
        rehashed = cursor.rowcount
        cursor.execute(
            """
            INSERT INTO users (user_id, name, email, password_hash, phone, role)
            SELECT (SELECT NVL(MAX(user_id), 0) + 1 FROM users), 'CrownHaul Admin', :email, :h, NULL, 'ADMIN'
              FROM dual
             WHERE NOT EXISTS (SELECT 1 FROM users WHERE LOWER(email) = :email)
            """,
            email=ADMIN_EMAIL, h=admin_hash,
        )
        admins = cursor.rowcount
        cursor.execute(
            """
            INSERT INTO users (user_id, name, email, password_hash, phone, role, vendor_id)
            SELECT (SELECT NVL(MAX(user_id), 0) FROM users) + ROW_NUMBER() OVER (ORDER BY v.vendor_id),
                   v.vendor_name, LOWER(v.email), :h, v.phone, 'VENDOR', v.vendor_id
              FROM vendors v
             WHERE v.email IS NOT NULL
               AND NOT EXISTS (SELECT 1 FROM users u WHERE LOWER(u.email) = LOWER(v.email))
            """,
            h=demo_hash,
        )
        vendors = cursor.rowcount
        connection.commit()
        return {"rehashed": rehashed, "admins": admins, "vendors": vendors}
    finally:
        if owns:
            connection.close()


if __name__ == "__main__":
    counts = seed()
    print(f"Password hashes set: {counts['rehashed']}; admin accounts created: {counts['admins']}; "
          f"vendor accounts created: {counts['vendors']}.")
    print(f"Demo logins (password {os.getenv('CROWNHAUL_DEMO_PASSWORD', DEFAULT_DEMO_PASSWORD)}): "
          f"vendor<N>@example.com, customer<N>@example.com")
    print(f"Admin login: {ADMIN_EMAIL} (CROWNHAUL_ADMIN_PASSWORD, or the demo password if unset)")
