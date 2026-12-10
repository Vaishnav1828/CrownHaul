"""Database-independent tests for transactional multi-item (split) orders."""

from __future__ import annotations

import unittest

from app.matching import MultiItemOrderLine, solve_capacity_aware_assignment
from app.multi_orders import inventory_lock_order, place_multi_item_order
from app.orders import InventoryUnavailableError
from tests.test_matching import candidate

# Cart: line 1 = 2 x product 10, line 2 = 1 x product 20, line 3 = 1 x product 10.
# Product 10 is only stocked at warehouse 7; product 20 only at warehouse 3,
# so the cart must split across two warehouses.
LINES = [
    MultiItemOrderLine(1, 10, 2, "Drill"),
    MultiItemOrderLine(2, 20, 1, "Saw"),
    MultiItemOrderLine(3, 10, 1, "Drill"),
]


def split_plan(*_args: object, **_kwargs: object):
    candidates = [
        candidate(LINES[0], vendor_id=5, warehouse_id=7, stock=5, unit_price=100.0, shipping_cost=40.0),
        candidate(LINES[1], vendor_id=2, warehouse_id=3, stock=5, unit_price=300.0, shipping_cost=25.0),
        candidate(LINES[2], vendor_id=5, warehouse_id=7, stock=5, unit_price=100.0, shipping_cost=40.0),
    ]
    return solve_capacity_aware_assignment(LINES, candidates)


def infeasible_plan(*_args: object, **_kwargs: object):
    return solve_capacity_aware_assignment(LINES, [])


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

    def execute(self, statement: str, **params: object) -> None:
        sql = " ".join(statement.split()).upper()
        self.connection.log.append((sql, params))
        self.rowcount = 1
        self._row = None
        if "SELECT ROLE FROM USERS" in sql:
            self._row = ("CUSTOMER",)
        elif "FROM INVENTORY" in sql and "FOR UPDATE" in sql:
            key = (params["warehouse_id"], params["product_id"])
            self._row = (1000 + params["warehouse_id"], self.connection.stock.get(key, 0))
        elif ".NEXTVAL FROM DUAL" in sql:
            sequence = sql.split("SELECT ")[1].split(".NEXTVAL")[0]
            start = self.connection.next_value.get(sequence, 500)
            count = int(params.get("count", 1))
            self.connection.next_value[sequence] = start + count
            self._rows = [(start + i,) for i in range(count)]
        elif "INSERT INTO SHIPMENTS" in sql and self.connection.fail_on_shipment:
            raise RuntimeError("deliberate shipment failure")

    def fetchone(self) -> tuple[object, ...] | None:
        return self._row

    def fetchall(self) -> list[tuple[object, ...]]:
        return list(self._rows)


class FakeConnection:
    def __init__(self, stock: dict[tuple[int, int], int], *, fail_on_shipment: bool = False) -> None:
        self.stock = stock
        self.fail_on_shipment = fail_on_shipment
        self.log: list[tuple[str, dict[str, object]]] = []
        self.next_value: dict[str, int] = {}
        self.commits = 0
        self.rollbacks = 0

    def cursor(self) -> FakeCursor:
        return FakeCursor(self)

    def commit(self) -> None:
        self.commits += 1

    def rollback(self) -> None:
        self.rollbacks += 1

    def statements(self, fragment: str) -> list[tuple[str, dict[str, object]]]:
        return [(sql, p) for sql, p in self.log if fragment in sql]


PLENTY = {(7, 10): 5, (3, 20): 5}
ITEMS = [{"product_id": 10, "quantity": 2}, {"product_id": 20, "quantity": 1}, {"product_id": 10, "quantity": 1}]


class MultiItemOrderTests(unittest.TestCase):
    def place(self, connection: FakeConnection, planner=split_plan):
        return place_multi_item_order(1, ITEMS, 9, "upi", connection=connection, planner=planner)

    def test_split_cart_commits_as_one_order(self) -> None:
        connection = FakeConnection(dict(PLENTY))
        result = self.place(connection)
        self.assertTrue(result.is_successful)
        self.assertEqual(connection.commits, 1)
        self.assertEqual(len(connection.statements("INSERT INTO ORDERS")), 1)
        self.assertEqual(len(connection.statements("INSERT INTO PAYMENTS")), 1)
        self.assertEqual(len(connection.statements("INSERT INTO ORDER_ITEMS")), 3)
        self.assertEqual(len(connection.statements("INSERT INTO FULFILLMENT")), 3)
        self.assertEqual([s.warehouse_id for s in result.shipments], [3, 7])

    def test_money_and_shipping_are_charged_once_per_warehouse(self) -> None:
        result = self.place(FakeConnection(dict(PLENTY)))
        self.assertEqual(result.product_amount, 600.0)       # 3 x 100 + 1 x 300
        self.assertEqual(result.shipping_cost, 65.0)         # 40 (wh 7) + 25 (wh 3), not 40 twice
        self.assertEqual(result.total_amount, 665.0)
        connection = FakeConnection(dict(PLENTY))
        self.place(connection)
        fulfil_shipping = sum(p["shipping_cost"] for _, p in connection.statements("INSERT INTO FULFILLMENT"))
        self.assertEqual(fulfil_shipping, 65.0)
        payment = connection.statements("INSERT INTO PAYMENTS")[0][1]
        self.assertEqual(payment["amount"], 665.0)

    def test_inventory_is_locked_in_global_order_before_any_write(self) -> None:
        connection = FakeConnection(dict(PLENTY))
        self.place(connection)
        locks = [(p["warehouse_id"], p["product_id"]) for _, p in connection.statements("FOR UPDATE")]
        self.assertEqual(locks, sorted(locks))
        first_write = next(i for i, (sql, _) in enumerate(connection.log)
                           if sql.startswith(("UPDATE", "INSERT")))
        last_row_lock = max(i for i, (sql, _) in enumerate(connection.log) if "FOR UPDATE" in sql)
        self.assertLess(last_row_lock, first_write)
        self.assertEqual(connection.statements("LOCK TABLE"), [])

    def test_keys_come_from_sequences(self) -> None:
        connection = FakeConnection(dict(PLENTY))
        result = self.place(connection)
        self.assertEqual(result.order_id, 500)
        self.assertEqual([line.order_item_id for line in result.lines], [500, 501, 502])
        self.assertEqual([s.shipment_id for s in result.shipments], [500, 501])
        fulfillment_ids = [p["fulfillment_id"] for _, p in connection.statements("INSERT INTO FULFILLMENT")]
        self.assertEqual(fulfillment_ids, [500, 501, 502])

    def test_same_product_lines_are_checked_against_combined_demand(self) -> None:
        self.assertEqual(inventory_lock_order(split_plan()), [(3, 20, 1), (7, 10, 3)])
        connection = FakeConnection({(7, 10): 2, (3, 20): 5})   # 3 drills needed, only 2 left
        with self.assertRaises(InventoryUnavailableError):
            self.place(connection)
        self.assertEqual(connection.commits, 0)
        self.assertEqual(connection.rollbacks, 1)
        self.assertEqual(connection.statements("INSERT INTO"), [])

    def test_failure_mid_transaction_rolls_everything_back(self) -> None:
        connection = FakeConnection(dict(PLENTY), fail_on_shipment=True)
        with self.assertRaisesRegex(RuntimeError, "deliberate"):
            self.place(connection)
        self.assertEqual(connection.commits, 0)
        self.assertEqual(connection.rollbacks, 1)

    def test_infeasible_cart_writes_nothing(self) -> None:
        connection = FakeConnection(dict(PLENTY))
        result = self.place(connection, planner=infeasible_plan)
        self.assertFalse(result.is_successful)
        self.assertEqual(connection.statements("INSERT INTO"), [])
        self.assertEqual(connection.statements("FOR UPDATE"), [])


if __name__ == "__main__":
    unittest.main()
