# Index tuning

Every index added in `CrownHaul_advanced_oracle21c.sql` (section 7) is there for a measured reason: either the
optimizer uses it and the query gets faster, or it covers a foreign key. Indexes that the optimizer ignored were
left out, because an unused index only slows down inserts and updates.

## Method

1. Gather optimizer statistics (`DBMS_STATS.GATHER_SCHEMA_STATS`).
2. For each candidate index, make it `INVISIBLE` (the optimizer plans as if it did not exist), capture the
   `EXPLAIN PLAN` and time the query; make it `VISIBLE` again and repeat.
3. Do this twice: on the 5,000-order sample data, and on the same data cloned 50 times
   (250,000 orders, about 2.3 million rows in total).

The production-scale run was made before the real-geography update. That update re-planned shipments but left orders, items, users and reviews unchanged (about 4% fewer shipments now), so the conclusions are unaffected.

Scripts: `python -m scripts.explain_plans` (sample size) and `python -m scripts.scale_benchmark --factor 50`
(production scale, test database only). Raw plans: [INDEX_TUNING_PLANS.md](INDEX_TUNING_PLANS.md) and
[INDEX_TUNING_AT_SCALE.md](INDEX_TUNING_AT_SCALE.md).

## Finding 1: at 5,000 orders, indexes change nothing

Every CrownHaul table fits in a few dozen database blocks, so a full table scan costs 8–30 units and the optimizer
correctly prefers it. The plans before and after are identical (one cost drops from 9 to 8). Small tables do not
need indexes; tuning has to be judged at realistic volume.

## Finding 2: at 250,000 orders

| Query | Index | Rows returned | Cost before → after | Median time before → after |
|---|---|---:|---:|---:|
| Customer order history, newest first | `idx_orders_user_date (user_id, order_date DESC)` | 10 | 412 → 13 | 5.75 ms → 0.36 ms (16×) |
| Reviews written by one customer | `idx_reviews_user (user_id)` | 9 | 342 → 8 | 6.48 ms → 0.44 ms (15×) |
| Orders placed on one day | `orders (order_date)` | 1,000 | 412 → 412 | full scan either way → **not created** |
| A vendor's allocated fulfillment rows | `idx_fulfillment_vendor_status` | 12,000 | 1098 → 1098 | full scan either way |
| A warehouse's shipments in transit | `idx_shipments_wh_status` | 14,550 | 1609 → 1609 | full scan either way |

* **Order history.** The composite index both finds the customer's rows and returns them already sorted newest
  first, so the plan has no `SORT ORDER BY` step. It also made the old single-column `idx_orders_user`
  redundant (same leading column), so that index was dropped.
* **Order date.** Even at 0.4% of the table, the optimizer kept the full scan. In the cloned data, orders with the
  same date are spread across the whole table (a high *clustering factor*), so reading them through an index
  would touch almost as many blocks. Since it was not used, it was not created.
* **Vendor and warehouse queues.** These queries return 12,000–14,500 rows (2–3% of the table) spread over many
  blocks, so a full scan stays cheaper. The indexes are kept for a different reason, below.

## Finding 3: foreign keys need indexes

In Oracle, updating or deleting a parent row (for example a vendor or a warehouse) while the child table has
**no index on the foreign key** makes Oracle lock the entire child table for the duration of the statement.
Under concurrent orders that turns one admin action into a stall for every buyer.

A dictionary query (`user_constraints` / `user_ind_columns`) found 7 foreign keys without a covering index. All are
now covered:

| Foreign key | Covering index |
|---|---|
| `fulfillment.vendor_id` | `idx_fulfillment_vendor_status (vendor_id, fulfillment_status)` |
| `fulfillment (warehouse_id, vendor_id)` (composite FK) | `idx_fulfillment_wh_vendor (warehouse_id, vendor_id)`, which replaced the single-column `idx_fulfillment_warehouse` |
| `shipments.warehouse_id` | `idx_shipments_wh_status (warehouse_id, shipment_status)` |
| `shipments.destination_location_id` | `idx_shipments_destination` |
| `reviews.user_id` | `idx_reviews_user` (also the 15× speed-up above) |
| `reorder_requests.inventory_id` | `idx_reorder_inventory` |
| `warehouses.vendor_id` | `idx_warehouses_vendor` |

After the change the same query returns no uncovered foreign keys.

## Summary

* 2 indexes with a measured speed-up of 15–16× at scale.
* 2 redundant indexes removed (`idx_orders_user`, `idx_fulfillment_warehouse`).
* 1 candidate rejected on evidence (`orders.order_date`).
* Every foreign key covered, so parent updates never lock a whole child table.
