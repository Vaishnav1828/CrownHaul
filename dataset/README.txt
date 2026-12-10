CrownHaul Synthetic E-Commerce Dataset

This dataset is intentionally generated for the CrownHaul DBMS project.
It is designed to support a normalized relational database and the project's
fulfillment-optimization algorithms.

The dataset contains:
- customers/users
- vendors
- categories and products
- multi-vendor product listings
- warehouses and inventory
- orders and order items
- payments
- fulfillment allocations
- shipments
- a connected delivery-route graph
- product/vendor reviews

Important:
This is synthetic data, not real marketplace data. It is internally structured
to match the project schema. The delivery_routes table forms a connected graph
suitable for Dijkstra. Multiple vendors can sell the same product, and vendors
can have warehouse inventory.

Suggested algorithm use:
1. Greedy: choose a fulfillment option using stock, cost, and delivery factors.
2. Dijkstra: find a low-cost/short route through the delivery graph.
3. Bipartite Matching: model product-to-vendor/warehouse assignment.
4. 0/1 Knapsack: optional optimization under a shipping/capacity budget.

Suggested database load order:
categories, users, vendors, products, locations, vendor_products,
warehouses, inventory, orders, order_items, payments, delivery_routes,
fulfillment, shipments, reviews.

Consistency repair (scripts/repair_dataset.py):
The first generated version had sample orders the application could never
fulfil (most items were sold by vendors that own no warehouse; many shipped or
delivered orders had no shipment; shipments were dated before their orders).
The repair script rebuilds the order-side tables with the application's own
rules:
- every order item is fulfilled by a vendor that sells the product, from a
  warehouse that vendor owns and that stocks the product;
- each order is planned with the app's capacity-aware multi-item matcher, with
  Dijkstra shipping costs over delivery_routes; shipping is charged once per
  warehouse, and each order has one shipment per warehouse it ships from;
- every customer has one home delivery zone (a CUSTOMER_ZONE location);
- orders.total_amount = item subtotals + shipping, and payments.amount equals
  the order total;
- shipment and fulfillment statuses follow the order status, and delivery
  dates come after the order date.
60 products that no warehouse-owning vendor sold received one listing and one
inventory row at an existing warehouse. tests/test_dataset.py checks all of
these rules.

Real geography (scripts/build_geography.py):
locations.csv now holds real city-centre coordinates, and delivery_routes.csv
is a road network joining each city to its 3 nearest cities (36 routes,
connected). Road distance = straight-line distance x 1.25; travel time at
275 km per day (an Indian truck covers 250-300 km a day, KPMG 2026); shipping
at Rs. 25 per km (small/medium truck rates of Rs. 20-30 per km, TruckGuru
2026). These are modelling assumptions, not live routing or freight quotes;
long routes come out up to about 20% longer than real highways. After
changing the geography, run scripts/repair_dataset.py to re-plan the orders.
