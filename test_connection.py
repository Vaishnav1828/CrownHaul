"""Verify Oracle access using the shared, environment-based connection helper."""

from app.db import oracle_connection


with oracle_connection() as connection:
    with connection.cursor() as cursor:
        cursor.execute("SELECT USER, SYS_CONTEXT('USERENV', 'CON_NAME') FROM dual")
        result = cursor.fetchone()

print("Connected successfully!")
print("User:", result[0])
print("Container:", result[1])
