# CrownHaul database design

Oracle Database 21c. Base schema: `CrownHaul_schema_oracle21c.sql` (15 tables). Advanced objects:
`CrownHaul_advanced_oracle21c.sql` (3 more tables, 5 sequences, 4 triggers, 1 PL/SQL package, 3 views,
1 materialized view, tuned indexes). Build everything with `python -m scripts.setup_database`.

In numbers: 18 tables, 18 primary keys, 26 foreign keys (one composite), 10 unique constraints, 31 named CHECK
constraints, 51 indexes.

## Entity-relationship diagram

```mermaid
erDiagram
    CATEGORIES ||--o{ PRODUCTS : classifies
    VENDORS ||--o{ VENDOR_PRODUCTS : lists
    PRODUCTS ||--o{ VENDOR_PRODUCTS : "is listed in"
    VENDORS ||--o{ WAREHOUSES : owns
    LOCATIONS ||--o| WAREHOUSES : "site of"
    WAREHOUSES ||--o{ INVENTORY : stocks
    PRODUCTS ||--o{ INVENTORY : "is stocked as"
    LOCATIONS ||--o{ DELIVERY_ROUTES : "starts"
    LOCATIONS ||--o{ DELIVERY_ROUTES : "ends"
    USERS ||--o{ ORDERS : places
    VENDORS ||--o{ USERS : "employs (vendor accounts)"
    ORDERS ||--|{ ORDER_ITEMS : contains
    PRODUCTS ||--o{ ORDER_ITEMS : "ordered as"
    ORDERS ||--|| PAYMENTS : "paid by"
    ORDER_ITEMS ||--|{ FULFILLMENT : "allocated by"
    WAREHOUSES ||--o{ FULFILLMENT : "ships (warehouse_id, vendor_id)"
    ORDERS ||--|{ SHIPMENTS : "shipped as"
    WAREHOUSES ||--o{ SHIPMENTS : dispatches
    LOCATIONS ||--o{ SHIPMENTS : "delivered to"
    USERS ||--o{ REVIEWS : writes
    PRODUCTS ||--o{ REVIEWS : "reviewed in"
    VENDORS ||--o{ REVIEWS : "reviewed in"
    INVENTORY ||--o{ INVENTORY_AUDIT : "change logged in"
    INVENTORY ||--o{ REORDER_REQUESTS : "reorder raised for"
    ORDERS ||--o{ ORDER_STATUS_HISTORY : "status logged in"

    ORDERS {
        number order_id PK
        number user_id FK
        timestamp order_date
        number total_amount
        varchar order_status
    }
    ORDER_ITEMS {
        number order_item_id PK
        number order_id FK
        number product_id FK
        number quantity
        number unit_price
        number subtotal
    }
    FULFILLMENT {
        number fulfillment_id PK
        number order_item_id FK
        number vendor_id FK
        number warehouse_id FK
        number quantity_allocated
        number shipping_cost
    }
    SHIPMENTS {
        number shipment_id PK
        number order_id FK
        number warehouse_id FK
        number destination_location_id FK
        date estimated_delivery_date
        varchar tracking_number UK
    }
    INVENTORY {
        number inventory_id PK
        number warehouse_id FK
        number product_id FK
        number quantity
        number reorder_level
    }
```

## Normalization

Each table was checked for its functional dependencies (FDs). A table is in **BCNF** when the left side of every
non-trivial FD is a candidate key.

| Table | Candidate keys | Notes | Normal form |
|---|---|---|---|
| categories | `category_id`, `category_name` | | BCNF |
| users | `user_id`, `email` | both keys determine every column; `vendor_id` links a vendor account to its vendor | BCNF |
| vendors | `vendor_id`, `email` | | BCNF |
| products | `product_id` | `category_id` is a plain FK | BCNF |
| locations | `location_id` | | BCNF |
| vendor_products | `vendor_product_id`, `(vendor_id, product_id)` | price and rating depend on the listing, not on the product alone | BCNF |
| warehouses | `warehouse_id`, `location_id` | one warehouse per site | BCNF |
| inventory | `inventory_id`, `(warehouse_id, product_id)` | | BCNF |
| delivery_routes | `route_id` | | BCNF |
| orders | `order_id` | `total_amount` is derived from *other* tables (see below); within the table only the key determines it | BCNF |
| order_items | `order_item_id` | `(quantity, unit_price) → subtotal` (see below) | 2NF, controlled |
| payments | `payment_id`, `order_id`, `transaction_ref` | one payment per order | BCNF |
| fulfillment | `fulfillment_id` | `warehouse_id → vendor_id` (see below) | 2NF, controlled |
| shipments | `shipment_id`, `tracking_number` | | BCNF |
| reviews | `review_id` | | BCNF |
| inventory_audit, reorder_requests, order_status_history | identity keys | append-only logs | BCNF |

### Controlled redundancy

Four columns store a value that could be derived, or that looks derivable. Each is deliberate, and each is protected so it cannot drift:

* **`fulfillment.vendor_id`.** A warehouse belongs to exactly one vendor, so `warehouse_id → vendor_id` is a
  transitive dependency and, strictly, breaks 3NF. The column is kept so vendor dashboards and the vendor
  leaderboard can filter fulfillment without a join. The update anomaly it could cause, a fulfillment row
  naming a vendor that does not own its warehouse, is made impossible by the **composite foreign key**
  `(warehouse_id, vendor_id) → warehouses (warehouse_id, vendor_id)`.
* **`order_items.unit_price`** is a *historical snapshot*, not a dependency: listing prices change, but an order
  must keep the price the customer actually paid. It is not derivable from `vendor_products`.
* **`order_items.subtotal`** (= quantity × unit price) is a dependency inside the table, so strictly
  `order_items` is 2NF. **`orders.total_amount`** (= item subtotals + shipping) is derived across tables, so it
  breaks no normal form, but it is still redundant. Both are stored so the payment amount, receipts and reports
  never recompute money. The application writes
  them in the same transaction as the rows they summarise, and `tests/test_dataset.py` checks that every order
  satisfies both equations.

## Integrity rules enforced by the database

| Rule | Mechanism |
|---|---|
| Keys, uniqueness, valid statuses, non-negative money and stock, ratings 0–5 | primary/unique keys and 31 named CHECK constraints |
| A fulfillment row only uses a warehouse its own vendor owns | composite foreign key `fk_fulfillment_vendor_warehouse` |
| Roles are CUSTOMER, VENDOR or ADMIN; a VENDOR account must name its vendor and no other account may | `chk_users_role`, `chk_users_vendor_link`, `fk_user_vendor` |
| A shipment is never due before its order was placed | trigger `trg_shipment_date_check` (ORA-20004) |
| At most one open reorder request per stock row | function-based unique index `uq_reorder_one_open` |
| Every stock change is recorded with who and when | trigger `trg_inventory_audit` |
| Shipment status can only move CREATED → IN_TRANSIT → DELIVERED, or to CANCELLED before delivery | `crownhaul_ops.update_shipment_status` (ORA-20002) |
| Order status follows its shipments | `crownhaul_ops.update_shipment_status`, logged by `trg_order_status_history` |

## Advanced Oracle objects

| Object | Type | Purpose |
|---|---|---|
| `orders_seq`, `order_items_seq`, `payments_seq`, `fulfillment_seq`, `shipments_seq` | sequences | Generated keys without table locks; `crownhaul_ops.sync_sequences` restarts them past bulk-loaded data |
| `inventory_audit` | table (identity key, virtual column `change_qty`) | Stock change log |
| `reorder_requests` | table | Restocking work queue |
| `order_status_history` | table | Order lifecycle log |
| `trg_inventory_audit` | AFTER UPDATE row trigger | Writes `inventory_audit` |
| `trg_inventory_reorder` | AFTER UPDATE row trigger | Opens a reorder request when stock falls to its reorder level; closes it when stock recovers |
| `trg_order_status_history` | AFTER UPDATE row trigger | Writes `order_status_history` |
| `trg_shipment_date_check` | BEFORE INSERT/UPDATE row trigger | Rejects shipments dated before their order |
| `crownhaul_ops` | PL/SQL package | `stock_status` (deterministic function), `update_shipment_status`, `restock`, `sync_sequences`, `refresh_reports`. Nothing in it commits: the caller owns the transaction |
| `v_inventory_status` | view | Stock position with OK / LOW / OUT_OF_STOCK and an open-reorder flag |
| `v_order_summary` | view | One row per order: lines, shipments, money, payment |
| `v_vendor_performance` | view | Vendor leaderboard with `RANK()` and `RATIO_TO_REPORT()` window functions |
| `mv_monthly_revenue` | materialized view (complete refresh on demand) | Monthly revenue with a running total (`SUM() OVER`) and month-on-month growth (`LAG()`) |

The API exposes these under `/api/admin/...` (see the README).

## Accounts and access

* `users.role` is CUSTOMER, VENDOR or ADMIN; `users.vendor_id` links a vendor account to the vendor it works for,
  and a CHECK constraint makes that link mandatory for vendors and forbidden for everyone else.
* Passwords are stored as PBKDF2-HMAC-SHA256 hashes (`pbkdf2_sha256$iterations$salt$hash`), never in plain text.
* The API identifies the caller from a signed, expiring token. Customer endpoints act only for that customer,
  vendor endpoints check `warehouses.vendor_id` before any change, and admin endpoints require the ADMIN role.
  Another customer's order answers "not found", so its existence is not revealed.

## Transactions and concurrency

* **Single-item and split orders** each run as one transaction. Every inventory row an order needs is locked
  with `SELECT ... FOR UPDATE` in a fixed global order (warehouse, then product), and stock is re-checked
  after the lock. Concurrent orders therefore never oversell and never deadlock.
  `scripts/concurrency_demo.py` demonstrates this live.
* **Keys come from sequences**, so placing an order takes no table-level lock. A rolled-back order leaves a gap in
  the numbering, which is expected and harmless.
* **The triggers run inside the order's transaction**, so a rollback also undoes their audit rows and reorder
  requests.

## Index design

See [INDEX_TUNING.md](INDEX_TUNING.md): the measured effect of every tuned index at 5,000 and at 250,000 orders,
and why every foreign key is indexed.
