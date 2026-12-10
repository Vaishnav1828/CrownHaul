"""Database-independent FastAPI tests using mocked application services."""

from __future__ import annotations

import unittest
from unittest.mock import patch

try:
    from fastapi.testclient import TestClient

    from app.api.main import app
    from app.catalog import CatalogProduct, CatalogProductNotFoundError, CatalogVendorListing, ProductPage
    from app.fulfillment import EligibleOption, FulfillmentOption, FulfillmentRecommendation
    from app.routing import RouteResult
    from app.scoring import ScoreBreakdown
    from app.orders import InventoryUnavailableError, OrderHistoryEntry
    from app.multi_orders import MultiItemOrderResult, PlacedLine, PlacedShipment
    from tests.auth_helpers import ADMIN, CUSTOMER

    API_AVAILABLE = True
except ImportError:
    API_AVAILABLE = False


@unittest.skipUnless(API_AVAILABLE, "FastAPI dependencies are not installed")
class ApiTests(unittest.TestCase):
    def setUp(self) -> None:
        self.client = TestClient(app)

    @staticmethod
    def product() -> CatalogProduct:
        return CatalogProduct(114, 1, "Electronics", "Orion Mobile 114", "Orion", "Test")

    @staticmethod
    def listing() -> CatalogVendorListing:
        return CatalogVendorListing(20, "Vendor T", 2, "Vellore Warehouse 02", 2, 100.0, 4.5, 40, 7)

    @staticmethod
    def recommendation(*_args: object, **_kwargs: object) -> FulfillmentRecommendation:
        option = EligibleOption(114, "Orion Mobile 114", 20, "Vendor T", 2, "Vellore Warehouse 02", 2, 100.0, 4.5, 40)
        route = RouteResult((2, 1), ("Vellore", "Chennai"), (), 50.0, 10.0, 60)
        fulfillment = FulfillmentOption(option, route, ScoreBreakdown(100, 100, 100, 100, 100))
        return FulfillmentRecommendation(114, "Orion Mobile 114", 1, 1, (fulfillment,))

    def test_health_endpoint(self) -> None:
        response = self.client.get("/api/health")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ok"})

    @patch("app.api.routes.products.get_product_vendor_listings")
    @patch("app.api.routes.products.get_product")
    def test_product_lookup(self, mock_product: object, mock_listings: object) -> None:
        mock_product.return_value = self.product()
        mock_listings.return_value = (self.listing(),)
        response = self.client.get("/api/products/114")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["product"]["product_name"], "Orion Mobile 114")
        self.assertEqual(response.json()["vendor_listings"][0]["available_stock"], 40)

    @patch("app.api.routes.products.get_product")
    def test_invalid_product_returns_404(self, mock_product: object) -> None:
        mock_product.side_effect = CatalogProductNotFoundError("Product ID 999 does not exist.")
        response = self.client.get("/api/products/999")
        self.assertEqual(response.status_code, 404)

    @patch("app.api.routes.orders.place_multi_item_order")
    def test_multi_item_order_is_created(self, mock_place: object) -> None:
        mock_place.return_value = MultiItemOrderResult(
            status="COMMITTED", message="Order placed: 2 item(s) from 2 warehouse(s).", order_id=5001,
            lines=(
                PlacedLine(1, 10, "Drill", 2, 100.0, 200.0, "Vendor E", 7, "Warehouse 7"),
                PlacedLine(2, 20, "Saw", 1, 300.0, 300.0, "Vendor B", 3, "Warehouse 3"),
            ),
            shipments=(
                PlacedShipment(1, 3, "Warehouse 3", 25.0, 1, "CH-1", "CREATED"),
                PlacedShipment(2, 7, "Warehouse 7", 40.0, 2, "CH-2", "CREATED"),
            ),
            product_amount=500.0, shipping_cost=65.0, total_amount=565.0,
        )
        response = self.client.post("/api/orders/multi-item", headers=CUSTOMER, json={
            "customer_location_id": 9, "payment_method": "UPI",
            "items": [{"product_id": 10, "quantity": 2}, {"product_id": 20, "quantity": 1}],
        })
        self.assertEqual(response.status_code, 201)
        body = response.json()
        self.assertEqual(body["total_amount"], 565.0)
        self.assertEqual(len(body["shipments"]), 2)
        mock_place.assert_called_once()
        self.assertEqual(mock_place.call_args.args[0], 7, "order is placed for the logged-in customer")

    @patch("app.api.routes.orders.place_multi_item_order")
    def test_multi_item_order_stock_conflict_returns_409(self, mock_place: object) -> None:
        mock_place.side_effect = InventoryUnavailableError("Stock changed after the cart was optimized.")
        response = self.client.post("/api/orders/multi-item", headers=CUSTOMER, json={
            "customer_location_id": 9, "payment_method": "CARD",
            "items": [{"product_id": 10, "quantity": 2}],
        })
        self.assertEqual(response.status_code, 409)

    def test_oversized_multi_item_request_returns_422(self) -> None:
        items = [{"product_id": 1, "quantity": 1}] * 11
        response = self.client.post(
            "/api/fulfillment/multi-item", json={"items": items, "customer_location_id": 1}
        )
        self.assertEqual(response.status_code, 422)

    def test_invalid_fulfillment_quantity_returns_422(self) -> None:
        response = self.client.post(
            "/api/fulfillment/recommend",
            json={"product_id": 114, "customer_location_id": 1, "quantity": 0},
        )
        self.assertEqual(response.status_code, 422)

    @patch("app.api.routes.fulfillment.recommend_fulfillment")
    def test_fulfillment_recommendation(self, mock_recommendation: object) -> None:
        mock_recommendation.side_effect = self.recommendation
        response = self.client.post(
            "/api/fulfillment/recommend",
            json={"product_id": 114, "customer_location_id": 1, "quantity": 1},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["recommended_option"]["vendor_name"], "Vendor T")

    @patch("app.api.routes.fulfillment.recommend_fulfillment")
    def test_no_feasible_fulfillment_returns_409(self, mock_recommendation: object) -> None:
        mock_recommendation.return_value = FulfillmentRecommendation(
            114, "Orion Mobile 114", 1, 1, (), "No feasible fulfillment option."
        )
        response = self.client.post(
            "/api/fulfillment/recommend",
            json={"product_id": 114, "customer_location_id": 1, "quantity": 1},
        )
        self.assertEqual(response.status_code, 409)

    def test_invalid_order_payment_method_returns_422_without_service_call(self) -> None:
        response = self.client.post(
            "/api/orders", headers=CUSTOMER,
            json={"product_id": 114, "quantity": 1, "customer_location_id": 1, "payment_method": "CASH"},
        )
        self.assertEqual(response.status_code, 422)

    def test_placing_an_order_needs_a_customer_login(self) -> None:
        body = {"product_id": 114, "quantity": 1, "customer_location_id": 1, "payment_method": "UPI"}
        self.assertEqual(self.client.post("/api/orders", json=body).status_code, 401)
        self.assertEqual(self.client.post("/api/orders", json=body, headers=ADMIN).status_code, 403)
        forged = {"Authorization": CUSTOMER["Authorization"][:-3] + "abc"}
        self.assertEqual(self.client.post("/api/orders", json=body, headers=forged).status_code, 401)

    @patch("app.api.routes.auth.get_user_order_history")
    def test_user_order_history_is_read_only_summary_endpoint(self, mock_history: object) -> None:
        mock_history.return_value = [
            OrderHistoryEntry(
                order_id=5001, order_date="2026-08-25T12:00:00",
                product_name="Orion Mobile 114", quantity=1, total_amount=150.0,
                status="PLACED", vendor_name="Vendor T",
                warehouse_name="Vellore Warehouse 02", shipment_status="CREATED",
                tracking_number="CH-0000005001-0000005001",
            )
        ]
        response = self.client.get("/api/me/orders", headers=CUSTOMER)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["user_id"], 7)
        self.assertEqual(response.json()["orders"][0]["order_id"], 5001)
        self.assertEqual(response.json()["orders"][0]["tracking_number"], "CH-0000005001-0000005001")
        mock_history.assert_called_once_with(7)

    def test_invalid_user_id_for_order_history_returns_422(self) -> None:
        response = self.client.get("/api/users/0/orders", headers=ADMIN)
        self.assertEqual(response.status_code, 422)
        self.assertEqual(self.client.get("/api/users/1/orders", headers=CUSTOMER).status_code, 403)


if __name__ == "__main__":
    unittest.main()
