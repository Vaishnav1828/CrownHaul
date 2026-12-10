"""Create the demo logins and give every account a real password hash.

* every user still holding the load_data.py placeholder gets the demo
  password, hashed with PBKDF2 (one hash shared by the demo accounts so
  seeding stays fast; real sign-ups would each get their own salt);
* one ADMIN account: admin@crownhaul.example;
* one VENDOR account per vendor, signing in with the vendor's email
  (vendor1@example.com ...) and linked to that vendor.

The demo password is CrownHaul@2026 unless CROWNHAUL_DEMO_PASSWORD is set.
Safe to run again: existing accounts and passwords are left alone.

    python -m scripts.seed_accounts
"""

from __future__ import annotations

import os

from app.auth import ALGORITHM, hash_password
from app.db import get_connection

DEFAULT_DEMO_PASSWORD = "CrownHaul@2026"
ADMIN_EMAIL = "admin@crownhaul.example"


def seed(connection=None) -> dict[str, int]:
    password = os.getenv("CROWNHAUL_DEMO_PASSWORD", DEFAULT_DEMO_PASSWORD)
    demo_hash = hash_password(password)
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
            email=ADMIN_EMAIL, h=demo_hash,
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
          f"{ADMIN_EMAIL}, vendor<N>@example.com, customer<N>@example.com")
