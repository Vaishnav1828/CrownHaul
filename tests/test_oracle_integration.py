"""Integration tests against a real CrownHaul Oracle database.

Skipped unless CROWNHAUL_INTEGRATION=1 and the database is reachable (set up
with `python -m scripts.setup_database`).  Every test rolls back, so the
database is left unchanged.

    CROWNHAUL_INTEGRATION=1 python -m unittest tests.test_oracle_integration -v
"""

from __future__ import annotations

import os
import unittest

try:
    import oracledb
    from app.db import get_connection
except ImportError:  # pragma: no cover
    oracledb = None


def _database_available() -> bool:
    if os.getenv("CROWNHAUL_INTEGRATION") != "1" or oracledb is None:
        return False
    try:
        get_connection().close()
        return True
    except Exception:
        return False


@unittest.skipUnless(_database_available(), "set CROWNHAUL_INTEGRATION=1 with a reachable CrownHaul database")
class OracleIntegrationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.connection = get_connection()
        self.cursor = self.connection.cursor()

    def tearDown(self) -> None:
        self.connection.rollback()
        self.connection.close()

    def one(self, sql: str, **binds: object):
        self.cursor.execute(sql, **binds)
        return self.cursor.fetchone()

    def assertOracleError(self, code: int, sql: str, **binds: object) -> None:
        with self.assertRaises(oracledb.DatabaseError) as raised:
            self.cursor.execute(sql, **binds)
        self.assertEqual(raised.exception.args[0].code, code, raised.exception)

    # -- keys and constraints -------------------------------------------------
    def test_sequences_start_past_the_loaded_data(self) -> None:
        for sequence, table, column in [("orders_seq", "orders", "order_id"),
                                        ("shipments_seq", "shipments", "shipment_id"),
                                        ("order_items_seq", "order_items", "order_item_id")]:
            next_value = self.one(f"SELECT {sequence}.NEXTVAL FROM dual")[0]
            highest = self.one(f"SELECT MAX({column}) FROM {table}")[0]
            self.assertGreater(next_value, highest, sequence)

    def test_composite_foreign_key_rejects_another_vendors_warehouse(self) -> None:
        item_id, warehouse_id, owner = self.one(
            "SELECT f.order_item_id, f.warehouse_id, w.vendor_id FROM fulfillment f "
            "JOIN warehouses w ON w.warehouse_id = f.warehouse_id FETCH FIRST 1 ROWS ONLY")
        other_vendor = self.one("SELECT MIN(vendor_id) FROM vendors WHERE vendor_id <> :v", v=owner)[0]
        self.assertOracleError(
            2291,  # integrity constraint violated - parent key not found
            "INSERT INTO fulfillment (fulfillment_id, order_item_id, vendor_id, warehouse_id, "
            "quantity_allocated, shipping_cost, estimated_days) "
            "VALUES (fulfillment_seq.NEXTVAL, :i, :v, :w, 1, 0, 1)",
            i=item_id, v=other_vendor, w=warehouse_id)

    def test_shipment_dated_before_its_order_is_rejected(self) -> None:
        order_id, warehouse_id, location_id = self.one(
            "SELECT order_id, warehouse_id, destination_location_id FROM shipments FETCH FIRST 1 ROWS ONLY")
        self.assertOracleError(
            20004,
            "INSERT INTO shipments (shipment_id, order_id, warehouse_id, destination_location_id, "
            "shipping_cost, estimated_delivery_date, tracking_number) "
            "SELECT shipments_seq.NEXTVAL, :o, :w, :l, 0, TRUNC(order_date) - 1, 'TEST-EARLY' "
            "FROM orders WHERE order_id = :o",
            o=order_id, w=warehouse_id, l=location_id)

    # -- triggers ---------------------------------------------------------------
    def test_inventory_changes_are_audited(self) -> None:
        inventory_id, quantity = self.one(
            "SELECT inventory_id, quantity FROM inventory WHERE quantity > 5 FETCH FIRST 1 ROWS ONLY")
        self.cursor.execute("UPDATE inventory SET quantity = quantity - 3 WHERE inventory_id = :i", i=inventory_id)
        old, new, change, who = self.one(
            "SELECT old_quantity, new_quantity, change_qty, changed_by FROM inventory_audit "
            "WHERE inventory_id = :i ORDER BY audit_id DESC FETCH FIRST 1 ROWS ONLY", i=inventory_id)
        self.assertEqual((old, new, change), (quantity, quantity - 3, -3))
        self.assertEqual(who, self.one("SELECT USER FROM dual")[0])

    def test_reorder_request_opens_once_and_closes_on_restock(self) -> None:
        inventory_id, level = self.one(
            "SELECT inventory_id, reorder_level FROM inventory "
            "WHERE quantity > reorder_level AND reorder_level > 0 FETCH FIRST 1 ROWS ONLY")
        open_count = "SELECT COUNT(*) FROM reorder_requests WHERE inventory_id = :i AND status = 'OPEN'"
        self.cursor.execute("UPDATE inventory SET quantity = :q WHERE inventory_id = :i", q=level, i=inventory_id)
        self.assertEqual(self.one(open_count, i=inventory_id)[0], 1)
        self.cursor.execute("UPDATE inventory SET quantity = 0 WHERE inventory_id = :i", i=inventory_id)
        self.assertEqual(self.one(open_count, i=inventory_id)[0], 1, "still exactly one open request")
        self.cursor.callproc("crownhaul_ops.restock", [inventory_id, level + 10])
        self.assertEqual(self.one(open_count, i=inventory_id)[0], 0)
        status, closed = self.one("SELECT status, closed_at FROM reorder_requests WHERE inventory_id = :i "
                                  "ORDER BY request_id DESC FETCH FIRST 1 ROWS ONLY", i=inventory_id)
        self.assertEqual(status, "FULFILLED")
        self.assertIsNotNone(closed)

    def test_only_one_open_reorder_request_per_inventory_row(self) -> None:
        inventory_id, warehouse_id, product_id = self.one(
            "SELECT inventory_id, warehouse_id, product_id FROM inventory FETCH FIRST 1 ROWS ONLY")
        insert = ("INSERT INTO reorder_requests (inventory_id, warehouse_id, product_id, quantity_at_request, "
                  "reorder_level, suggested_quantity) VALUES (:i, :w, :p, 0, 5, 10)")
        self.cursor.execute("DELETE FROM reorder_requests WHERE inventory_id = :i AND status = 'OPEN'", i=inventory_id)
        self.cursor.execute(insert, i=inventory_id, w=warehouse_id, p=product_id)
        self.assertOracleError(1, insert, i=inventory_id, w=warehouse_id, p=product_id)  # unique constraint

    # -- package ------------------------------------------------------------------
    def test_stock_status_function(self) -> None:
        cases = {(0, 10): "OUT_OF_STOCK", (10, 10): "LOW", (11, 10): "OK"}
        for (quantity, level), expected in cases.items():
            self.assertEqual(self.one("SELECT crownhaul_ops.stock_status(:q, :l) FROM dual",
                                      q=quantity, l=level)[0], expected)

    def test_shipment_workflow_derives_order_status_and_history(self) -> None:
        order_id = self.one(
            "SELECT o.order_id FROM orders o WHERE o.order_status = 'PLACED' "
            "AND (SELECT COUNT(*) FROM shipments s WHERE s.order_id = o.order_id) >= 2 "
            "FETCH FIRST 1 ROWS ONLY")[0]
        self.cursor.execute("SELECT shipment_id FROM shipments WHERE order_id = :o ORDER BY shipment_id", o=order_id)
        shipment_ids = [row[0] for row in self.cursor.fetchall()]
        status = lambda: self.one("SELECT order_status FROM orders WHERE order_id = :o", o=order_id)[0]  # noqa: E731

        self.cursor.callproc("crownhaul_ops.update_shipment_status", [shipment_ids[0], "IN_TRANSIT"])
        self.assertEqual(status(), "SHIPPED")
        for shipment_id in shipment_ids[1:]:
            self.cursor.callproc("crownhaul_ops.update_shipment_status", [shipment_id, "IN_TRANSIT"])
        for shipment_id in shipment_ids[:-1]:
            self.cursor.callproc("crownhaul_ops.update_shipment_status", [shipment_id, "DELIVERED"])
        self.assertEqual(status(), "SHIPPED", "not delivered until every shipment is")
        self.cursor.callproc("crownhaul_ops.update_shipment_status", [shipment_ids[-1], "DELIVERED"])
        self.assertEqual(status(), "DELIVERED")

        self.cursor.execute("SELECT old_status, new_status FROM order_status_history "
                            "WHERE order_id = :o ORDER BY history_id", o=order_id)
        self.assertEqual(self.cursor.fetchall(), [("PLACED", "SHIPPED"), ("SHIPPED", "DELIVERED")])
        delivered_rows = self.one(
            "SELECT COUNT(*) FROM fulfillment WHERE fulfillment_status = 'DELIVERED' AND order_item_id IN "
            "(SELECT order_item_id FROM order_items WHERE order_id = :o)", o=order_id)[0]
        items = self.one("SELECT COUNT(*) FROM order_items WHERE order_id = :o", o=order_id)[0]
        self.assertEqual(delivered_rows, items)

        with self.assertRaises(oracledb.DatabaseError) as raised:
            self.cursor.callproc("crownhaul_ops.update_shipment_status", [shipment_ids[0], "IN_TRANSIT"])
        self.assertEqual(raised.exception.args[0].code, 20002)
        with self.assertRaises(oracledb.DatabaseError) as raised:
            self.cursor.callproc("crownhaul_ops.update_shipment_status", [-1, "DELIVERED"])
        self.assertEqual(raised.exception.args[0].code, 20001)

    def test_restock_rejects_non_positive_quantity(self) -> None:
        with self.assertRaises(oracledb.DatabaseError) as raised:
            self.cursor.callproc("crownhaul_ops.restock", [1, 0])
        self.assertEqual(raised.exception.args[0].code, 20003)

    # -- roles and accounts ------------------------------------------------------------
    def test_vendor_account_must_name_its_vendor(self) -> None:
        self.assertOracleError(
            2290,  # check constraint violated
            "INSERT INTO users (user_id, name, email, password_hash, role) "
            "VALUES (999001, 'No Vendor', 'novendor@example.com', 'x', 'VENDOR')")
        self.assertOracleError(
            2290,
            "INSERT INTO users (user_id, name, email, password_hash, role, vendor_id) "
            "VALUES (999002, 'Odd Customer', 'odd@example.com', 'x', 'CUSTOMER', 1)")

    def test_every_account_has_a_real_password_hash(self) -> None:
        placeholders = self.one("SELECT COUNT(*) FROM users WHERE password_hash NOT LIKE 'pbkdf2_sha256$%'")[0]
        self.assertEqual(placeholders, 0)
        roles = dict(self.cursor.execute("SELECT role, COUNT(*) FROM users GROUP BY role").fetchall())
        self.assertEqual(roles.get("ADMIN"), 1)
        self.assertGreaterEqual(roles.get("VENDOR", 0), 1)

    def test_seeded_accounts_log_in_with_their_role(self) -> None:
        from app import auth
        from scripts.seed_accounts import ADMIN_EMAIL, DEFAULT_DEMO_PASSWORD, admin_password
        password = os.getenv("CROWNHAUL_DEMO_PASSWORD", DEFAULT_DEMO_PASSWORD)
        _, admin = auth.login(ADMIN_EMAIL, admin_password())
        self.assertEqual(admin.role, "ADMIN")
        _, vendor = auth.login("vendor5@example.com", password)
        self.assertEqual((vendor.role, vendor.vendor_id), ("VENDOR", 5))
        with self.assertRaises(auth.AuthenticationError):
            auth.login("vendor5@example.com", password + "x")

    # -- views ----------------------------------------------------------------------
    def test_vendor_performance_window_functions(self) -> None:
        total_share, top_rank = self.one("SELECT ROUND(SUM(revenue_share_pct)), MIN(revenue_rank) "
                                         "FROM v_vendor_performance")
        self.assertEqual((total_share, top_rank), (100, 1))

    def test_monthly_revenue_running_total_matches_orders(self) -> None:
        # The materialized view refreshes on demand, so bring it up to date first.
        self.cursor.callproc("crownhaul_ops.refresh_reports")
        running = self.one("SELECT MAX(running_revenue) FROM mv_monthly_revenue")[0]
        revenue = self.one("SELECT ROUND(SUM(total_amount), 2) FROM orders WHERE order_status <> 'CANCELLED'")[0]
        self.assertAlmostEqual(float(running), float(revenue), places=2)

    def test_inventory_view_flags_every_low_row_with_a_reorder(self) -> None:
        missing = self.one("SELECT COUNT(*) FROM v_inventory_status "
                           "WHERE stock_status <> 'OK' AND reorder_open = 'N'")[0]
        self.assertEqual(missing, 0)


    def test_catalog_offers_and_categories_match_the_listings(self) -> None:
        from app.catalog import list_categories, list_products
        categories = list_categories(connection=self.connection)
        self.assertEqual(len(categories), 12)
        self.assertEqual(sum(c["product_count"] for c in categories), list_products(page_size=1, connection=self.connection).total)
        product = list_products(page_size=1, connection=self.connection).items[0]
        self.cursor.execute(
            """
            SELECT MIN(vp.price), COUNT(DISTINCT vp.vendor_id)
            FROM vendor_products vp JOIN vendors v ON v.vendor_id = vp.vendor_id
            JOIN warehouses w ON w.vendor_id = vp.vendor_id
            JOIN inventory i ON i.warehouse_id = w.warehouse_id AND i.product_id = vp.product_id
            WHERE vp.product_id = :pid AND v.status = 'ACTIVE' AND vp.status = 'ACTIVE' AND i.quantity > 0
            """, pid=product.product_id)
        low, sellers = self.cursor.fetchone()
        self.assertAlmostEqual(product.min_price, float(low), places=2)
        self.assertEqual(product.seller_count, sellers)

    def test_order_history_has_one_row_per_item_and_warehouse(self) -> None:
        from app.orders import get_user_order_history
        self.cursor.execute("""
            SELECT o.user_id FROM orders o JOIN shipments s ON s.order_id = o.order_id
            GROUP BY o.order_id, o.user_id HAVING COUNT(*) > 1 FETCH FIRST 1 ROWS ONLY""")
        row = self.cursor.fetchone()
        if row is None:
            self.skipTest("no split order in the data")
        rows = get_user_order_history(int(row[0]), connection=self.connection)
        keys = [(r.order_id, r.product_name, r.warehouse_name) for r in rows]
        self.assertEqual(len(keys), len(set(keys)))


if __name__ == "__main__":
    unittest.main()
