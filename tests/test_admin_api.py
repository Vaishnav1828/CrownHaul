"""API tests for the admin endpoints (Oracle calls mocked)."""

from __future__ import annotations

import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import oracledb
from fastapi.testclient import TestClient

from app import admin
from app.api.main import app
from tests.auth_helpers import ADMIN, CUSTOMER


def oracle_error(code: int, message: str) -> oracledb.DatabaseError:
    return oracledb.DatabaseError(SimpleNamespace(code=code, message=f"ORA-{code:05d}: {message}"))


class AdminApiTests(unittest.TestCase):
    def setUp(self) -> None:
        self.client = TestClient(app, headers=ADMIN)

    def test_admin_endpoints_need_an_admin(self) -> None:
        anonymous = TestClient(app)
        self.assertEqual(anonymous.get("/api/admin/vendor-performance").status_code, 401)
        customer = TestClient(app, headers=CUSTOMER)
        self.assertEqual(customer.get("/api/admin/vendor-performance").status_code, 403)

    @patch("app.api.routes.admin.admin.inventory_status")
    def test_inventory_status_filter(self, mock_status: MagicMock) -> None:
        mock_status.return_value = [{"inventory_id": 23, "stock_status": "LOW"}]
        response = self.client.get("/api/admin/inventory-status?status=LOW")
        self.assertEqual(response.status_code, 200)
        mock_status.assert_called_once_with("LOW")
        self.assertEqual(self.client.get("/api/admin/inventory-status?status=BAD").status_code, 422)

    def test_restock_rejects_non_positive_quantity(self) -> None:
        response = self.client.post("/api/admin/inventory/23/restock", json={"quantity": 0})
        self.assertEqual(response.status_code, 422)

    @patch("app.api.routes.admin.admin.update_shipment_status")
    def test_invalid_shipment_transition_returns_409(self, mock_update: MagicMock) -> None:
        mock_update.side_effect = admin.InvalidShipmentTransitionError("cannot move from DELIVERED to IN_TRANSIT")
        response = self.client.post("/api/admin/shipments/5/status", json={"status": "IN_TRANSIT"})
        self.assertEqual(response.status_code, 409)

    @patch("app.api.routes.admin.admin.update_shipment_status")
    def test_missing_shipment_returns_404(self, mock_update: MagicMock) -> None:
        mock_update.side_effect = admin.AdminNotFoundError("Shipment 99 does not exist.")
        response = self.client.post("/api/admin/shipments/99/status", json={"status": "DELIVERED"})
        self.assertEqual(response.status_code, 404)

    def test_unknown_shipment_status_is_rejected_before_the_database(self) -> None:
        response = self.client.post("/api/admin/shipments/5/status", json={"status": "LOST"})
        self.assertEqual(response.status_code, 422)


class OracleErrorMappingTests(unittest.TestCase):
    def test_application_error_codes_map_to_python_errors(self) -> None:
        for code, expected in ((20001, admin.AdminNotFoundError),
                               (20002, admin.InvalidShipmentTransitionError),
                               (20003, ValueError)):
            with self.assertRaises(expected):
                admin._raise_application_error(oracle_error(code, "message"))

    def test_other_database_errors_are_not_hidden(self) -> None:
        with self.assertRaises(oracledb.DatabaseError):
            admin._raise_application_error(oracle_error(1, "unique constraint violated"))

    def test_restock_rolls_back_on_failure(self) -> None:
        connection = MagicMock()
        cursor = connection.cursor.return_value.__enter__.return_value
        cursor.callproc.side_effect = oracle_error(20001, "Inventory row 9 does not exist.")
        with self.assertRaises(admin.AdminNotFoundError):
            admin.restock(9, 5, connection=connection)
        connection.rollback.assert_called_once()
        connection.commit.assert_not_called()


if __name__ == "__main__":
    unittest.main()
