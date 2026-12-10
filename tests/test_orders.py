"""Database-independent tests for transactional order business logic."""

from __future__ import annotations

import unittest

from app.fulfillment import EligibleOption, FulfillmentOption, FulfillmentRecommendation
from app.orders import (
    calculate_order_totals,
    place_order,
    select_fulfillment_option,
    validate_payment_method,
)
from app.routing import RouteResult
from app.scoring import ScoreBreakdown


def feasible_recommendation(*_args: object, **_kwargs: object) -> FulfillmentRecommendation:
    option = EligibleOption(
        product_id=114,
        product_name="Orion Mobile 114",
        vendor_id=20,
        vendor_name="Vendor T",
        warehouse_id=2,
        warehouse_name="Vellore Warehouse 02",
        warehouse_location_id=2,
        price=100.0,
        rating=4.5,
        stock=10,
    )
    route = RouteResult((2, 1), ("Vellore", "Chennai"), (), 50.0, 10.0, 60)
    scored = FulfillmentOption(option, route, ScoreBreakdown(100, 100, 100, 100, 100))
    return FulfillmentRecommendation(114, option.product_name, 1, 1, (scored,))


class FakeCursor:
    def __init__(self, connection: "FakeConnection") -> None:
        self.connection = connection
        self.rowcount = 0
        self._row: tuple[object, ...] | None = None
        self._rows: list[tuple[object, ...]] = []

    def __enter__(self) -> "FakeCursor":
        return self

    def __exit__(self, *_args: object) -> None:
        return None

    def execute(self, statement: str, **_params: object) -> None:
        normalized = " ".join(statement.split()).upper()
        self.connection.statements.append(normalized)
        self.rowcount = 1
        if "SELECT ROLE FROM USERS" in normalized:
            self._row = ("CUSTOMER",)
        elif "SELECT INVENTORY_ID, QUANTITY FROM INVENTORY" in normalized:
            self._row = (99, 10)
        elif ".NEXTVAL FROM DUAL" in normalized:
            base = {"ORDERS_SEQ": 6000, "ORDER_ITEMS_SEQ": 6001, "PAYMENTS_SEQ": 6002,
                    "FULFILLMENT_SEQ": 6003, "SHIPMENTS_SEQ": 6004}
            sequence = normalized.split("SELECT ")[1].split(".NEXTVAL")[0]
            self._rows = [(base[sequence] + i,) for i in range(int(_params.get("count", 1)))]
        elif "INSERT INTO SHIPMENTS" in normalized and self.connection.fail_on_shipment:
            raise RuntimeError("deliberate shipment insert failure")
        else:
            self._row = None

    def fetchone(self) -> tuple[object, ...] | None:
        return self._row

    def fetchall(self) -> list[tuple[object, ...]]:
        return list(self._rows)


class FakeConnection:
    def __init__(self, *, fail_on_shipment: bool = False) -> None:
        self.fail_on_shipment = fail_on_shipment
        self.statements: list[str] = []
        self.commit_count = 0
        self.rollback_count = 0

    def cursor(self) -> FakeCursor:
        return FakeCursor(self)

    def commit(self) -> None:
        self.commit_count += 1

    def rollback(self) -> None:
        self.rollback_count += 1


class OrderBusinessRuleTests(unittest.TestCase):
    def test_customer_can_choose_a_feasible_non_recommended_option(self) -> None:
        recommendation = feasible_recommendation()
        original = recommendation.recommended_option
        assert original is not None
        alternative_option = EligibleOption(
            product_id=114, product_name="Orion Mobile 114", vendor_id=21,
            vendor_name="Vendor U", warehouse_id=3, warehouse_name="Warehouse 03",
            warehouse_location_id=3, price=110.0, rating=4.2, stock=10,
        )
        alternative = FulfillmentOption(
            alternative_option,
            RouteResult((3, 1), ("Bengaluru", "Chennai"), (), 60.0, 12.0, 70),
            ScoreBreakdown(90, 90, 100, 90, 92),
        )
        choices = FulfillmentRecommendation(114, "Orion Mobile 114", 1, 1, (original, alternative))
        self.assertEqual(
            select_fulfillment_option(
                choices, selected_vendor_id=21, selected_warehouse_id=3
            ),
            alternative,
        )

    def test_payment_method_validation(self) -> None:
        self.assertEqual(validate_payment_method("card"), "CARD")
        with self.assertRaisesRegex(ValueError, "Unsupported payment method"):
            validate_payment_method("CASH")

    def test_order_total_calculation(self) -> None:
        totals = calculate_order_totals(unit_price=99.99, quantity=2, shipping_cost=25.0)
        self.assertEqual(totals.product_amount, 199.98)
        self.assertEqual(totals.total_amount, 224.98)

    def test_failure_rolls_back_all_pending_writes(self) -> None:
        connection = FakeConnection(fail_on_shipment=True)
        with self.assertRaisesRegex(RuntimeError, "deliberate shipment insert failure"):
            place_order(
                user_id=1,
                product_id=114,
                quantity=1,
                customer_location_id=1,
                payment_method="CARD",
                connection=connection,
                recommendation_service=feasible_recommendation,
            )
        self.assertEqual(connection.commit_count, 0)
        self.assertEqual(connection.rollback_count, 1)
        self.assertTrue(any("INSERT INTO ORDERS" in sql for sql in connection.statements))
        self.assertTrue(any("INSERT INTO PAYMENTS" in sql for sql in connection.statements))

    def test_ids_come_from_sequences_without_table_locks(self) -> None:
        connection = FakeConnection()
        result = place_order(
            user_id=1, product_id=114, quantity=1, customer_location_id=1,
            payment_method="UPI", connection=connection,
            recommendation_service=feasible_recommendation,
        )
        self.assertEqual(result.order_id, 6000)
        self.assertEqual(result.shipment.shipment_id, 6004)
        self.assertFalse(any(sql.startswith("LOCK TABLE") for sql in connection.statements))
        self.assertFalse(any("MAX(" in sql for sql in connection.statements))


if __name__ == "__main__":
    unittest.main()
