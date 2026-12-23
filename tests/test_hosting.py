"""Connection pooling and the admin password rule used when CrownHaul is hosted."""

import os
import unittest
from unittest.mock import patch

from app import db
from scripts import seed_accounts

DB_ENV = {"CROWNHAUL_DB_USER": "u", "CROWNHAUL_DB_PASSWORD": "p", "CROWNHAUL_DB_DSN": "db.example.com/x"}


class ConnectionPoolTests(unittest.TestCase):
    def setUp(self) -> None:
        patcher = patch.object(db, "_pool", None)
        patcher.start()
        self.addCleanup(patcher.stop)

    @patch.object(db.oracledb, "connect")
    @patch.object(db.oracledb, "create_pool")
    def test_pool_is_created_once_and_reused(self, create_pool, connect) -> None:
        with patch.dict(os.environ, {**DB_ENV, "CROWNHAUL_DB_POOL_MAX": "8"}, clear=True):
            db.get_connection()
            db.get_connection()
        create_pool.assert_called_once()
        self.assertEqual(create_pool.call_args.kwargs["max"], 8)
        self.assertEqual(create_pool.return_value.acquire.call_count, 2)
        connect.assert_not_called()

    @patch.object(db.oracledb, "connect")
    @patch.object(db.oracledb, "create_pool")
    def test_no_pool_unless_configured(self, create_pool, connect) -> None:
        with patch.dict(os.environ, DB_ENV, clear=True):
            db.get_connection()
        connect.assert_called_once()
        create_pool.assert_not_called()


class AdminPasswordTests(unittest.TestCase):
    def test_hosted_database_refuses_the_published_password(self) -> None:
        for extra in ({}, {"CROWNHAUL_ADMIN_PASSWORD": seed_accounts.DEFAULT_DEMO_PASSWORD}):
            with patch.dict(os.environ, {**DB_ENV, **extra}, clear=True), self.assertRaises(SystemExit):
                seed_accounts.admin_password()

    def test_hosted_database_uses_the_private_password(self) -> None:
        with patch.dict(os.environ, {**DB_ENV, "CROWNHAUL_ADMIN_PASSWORD": "private"}, clear=True):
            self.assertEqual(seed_accounts.admin_password(), "private")

    def test_local_database_keeps_the_demo_password(self) -> None:
        with patch.dict(os.environ, {}, clear=True):
            self.assertEqual(seed_accounts.admin_password(), seed_accounts.DEFAULT_DEMO_PASSWORD)


if __name__ == "__main__":
    unittest.main()
