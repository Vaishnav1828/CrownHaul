"""Tests for passwords, tokens, roles and vendor scoping."""

from __future__ import annotations

import time
import unittest
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient

from app import auth, vendor
from app.api.main import app
from tests.auth_helpers import ADMIN, CUSTOMER, VENDOR


class PasswordTests(unittest.TestCase):
    def test_hash_and_verify(self) -> None:
        stored = auth.hash_password("s3cret!", iterations=1000)
        self.assertTrue(stored.startswith("pbkdf2_sha256$1000$"))
        self.assertTrue(auth.verify_password("s3cret!", stored))
        self.assertFalse(auth.verify_password("s3cret", stored))

    def test_same_password_gets_different_salts(self) -> None:
        self.assertNotEqual(auth.hash_password("x", iterations=1000), auth.hash_password("x", iterations=1000))

    def test_placeholder_or_malformed_hashes_never_verify(self) -> None:
        for stored in ("demo_hash", "", None, "md5$1$a$b"):
            self.assertFalse(auth.verify_password("demo_hash", stored))


class TokenTests(unittest.TestCase):
    user = auth.CurrentUser(42, "VENDOR", 5)

    def test_round_trip(self) -> None:
        self.assertEqual(auth.read_token(auth.issue_token(self.user)), auth.CurrentUser(42, "VENDOR", 5))

    def test_tampered_payload_is_rejected(self) -> None:
        token = auth.issue_token(self.user)
        other = auth.issue_token(auth.CurrentUser(1, "ADMIN"))
        forged = other.split(".")[0] + "." + token.split(".")[1]   # admin payload, vendor signature
        with self.assertRaises(auth.AuthenticationError):
            auth.read_token(forged)

    def test_expired_token_is_rejected(self) -> None:
        token = auth.issue_token(self.user, now=time.time() - 10, lifetime=5)
        with self.assertRaisesRegex(auth.AuthenticationError, "expired"):
            auth.read_token(token)

    def test_garbage_is_rejected(self) -> None:
        for token in ("", "abc", "a.b.c", None):
            with self.assertRaises(auth.AuthenticationError):
                auth.read_token(token)

    def test_require_role(self) -> None:
        self.assertEqual(auth.require_role(self.user, "VENDOR", "ADMIN"), self.user)
        with self.assertRaises(auth.PermissionDeniedError):
            auth.require_role(self.user, "ADMIN")


class VendorScopeTests(unittest.TestCase):
    @patch("app.vendor.admin.update_shipment_status")
    @patch("app.vendor._query", return_value=[{"vendor_id": 9}])
    def test_vendor_cannot_touch_another_vendors_shipment(self, _query: MagicMock, update: MagicMock) -> None:
        with self.assertRaises(auth.PermissionDeniedError):
            vendor.update_shipment_status(5, 100, "IN_TRANSIT")
        update.assert_not_called()

    @patch("app.vendor.admin.update_shipment_status", return_value={"shipment_status": "IN_TRANSIT"})
    @patch("app.vendor._query", return_value=[{"vendor_id": 5}])
    def test_vendor_can_move_its_own_shipment(self, _query: MagicMock, update: MagicMock) -> None:
        vendor.update_shipment_status(5, 100, "IN_TRANSIT")
        update.assert_called_once_with(100, "IN_TRANSIT", connection=None)

    @patch("app.vendor.admin.restock")
    @patch("app.vendor._query", return_value=[{"vendor_id": 2}])
    def test_vendor_cannot_restock_another_vendors_stock(self, _query: MagicMock, restock: MagicMock) -> None:
        with self.assertRaises(auth.PermissionDeniedError):
            vendor.restock(5, 7, 10)
        restock.assert_not_called()


class RoleEndpointTests(unittest.TestCase):
    def setUp(self) -> None:
        self.client = TestClient(app)

    @patch("app.api.routes.vendor.vendor.dashboard", return_value={"performance": {}})
    def test_vendor_dashboard_uses_the_token_vendor(self, dashboard: MagicMock) -> None:
        self.assertEqual(self.client.get("/api/vendor/dashboard", headers=VENDOR).status_code, 200)
        dashboard.assert_called_once_with(5)
        self.assertEqual(self.client.get("/api/vendor/dashboard", headers=CUSTOMER).status_code, 403)
        self.assertEqual(self.client.get("/api/vendor/dashboard", headers=ADMIN).status_code, 403)
        self.assertEqual(self.client.get("/api/vendor/dashboard").status_code, 401)

    @patch("app.api.routes.auth.auth.login", side_effect=auth.AuthenticationError("Incorrect email or password."))
    def test_bad_login_is_401(self, _login: MagicMock) -> None:
        response = self.client.post("/api/auth/login", json={"email": "a@b.c", "password": "nope"})
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.headers.get("www-authenticate"), "Bearer")


if __name__ == "__main__":
    unittest.main()
