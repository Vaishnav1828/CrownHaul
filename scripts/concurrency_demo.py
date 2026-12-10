"""Live concurrency demo: many buyers race for the last few units.

The script puts exactly --stock units of one product in a single warehouse,
then starts --buyers threads that each try to order one unit at the same
instant, every buyer on its own Oracle connection.  It then checks that:

* exactly --stock orders committed and every other buyer was refused;
* the warehouse stock ended at zero and never went negative;
* every committed order has its item, payment, fulfillment and shipment rows.

Afterwards the demo deletes the orders it created, restores the original
stock and removes the audit rows and reorder requests its stock changes
triggered (pass --keep to leave everything in place).

    python -m scripts.concurrency_demo --product-id 75 --stock 10 --buyers 40
    python -m scripts.concurrency_demo --mode cart     # 2-product split carts
"""

from __future__ import annotations

import argparse
import threading
import time
from collections import Counter

from app.db import get_connection
from app.multi_orders import place_multi_item_order
from app.orders import InventoryUnavailableError, place_order


def pick_listing(cursor, product_id: int | None) -> tuple[int, int, str]:
    """Return (product_id, warehouse_id, product_name) for a stocked listing."""

    cursor.execute(
        """
        SELECT i.product_id, i.warehouse_id, p.product_name
        FROM inventory i
        JOIN warehouses w ON w.warehouse_id = i.warehouse_id
        JOIN vendor_products vp ON vp.vendor_id = w.vendor_id AND vp.product_id = i.product_id
        JOIN products p ON p.product_id = i.product_id
        WHERE vp.status = 'ACTIVE' AND (:product_id IS NULL OR i.product_id = :product_id)
        ORDER BY i.product_id, i.warehouse_id
        FETCH FIRST 1 ROWS ONLY
        """,
        product_id=product_id,
    )
    row = cursor.fetchone()
    if row is None:
        raise SystemExit("No stocked listing found for that product.")
    return int(row[0]), int(row[1]), str(row[2])


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--product-id", type=int, help="product to sell (default: first stocked one)")
    parser.add_argument("--stock", type=int, default=10, help="units available before the race")
    parser.add_argument("--buyers", type=int, default=40, help="concurrent buyers, one unit each")
    parser.add_argument("--location-id", type=int, default=15, help="delivery location for every buyer")
    parser.add_argument("--mode", choices=("single", "cart"), default="single",
                        help="single: 1-item orders; cart: each buyer orders the contested product "
                             "plus a second product in one split cart")
    parser.add_argument("--keep", action="store_true", help="keep the demo orders and final stock")
    args = parser.parse_args()
    if args.stock < 0 or args.buyers <= 0:
        parser.error("--stock must be >= 0 and --buyers > 0")

    setup = get_connection()
    cursor = setup.cursor()
    product_id, warehouse_id, product_name = pick_listing(cursor, args.product_id)
    extra_product = None
    if args.mode == "cart":
        cursor.execute(
            """SELECT i.product_id FROM inventory i
               WHERE i.product_id <> :product_id AND i.quantity >= :need
               ORDER BY i.quantity DESC FETCH FIRST 1 ROWS ONLY""",
            product_id=product_id, need=args.buyers,
        )
        row = cursor.fetchone()
        if row is None:
            raise SystemExit("No second product with enough stock for cart mode.")
        extra_product = int(row[0])

    # Remember where the trigger logs end BEFORE touching any stock, so the
    # cleanup removes everything the demo's own changes caused.
    cursor.execute("SELECT NVL(MAX(audit_id), 0) FROM inventory_audit")
    max_audit_before = int(cursor.fetchone()[0])
    cursor.execute("SELECT NVL(MAX(request_id), 0) FROM reorder_requests")
    max_request_before = int(cursor.fetchone()[0])

    # Snapshot, then leave exactly --stock units of the product in ONE warehouse.
    cursor.execute("SELECT inventory_id, quantity FROM inventory WHERE product_id = :p", p=product_id)
    original = {int(i): int(q) for i, q in cursor}
    extra_original: dict[int, int] = {}
    if extra_product is not None:
        cursor.execute("SELECT inventory_id, quantity FROM inventory WHERE product_id = :p", p=extra_product)
        extra_original = {int(i): int(q) for i, q in cursor}
    cursor.execute(
        """UPDATE inventory SET quantity = CASE WHEN warehouse_id = :wh THEN :stock ELSE 0 END
           WHERE product_id = :p""",
        wh=warehouse_id, stock=args.stock, p=product_id,
    )
    cursor.execute("SELECT NVL(MAX(order_id), 0) FROM orders")
    max_order_before = int(cursor.fetchone()[0])
    cursor.execute("SELECT user_id FROM users WHERE role = 'CUSTOMER' ORDER BY user_id FETCH FIRST :n ROWS ONLY",
                   n=args.buyers)
    users = [int(r[0]) for r in cursor]
    setup.commit()
    cursor.execute("SELECT inventory_id FROM inventory WHERE product_id = :p AND warehouse_id = :wh",
                   p=product_id, wh=warehouse_id)
    contested_inventory_id = int(cursor.fetchone()[0])
    cursor.execute("SELECT NVL(MAX(audit_id), 0) FROM inventory_audit")
    audit_after_setup = int(cursor.fetchone()[0])

    print(f"Product {product_id} ({product_name}): {args.stock} unit(s) left, all in warehouse {warehouse_id}.")
    print(f"{args.buyers} buyers ({args.mode} mode) will try to buy 1 unit each at the same instant...\n")

    barrier = threading.Barrier(args.buyers)
    outcomes: list[tuple[str, int | None, float]] = []
    lock = threading.Lock()

    def buyer(index: int) -> None:
        user_id = users[index % len(users)]
        connection = get_connection()
        started = time.perf_counter()
        try:
            barrier.wait()
            started = time.perf_counter()
            if args.mode == "single":
                result = place_order(user_id, product_id, 1, args.location_id, "UPI", connection=connection)
                status, order_id = result.status, result.order_id
            else:
                result = place_multi_item_order(
                    user_id, [{"product_id": product_id, "quantity": 1},
                              {"product_id": extra_product, "quantity": 1}],
                    args.location_id, "UPI", connection=connection,
                )
                status, order_id = result.status, result.order_id
            outcome = "COMMITTED" if status == "COMMITTED" else "SOLD OUT (refused before locking)"
        except InventoryUnavailableError:
            outcome, order_id = "REFUSED after lock re-check", None
        except Exception as error:  # report, never hide
            outcome, order_id = f"ERROR {type(error).__name__}: {error}", None
        finally:
            connection.close()
        with lock:
            outcomes.append((outcome, order_id, time.perf_counter() - started))

    threads = [threading.Thread(target=buyer, args=(i,)) for i in range(args.buyers)]
    wall = time.perf_counter()
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    wall = time.perf_counter() - wall

    counts = Counter(outcome for outcome, _, _ in outcomes)
    for outcome, count in counts.most_common():
        print(f"  {count:4d}  {outcome}")
    committed = sorted(order_id for outcome, order_id, _ in outcomes if outcome == "COMMITTED")

    cursor.execute("SELECT quantity FROM inventory WHERE product_id = :p AND warehouse_id = :wh",
                   p=product_id, wh=warehouse_id)
    final_stock = int(cursor.fetchone()[0])
    cursor.execute(
        """SELECT COUNT(DISTINCT o.order_id), COUNT(DISTINCT p.payment_id), COUNT(DISTINCT s.shipment_id),
                  COUNT(DISTINCT f.fulfillment_id)
           FROM orders o
           LEFT JOIN payments p ON p.order_id = o.order_id
           LEFT JOIN shipments s ON s.order_id = o.order_id
           LEFT JOIN order_items oi ON oi.order_id = o.order_id
           LEFT JOIN fulfillment f ON f.order_item_id = oi.order_item_id
           WHERE o.order_id > :before""",
        before=max_order_before,
    )
    orders_made, payments_made, shipments_made, fulfillments_made = (int(v) for v in cursor.fetchone())
    cursor.execute("SELECT COUNT(*) FROM inventory_audit WHERE inventory_id = :i AND audit_id > :b",
                   i=contested_inventory_id, b=audit_after_setup)
    audited_sales = int(cursor.fetchone()[0])
    cursor.execute("SELECT COUNT(*) FROM reorder_requests WHERE inventory_id = :i AND status = 'OPEN'",
                   i=contested_inventory_id)
    open_requests = int(cursor.fetchone()[0])

    print(f"\nFinished in {wall:.2f} s.")
    checks = [
        (f"exactly {min(args.stock, args.buyers)} order(s) committed", len(committed) == min(args.stock, args.buyers)),
        (f"stock ended at {max(args.stock - args.buyers, 0)} (now {final_stock}), never negative",
         final_stock == max(args.stock - args.buyers, 0)),
        ("no buyer hit an unexpected error", not any(o.startswith("ERROR") for o in counts)),
        (f"{orders_made} new order(s), each with a payment and shipment",
         orders_made == len(committed) and payments_made == len(committed) and shipments_made >= len(committed)),
        ("every order line has a fulfillment row", fulfillments_made >= len(committed)),
        (f"audit trigger logged every sale ({audited_sales} stock change(s))", audited_sales == len(committed)),
        (f"reorder trigger opened exactly one request for the sold-out stock (open: {open_requests})",
         open_requests == 1 or args.stock == 0),
    ]
    for label, ok in checks:
        print(f"  [{'PASS' if ok else 'FAIL'}] {label}")

    if not args.keep:
        cursor.execute(
            "DELETE FROM shipments WHERE order_id > :b", b=max_order_before)
        cursor.execute(
            """DELETE FROM fulfillment WHERE order_item_id IN
               (SELECT order_item_id FROM order_items WHERE order_id > :b)""", b=max_order_before)
        cursor.execute("DELETE FROM payments WHERE order_id > :b", b=max_order_before)
        cursor.execute("DELETE FROM order_items WHERE order_id > :b", b=max_order_before)
        cursor.execute("DELETE FROM orders WHERE order_id > :b", b=max_order_before)
        for inventory_id, quantity in {**original, **extra_original}.items():
            cursor.execute("UPDATE inventory SET quantity = :q WHERE inventory_id = :i", q=quantity, i=inventory_id)
        # The triggers logged the demo's stock changes and opened reorder
        # requests; remove those too so the demo leaves no trace.
        cursor.execute("DELETE FROM reorder_requests WHERE request_id > :b", b=max_request_before)
        cursor.execute("DELETE FROM inventory_audit WHERE audit_id > :b", b=max_audit_before)
        setup.commit()
        print("\nCleaned up: demo orders deleted and original stock restored (use --keep to keep them).")
    setup.close()
    if not all(ok for _, ok in checks):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
