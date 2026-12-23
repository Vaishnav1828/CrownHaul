# CrownHaul

**A B2B multi-vendor wholesale procurement and fulfillment platform, built on Oracle Database 21c.**

CrownHaul lets a buyer pick a product, compares every vendor warehouse that can supply it, and recommends the best fulfillment option using a weighted score of price, vendor rating, stock and shipping cost. Shipping cost comes from a shortest-path search over a delivery-route graph. Orders are placed in a single database transaction that locks inventory, so stock can never go negative.

Built as a DBMS course project at VIT Vellore.

## Features

- **Normalized Oracle schema**: 15 core tables (users, vendors, products, warehouses, inventory, orders, payments, shipments, delivery routes, reviews and more) with 26 foreign keys, including a composite one, and 31 named CHECK constraints. See [docs/DATABASE_DESIGN.md](docs/DATABASE_DESIGN.md) for the ER diagram and normalization analysis.
- **Oracle features in use**: sequences, identity and virtual columns, 4 triggers (stock audit, automatic reorder requests, order status history, shipment date validation), a PL/SQL package that runs the shipment workflow, views with window functions (`RANK`, `RATIO_TO_REPORT`), a materialized view with a running total and growth (`SUM() OVER`, `LAG`), and a function-based unique index.
- **Real geography**: real city coordinates and a road network of 36 routes between 18 Indian cities, with distance-based travel time (275 km/day) and freight (Rs. 25/km), so deliveries take 1–11 days. Buyers pick a delivery city by name. See `scripts/build_geography.py`.
- **Measured optimizer evaluation**: all 5,000 orders replayed under four fulfillment policies. The whole-cart optimizer never costs more than any of them, and saves Rs. 2.52 crore (1.66%) against always buying the cheapest listing, mostly by sending 552 fewer shipments. See [docs/OPTIMIZER_EVALUATION.md](docs/OPTIMIZER_EVALUATION.md).
- **Measured index tuning**: every index is justified with `EXPLAIN PLAN` and timings at 5,000 and at 250,000 orders, and every foreign key is indexed. See [docs/INDEX_TUNING.md](docs/INDEX_TUNING.md).
- **Greedy fulfillment ranking**: every eligible vendor-warehouse option is normalized and scored (weights: price 40%, shipping 25%, rating 20%, stock 15%), with a per-option score breakdown so the choice is explainable.
- **Dijkstra routing**: the `delivery_routes` table is loaded as a graph and the cheapest shipping route from warehouse to customer is computed with a priority queue.
- **Multi-item matching**: a capacity-aware bipartite assignment of cart lines to warehouses that never exceeds stock and charges a route cost only once per warehouse used.
- **Smart split orders**: a whole cart is optimized across vendor warehouses and committed as one order in one transaction, with one shipment per warehouse. Inventory rows are locked in a fixed global order, so concurrent carts cannot deadlock or oversell stock (see the concurrency demo below).
- **Transactional ordering**: order, order items, payment, fulfillment and shipment rows are written together; inventory rows are locked, and any failure rolls everything back.
- **REST API**: FastAPI backend with typed request/response schemas and clear error codes (404 not found, 409 out of stock, 503 database unavailable).
- **Login with three roles**: customers shop, check out and see only their own orders; vendors get a dashboard of their sales, a dispatch queue to move shipments and their stock with restocking, limited to their own warehouses; admins get marketplace analytics. Passwords are hashed with PBKDF2, logins use signed expiring tokens, and the database itself enforces that a vendor account belongs to a vendor.
- **React frontend**: a dark "night freight" design built around a live map of India's road network. The home page plays the cheapest route between cities, each product's recommendation draws the chosen road (with the other warehouses' routes dotted), and a split cart shows one route per shipment. Customers browse by category with the lowest live price and seller count on every product, compare vendors, check out one item or the whole cart and see their orders; vendors and admins get their dashboards (monthly revenue chart, vendor leaderboard, stock alerts).

![Home page: the cheapest route from Chennai to Jaipur on the road network](docs/screenshots/home.jpg)

| Product recommendation | Whole-cart split order |
| --- | --- |
| ![Recommendation with the chosen route](docs/screenshots/product.jpg) | ![A cart split into two shipments, each with its route](docs/screenshots/cart_split.jpg) |

## Tech stack

| Layer | Technology |
| --- | --- |
| Database | Oracle Database 21c (XE) |
| Backend | Python, FastAPI, Uvicorn, `python-oracledb` |
| Frontend | React, Vite, Archivo (variable font, bundled) |
| Tests | `unittest` (backend unit tests, no database needed; Oracle integration tests), `node --test` (frontend) |

## Project structure

```
CrownHaul/
├── CrownHaul_schema_oracle21c.sql   # core tables, constraints, indexes
├── CrownHaul_advanced_oracle21c.sql # sequences, triggers, PL/SQL package, views, tuned indexes
├── load_data.py                     # loads dataset/*.csv into Oracle
├── docs/                            # database design, index tuning, optimizer evaluation
├── dataset/                         # synthetic dataset (15 CSV files)
├── app/
│   ├── db.py                        # Oracle connection from environment variables
│   ├── scoring.py                   # weighted, normalized option scoring
│   ├── fulfillment.py               # single-item fulfillment recommendation
│   ├── routing.py                   # delivery graph + Dijkstra
│   ├── matching.py                  # multi-item capacity-aware assignment
│   ├── orders.py                    # transactional order placement and history
│   ├── multi_orders.py              # whole-cart split orders in one transaction
│   ├── admin.py                     # operations and reports on the Oracle views and package
│   ├── catalog.py, context.py       # product catalog and customer context
│   └── api/                         # FastAPI app, routes and schemas
├── scripts/                         # setup, demos, benchmarks, dataset repair
├── tests/                           # backend unit tests + Oracle integration tests
└── frontend/                        # React + Vite client
```

## Getting started

### 1. Prerequisites

- Python 3.10 or later
- Node.js 18 or later
- Oracle Database 21c XE (or any Oracle 21c instance) with a user for CrownHaul. As SYSTEM, give that user the privileges it needs (Oracle XE's `RESOURCE` role does not include views):

  ```sql
  GRANT CONNECT, RESOURCE, CREATE VIEW, CREATE MATERIALIZED VIEW TO crownhaul;
  ALTER USER crownhaul QUOTA UNLIMITED ON USERS;
  ```

### 2. Configure the database connection

Copy `.env.example` to `.env` and fill in your Oracle user, password and DSN:

```
CROWNHAUL_DB_USER=your_oracle_user
CROWNHAUL_DB_PASSWORD=your_oracle_password
CROWNHAUL_DB_DSN=localhost:1521/xepdb1
CROWNHAUL_AUTH_SECRET=<a long random value>   # signs login tokens
```

Generate the secret with `python -c "import secrets; print(secrets.token_hex(32))"`. Without it, the API uses a random secret and every login ends when the API restarts. `.env` is ignored by git. Never commit real credentials.

### 3. Create the schema and load the data

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate    macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
```

Then build the whole database with one command: the core schema, the CSV data and the advanced objects.

```bash
python test_connection.py           # checks the connection
python -m scripts.setup_database    # schema + data + sequences/triggers/package/views (about 10 s)
```

`python -m scripts.setup_database --reset` drops everything in the schema and rebuilds it; it asks you to type the schema name first. To run the steps by hand instead (for example in SQL Developer): run `CrownHaul_schema_oracle21c.sql`, then `python load_data.py`, then `CrownHaul_advanced_oracle21c.sql`.

The setup also creates demo logins (password `CrownHaul@2026`, or set `CROWNHAUL_DEMO_PASSWORD` before running it):

| Role | Email |
| --- | --- |
| Customer | `customer1@example.com` … `customer500@example.com` |
| Vendor | `vendor1@example.com` … `vendor30@example.com` (vendors 2, 5, 6, 9, 13, 16, 19 and 20 own warehouses, so their dashboards have shipments and stock; e.g. `vendor5@example.com`) |
| Admin | `admin@crownhaul.example` |

These are demo credentials for a local prototype only. For a hosted database, setup requires a private `CROWNHAUL_ADMIN_PASSWORD`.

### 4. Start the API

```bash
uvicorn app.api.main:app --reload
```

The API runs at <http://127.0.0.1:8000>, with interactive docs at <http://127.0.0.1:8000/docs>.

### 5. Start the frontend

```bash
cd frontend
cp .env.example .env    # sets VITE_API_BASE_URL=http://127.0.0.1:8000
npm install
npm run dev
```

Open <http://localhost:5173>.

## Hosting it for free

[docs/HOSTING.md](docs/HOSTING.md) puts CrownHaul online with GitHub Pages (website), Render (API) and Oracle Cloud Always Free (database), so nothing has to run on your laptop.

## API endpoints

Endpoints marked 🔒 need an `Authorization: Bearer <token>` header from `/api/auth/login`, with the role shown. Customer endpoints always act for the logged-in customer: the request never names a user.

| Method | Endpoint | Purpose |
| --- | --- | --- |
| POST | `/api/auth/login` | Log in with email and password; returns a token and the user |
| GET | `/api/me` | 🔒 any: the logged-in user |
| GET | `/api/me/orders` | 🔒 customer: your order history |
| GET | `/api/health` | Health check |
| GET | `/api/products` | Paged product catalog, with each product's lowest live price and number of sellers |
| GET | `/api/products/{id}` | Product details |
| GET | `/api/products/{id}/vendors` | Compare vendors for a product |
| GET | `/api/locations` | Delivery locations |
| GET | `/api/network` | Locations with coordinates and every road, for the map |
| GET | `/api/categories` | Categories with their product counts |
| POST | `/api/fulfillment/recommend` | Best fulfillment option for one product |
| POST | `/api/fulfillment/multi-item` | Best assignment for a multi-item cart |
| POST | `/api/orders` | 🔒 customer: place a single-item order (transactional) |
| POST | `/api/orders/multi-item` | 🔒 customer: optimize a whole cart and place it as one split order (transactional) |
| GET | `/api/orders/{id}` | 🔒 customer (own orders) or admin: order details |
| GET | `/api/vendor/dashboard` | 🔒 vendor: sales, dispatch queue, stock and reorders for your warehouses |
| POST | `/api/vendor/shipments/{id}/status` | 🔒 vendor: move a shipment from your warehouse (IN_TRANSIT / DELIVERED) |
| POST | `/api/vendor/inventory/{id}/restock` | 🔒 vendor: restock your own inventory |
| GET | `/api/admin/inventory-status?status=LOW` | 🔒 admin: Stock position from `v_inventory_status` |
| GET | `/api/admin/reorder-requests` | 🔒 admin: Reorder requests opened by `trg_inventory_reorder` |
| POST | `/api/admin/inventory/{id}/restock` | 🔒 admin: Add stock via `crownhaul_ops.restock` |
| POST | `/api/admin/shipments/{id}/status` | 🔒 admin: Advance a shipment via `crownhaul_ops.update_shipment_status` |
| GET | `/api/admin/orders/{id}/status-history` | 🔒 admin: Order status history from `trg_order_status_history` |
| GET | `/api/admin/vendor-performance` | 🔒 admin: Vendor leaderboard from `v_vendor_performance` |
| GET | `/api/admin/monthly-revenue` | 🔒 admin: Monthly revenue from `mv_monthly_revenue` |
| POST | `/api/admin/reports/refresh` | 🔒 admin: Refresh the materialized view |
| GET | `/api/users/{id}` | 🔒 admin: a customer's details |
| GET | `/api/users/{id}/orders` | 🔒 admin: a customer's order history |

See `/docs` for the full request and response schemas.

## Command-line demos

Each algorithm can also be run directly against the database:

```bash
python -m scripts.greedy_demo --product-id 114 --quantity 1
python -m scripts.dijkstra_demo --start-location-id 4 --target-location-id 1
python -m scripts.fulfillment_demo --product-id 114 --customer-location-id 1 --quantity 1
python -m scripts.matching_demo --items 114:2 120:1 --customer-location-id 1
python -m scripts.order_demo --user-id 1 --product-id 114 --quantity 1 \
    --customer-location-id 1 --payment-method UPI
```

### Concurrency demo

`scripts/concurrency_demo.py` leaves a few units of one product in a single warehouse and starts many buyers at the same instant, each on its own Oracle connection. It then checks that exactly as many orders committed as there were units, stock never went negative, and every order is complete. It cleans up after itself unless you pass `--keep`.

```bash
python -m scripts.concurrency_demo --stock 10 --buyers 40               # single-item orders
python -m scripts.concurrency_demo --stock 10 --buyers 40 --mode cart   # 2-product split carts
```

### Optimizer evaluation

```bash
python -m scripts.evaluate_optimizer                                       # report to stdout (no database needed)
python -m scripts.evaluate_optimizer --chart docs/optimizer_evaluation.png > docs/OPTIMIZER_EVALUATION.md
```

The chart needs `pip install matplotlib`.

### Index tuning evidence

```bash
python -m scripts.explain_plans                    # EXPLAIN PLAN before/after each tuned index (sample data)
python -m scripts.scale_benchmark --factor 50      # same at 250,000 orders, with timings (TEST database only)
python -m scripts.setup_database --reset           # rebuild the test database afterwards
```

## Running the tests

```bash
python -m unittest discover -s tests -v   # backend (database calls mocked) + dataset checks
CROWNHAUL_INTEGRATION=1 python -m unittest tests.test_oracle_integration -v   # real Oracle; every test rolls back
cd frontend && npm test                   # frontend helpers
```

## Dataset

`dataset/` holds a synthetic dataset generated for this project; it is not real marketplace data. Several vendors sell the same product and vendors hold stock in their own warehouses. Locations use real city coordinates, and `delivery_routes` is a connected road network built from them by `scripts/build_geography.py`: road distance is straight-line distance × 1.25, with 275 km per day and Rs. 25 per km. These are documented modelling assumptions, not live routing or freight quotes. `CrownHaul_Dataset.zip` is a copy of the same files.

The 5,000 sample orders follow the same rules as orders placed through the app: every item ships from a warehouse owned by the vendor that sold it, each order has one shipment per warehouse used, and order totals equal item subtotals plus shipping. `scripts/repair_dataset.py` rebuilds the order-side tables with the app's own matcher and Dijkstra routing, and `tests/test_dataset.py` checks these rules (keys, foreign keys, stock, totals, shipment dates and statuses). See `dataset/README.txt` for details and the load order.
