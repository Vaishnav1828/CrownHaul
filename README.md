# CrownHaul

**A B2B multi-vendor wholesale procurement and fulfillment platform, built on Oracle Database 21c.**

CrownHaul lets a buyer pick a product, compares every vendor warehouse that can supply it, and recommends the best fulfillment option using a weighted score of price, vendor rating, stock and shipping cost. Shipping cost comes from a shortest-path search over a delivery-route graph. Orders are placed in a single database transaction that locks inventory, so stock can never go negative.

Built as a DBMS course project at VIT Vellore.

## Features

- **Normalized Oracle schema**: 15 tables (users, vendors, products, warehouses, inventory, orders, payments, shipments, delivery routes, reviews and more) with constraints and indexes, in `CrownHaul_schema_oracle21c.sql`.
- **Greedy fulfillment ranking**: every eligible vendor-warehouse option is normalized and scored (weights: price 40%, shipping 25%, rating 20%, stock 15%), with a per-option score breakdown so the choice is explainable.
- **Dijkstra routing**: the `delivery_routes` table is loaded as a graph and the cheapest shipping route from warehouse to customer is computed with a priority queue.
- **Multi-item matching**: a capacity-aware bipartite assignment of cart lines to warehouses that never exceeds stock and charges a route cost only once per warehouse used.
- **Smart split orders**: a whole cart is optimized across vendor warehouses and committed as one order in one transaction, with one shipment per warehouse. Inventory rows are locked in a fixed global order, so concurrent carts cannot deadlock or oversell stock (see the concurrency demo below).
- **Transactional ordering**: order, order items, payment, fulfillment and shipment rows are written together; inventory rows are locked, and any failure rolls everything back.
- **REST API**: FastAPI backend with typed request/response schemas and clear error codes (404 not found, 409 out of stock, 503 database unavailable).
- **React frontend**: browse products, compare vendors, get a smart fulfillment recommendation, manage a cart, check out and view order history.

## Tech stack

| Layer | Technology |
| --- | --- |
| Database | Oracle Database 21c (XE) |
| Backend | Python, FastAPI, Uvicorn, `python-oracledb` |
| Frontend | React, Vite |
| Tests | `unittest` (backend, no database needed), `node --test` (frontend) |

## Project structure

```
CrownHaul/
├── CrownHaul_schema_oracle21c.sql   # tables, constraints, indexes
├── load_data.py                     # loads dataset/*.csv into Oracle
├── dataset/                         # synthetic dataset (15 CSV files)
├── app/
│   ├── db.py                        # Oracle connection from environment variables
│   ├── scoring.py                   # weighted, normalized option scoring
│   ├── fulfillment.py               # single-item fulfillment recommendation
│   ├── routing.py                   # delivery graph + Dijkstra
│   ├── matching.py                  # multi-item capacity-aware assignment
│   ├── orders.py                    # transactional order placement and history
│   ├── catalog.py, context.py       # product catalog and customer context
│   └── api/                         # FastAPI app, routes and schemas
├── scripts/                         # command-line demos + dataset repair script
├── tests/                           # backend unit tests
└── frontend/                        # React + Vite client
```

## Getting started

### 1. Prerequisites

- Python 3.10 or later
- Node.js 18 or later
- Oracle Database 21c XE (or any Oracle 21c instance) with a user for CrownHaul

### 2. Configure the database connection

Copy `.env.example` to `.env` and fill in your Oracle user, password and DSN:

```
CROWNHAUL_DB_USER=your_oracle_user
CROWNHAUL_DB_PASSWORD=your_oracle_password
CROWNHAUL_DB_DSN=localhost:1521/xepdb1
```

`.env` is ignored by git. Never commit real credentials.

### 3. Create the schema and load the data

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate    macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
```

Run `CrownHaul_schema_oracle21c.sql` as your CrownHaul user (in SQL Developer or SQL*Plus), then load the CSV data:

```bash
python test_connection.py   # checks the connection
python load_data.py         # loads dataset/*.csv in dependency order
```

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

## API endpoints

| Method | Endpoint | Purpose |
| --- | --- | --- |
| GET | `/api/health` | Health check |
| GET | `/api/products` | Paged product catalog |
| GET | `/api/products/{id}` | Product details |
| GET | `/api/products/{id}/vendors` | Compare vendors for a product |
| GET | `/api/locations` | Delivery locations |
| POST | `/api/fulfillment/recommend` | Best fulfillment option for one product |
| POST | `/api/fulfillment/multi-item` | Best assignment for a multi-item cart |
| POST | `/api/orders` | Place a single-item order (transactional) |
| POST | `/api/orders/multi-item` | Optimize a whole cart and place it as one split order (transactional) |
| GET | `/api/orders/{id}?user_id=` | Order details |
| GET | `/api/users/{id}` | Customer context |
| GET | `/api/users/{id}/orders` | Order history |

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

## Running the tests

```bash
python -m unittest discover -s tests -v   # backend (database calls mocked) + dataset checks
cd frontend && npm test                   # frontend helpers
```

## Dataset

`dataset/` holds a synthetic dataset generated for this project; it is not real marketplace data. Several vendors sell the same product, vendors hold stock in their own warehouses, and `delivery_routes` forms a connected graph suitable for Dijkstra. `CrownHaul_Dataset.zip` is a copy of the same files.

The 5,000 sample orders follow the same rules as orders placed through the app: every item ships from a warehouse owned by the vendor that sold it, each order has one shipment per warehouse used, and order totals equal item subtotals plus shipping. `scripts/repair_dataset.py` rebuilds the order-side tables with the app's own matcher and Dijkstra routing, and `tests/test_dataset.py` checks these rules (keys, foreign keys, stock, totals, shipment dates and statuses). See `dataset/README.txt` for details and the load order.
