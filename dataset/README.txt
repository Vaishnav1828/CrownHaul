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
