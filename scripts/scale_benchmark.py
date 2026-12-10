"""Index benchmark at production scale (run on a TEST database only).

At the 5,000-order sample size every CrownHaul table fits in a few dozen
blocks, so Oracle correctly prefers full scans and indexes change nothing.
This script shows what the tuned indexes do at scale:

1. clones users, orders, order items, fulfillment, shipments and reviews
   ``--factor`` times (default 50: 250,000 orders, ~2 million rows) with
   key offsets, so every clone is a separate, valid set of rows;
2. gathers optimizer statistics;
3. for each tuned index: makes it INVISIBLE, captures the plan and the
   average time of 30 executions, makes it VISIBLE and measures again;
4. leaves the cloned rows in place.  Rebuild the test database afterwards
   (6 seconds) instead of deleting ~2 million rows, which is very slow on
   Oracle XE's small redo logs; ``--cleanup`` deletes them anyway.

    python -m scripts.scale_benchmark --factor 50 > docs/INDEX_TUNING_AT_SCALE.md
    python -m scripts.setup_database --reset
"""

from __future__ import annotations

import argparse
import statistics
import sys
import time

from app.db import get_connection
from scripts.explain_plans import plan, total_cost

USER_OFFSET, ORDER_OFFSET, ROW_OFFSET = 100_000, 1_000_000, 10_000_000

CLONES = [
    ("users",
     f"""INSERT INTO users (user_id, name, email, password_hash, phone, role, created_at)
         SELECT u.user_id + k.n * {USER_OFFSET}, u.name, 'bench' || k.n || '.' || u.email,
                u.password_hash, u.phone, u.role, u.created_at
           FROM users u CROSS JOIN kk k WHERE u.user_id < {USER_OFFSET}"""),
    ("orders",
     f"""INSERT INTO orders (order_id, user_id, order_date, total_amount, order_status)
         SELECT o.order_id + k.n * {ORDER_OFFSET}, o.user_id + k.n * {USER_OFFSET},
                o.order_date, o.total_amount, o.order_status
           FROM orders o CROSS JOIN kk k WHERE o.order_id < {ORDER_OFFSET}"""),
    ("order_items",
     f"""INSERT INTO order_items (order_item_id, order_id, product_id, quantity, unit_price, subtotal)
         SELECT i.order_item_id + k.n * {ROW_OFFSET}, i.order_id + k.n * {ORDER_OFFSET},
                i.product_id, i.quantity, i.unit_price, i.subtotal
           FROM order_items i CROSS JOIN kk k WHERE i.order_item_id < {ROW_OFFSET}"""),
    ("fulfillment",
     f"""INSERT INTO fulfillment (fulfillment_id, order_item_id, vendor_id, warehouse_id,
                                  quantity_allocated, shipping_cost, estimated_days, fulfillment_status)
         SELECT f.fulfillment_id + k.n * {ROW_OFFSET}, f.order_item_id + k.n * {ROW_OFFSET},
                f.vendor_id, f.warehouse_id, f.quantity_allocated, f.shipping_cost,
                f.estimated_days, f.fulfillment_status
           FROM fulfillment f CROSS JOIN kk k WHERE f.fulfillment_id < {ROW_OFFSET}"""),
    ("shipments",
     f"""INSERT INTO shipments (shipment_id, order_id, warehouse_id, destination_location_id, shipping_cost,
                                estimated_delivery_date, tracking_number, shipment_status)
         SELECT s.shipment_id + k.n * {ROW_OFFSET}, s.order_id + k.n * {ORDER_OFFSET}, s.warehouse_id,
                s.destination_location_id, s.shipping_cost, s.estimated_delivery_date,
                s.tracking_number || '-B' || k.n, s.shipment_status
           FROM shipments s CROSS JOIN kk k WHERE s.shipment_id < {ROW_OFFSET}"""),
    ("reviews",
     f"""INSERT INTO reviews (review_id, user_id, product_id, vendor_id, rating, review_text, review_date)
         SELECT r.review_id + k.n * {ORDER_OFFSET}, r.user_id + k.n * {USER_OFFSET}, r.product_id,
                r.vendor_id, r.rating, r.review_text, r.review_date
           FROM reviews r CROSS JOIN kk k WHERE r.review_id < {ORDER_OFFSET}"""),
]

CLEANUP = [
    f"DELETE FROM reviews WHERE review_id >= {ORDER_OFFSET}",
    f"DELETE FROM shipments WHERE shipment_id >= {ROW_OFFSET}",
    f"DELETE FROM fulfillment WHERE fulfillment_id >= {ROW_OFFSET}",
    f"DELETE FROM order_items WHERE order_item_id >= {ROW_OFFSET}",
    f"DELETE FROM orders WHERE order_id >= {ORDER_OFFSET}",
    f"DELETE FROM users WHERE user_id >= {USER_OFFSET}",
]

CASES = [
    ("Customer order history, newest first", "idx_orders_user_date",
     "SELECT order_id, order_date, total_amount FROM orders WHERE user_id = 42 ORDER BY order_date DESC"),
    ("A vendor's allocated fulfillment rows", "idx_fulfillment_vendor_status",
     "SELECT fulfillment_id, order_item_id FROM fulfillment WHERE vendor_id = 5 AND fulfillment_status = 'ALLOCATED'"),
    ("A warehouse's shipments in transit", "idx_shipments_wh_status",
     "SELECT shipment_id, order_id FROM shipments WHERE warehouse_id = 3 AND shipment_status = 'IN_TRANSIT'"),
    ("Reviews written by one customer", "idx_reviews_user",
     "SELECT review_id, product_id, rating FROM reviews WHERE user_id = 42"),
]


def timed(cursor, sql: str, runs: int) -> tuple[float, int]:
    cursor.execute(sql)
    rows = len(cursor.fetchall())          # warm-up
    samples = []
    for _ in range(runs):
        start = time.perf_counter()
        cursor.execute(sql)
        cursor.fetchall()
        samples.append((time.perf_counter() - start) * 1000)
    return statistics.median(samples), rows


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--factor", type=int, default=50)
    parser.add_argument("--runs", type=int, default=30)
    parser.add_argument("--cleanup", action="store_true",
                        help="delete the cloned rows afterwards (slow on Oracle XE)")
    args = parser.parse_args()
    if not 2 <= args.factor <= 99:
        parser.error("--factor must be between 2 and 99")

    connection = get_connection()
    cursor = connection.cursor()
    log = lambda message: print(message, file=sys.stderr, flush=True)  # noqa: E731
    try:
        cursor.execute("ALTER TRIGGER trg_shipment_date_check DISABLE")  # clones keep valid dates
        for table, sql in CLONES:
            log(f"cloning {table} x{args.factor}...")
            statement = sql.replace("CROSS JOIN kk k",
                                    "CROSS JOIN (SELECT LEVEL AS n FROM dual CONNECT BY LEVEL < :f) k")
            cursor.execute(statement, f=args.factor)
            connection.commit()
        cursor.execute("ALTER TRIGGER trg_shipment_date_check ENABLE")
        log("gathering statistics...")
        cursor.callproc("dbms_stats.gather_schema_stats", ["CROWNHAUL"])
        counts = {}
        for table in ("orders", "order_items", "fulfillment", "shipments", "reviews", "users"):
            cursor.execute(f"SELECT COUNT(*) FROM {table}")
            counts[table] = cursor.fetchone()[0]

        print("# Index tuning at production scale\n")
        print(f"Generated by `python -m scripts.scale_benchmark --factor {args.factor}`: the sample data "
              f"cloned {args.factor}x on a test database, statistics gathered, each query timed over "
              f"{args.runs} runs (median, including the client round trip). *Before* = index INVISIBLE.\n")
        print("Rows: " + ", ".join(f"{t} {n:,}" for t, n in counts.items()) + "\n")
        print("| Query | Index | Rows returned | Cost before | Cost after | Time before (ms) | Time after (ms) |")
        print("|---|---|---:|---:|---:|---:|---:|")
        sections = []
        for number, (title, index, sql) in enumerate(CASES, start=1):
            log(f"measuring: {title}")
            try:
                cursor.execute(f"ALTER INDEX {index} INVISIBLE")
                before_plan = plan(cursor, f"SB{number}", sql)
                before_ms, rows = timed(cursor, sql, args.runs)
            finally:
                cursor.execute(f"ALTER INDEX {index} VISIBLE")
            after_plan = plan(cursor, f"SA{number}", sql)
            after_ms, _ = timed(cursor, sql, args.runs)
            print(f"| {title} | `{index}` | {rows:,} | {total_cost(before_plan)} | {total_cost(after_plan)} "
                  f"| {before_ms:.2f} | {after_ms:.2f} |")
            sections.append((title, index, sql, before_plan, after_plan))
        for title, index, sql, before_plan, after_plan in sections:
            print(f"\n## {title}\n\n```sql\n{sql}\n```\n")
            print("Before (index invisible):\n\n```\n" + "\n".join(before_plan) + "\n```\n")
            print(f"After (`{index}`):\n\n```\n" + "\n".join(after_plan) + "\n```")
        connection.rollback()
    finally:
        cursor.execute("ALTER TRIGGER trg_shipment_date_check ENABLE")
        if args.cleanup:
            log("removing cloned rows...")
            for statement in CLEANUP:
                cursor.execute(statement)
            connection.commit()
            cursor.callproc("dbms_stats.gather_schema_stats", ["CROWNHAUL"])
        else:
            log("cloned rows kept; rebuild with: python -m scripts.setup_database --reset")
        connection.close()


if __name__ == "__main__":
    main()
