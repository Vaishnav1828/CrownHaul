import csv
import os
from datetime import datetime
from pathlib import Path

import oracledb

from app.db import get_connection

# CSV files live in dataset/ next to this script; override with CROWNHAUL_CSV_DIR.
CSV_DIR = os.getenv(
    "CROWNHAUL_CSV_DIR",
    str(Path(__file__).resolve().parent / "dataset"),
)

# Credentials come from CROWNHAUL_DB_USER / CROWNHAUL_DB_PASSWORD / CROWNHAUL_DB_DSN
# (environment or a local .env file), the same as the API and demos.
connection = get_connection()

cursor = connection.cursor()


def read_csv(filename):
    path = os.path.join(CSV_DIR, filename)

    with open(path, "r", encoding="utf-8-sig", newline="") as file:
        return list(csv.DictReader(file))


def insert_many(sql, rows):
    if rows:
        cursor.executemany(sql, rows)
        connection.commit()


print("Connected to CrownHaul Oracle database.")
print("Starting data import...\n")


# 1. Categories
rows = read_csv("categories.csv")

insert_many(
    """
    INSERT INTO categories
    (category_id, category_name, description)
    VALUES (:1, :2, :3)
    """,
    [
        (
            int(r["category_id"]),
            r["category_name"],
            r["description"]
        )
        for r in rows
    ]
)

print("Categories loaded:", len(rows))


# 2. Users
rows = read_csv("users.csv")

insert_many(
    """
    INSERT INTO users
    (user_id, name, email, password_hash, phone, role)
    VALUES (:1, :2, :3, :4, :5, :6)
    """,
    [
        (
            int(r["user_id"]),
            r["name"],
            r["email"],
            "demo_hash",
            r["phone"],
            r["role"]
        )
        for r in rows
    ]
)

print("Users loaded:", len(rows))


# 3. Vendors
rows = read_csv("vendors.csv")

insert_many(
    """
    INSERT INTO vendors
    (vendor_id, vendor_name, email, phone, rating, status)
    VALUES (:1, :2, :3, :4, :5, :6)
    """,
    [
        (
            int(r["vendor_id"]),
            r["vendor_name"],
            r["email"],
            r["phone"],
            float(r["rating"]),
            r["status"]
        )
        for r in rows
    ]
)

print("Vendors loaded:", len(rows))


# 4. Products
rows = read_csv("products.csv")

insert_many(
    """
    INSERT INTO products
    (product_id, category_id, product_name, brand, description)
    VALUES (:1, :2, :3, :4, :5)
    """,
    [
        (
            int(r["product_id"]),
            int(r["category_id"]),
            r["product_name"],
            r["brand"],
            r["description"]
        )
        for r in rows
    ]
)

print("Products loaded:", len(rows))


# 5. Locations
rows = read_csv("locations.csv")

insert_many(
    """
    INSERT INTO locations
    (location_id, location_name, city, latitude, longitude, location_type)
    VALUES (:1, :2, :3, :4, :5, :6)
    """,
    [
        (
            int(r["location_id"]),
            r["location_name"],
            r["city"],
            float(r["latitude"]),
            float(r["longitude"]),
            r["location_type"]
        )
        for r in rows
    ]
)

print("Locations loaded:", len(rows))


# 6. Vendor Products
rows = read_csv("vendor_products.csv")

insert_many(
    """
    INSERT INTO vendor_products
    (vendor_product_id, vendor_id, product_id, price,
     seller_rating, return_days, status)
    VALUES (:1, :2, :3, :4, :5, :6, :7)
    """,
    [
        (
            int(r["vendor_product_id"]),
            int(r["vendor_id"]),
            int(r["product_id"]),
            float(r["price"]),
            float(r["seller_rating"]),
            int(r["return_days"]),
            r["status"]
        )
        for r in rows
    ]
)

print("Vendor products loaded:", len(rows))


# 7. Warehouses
rows = read_csv("warehouses.csv")

insert_many(
    """
    INSERT INTO warehouses
    (warehouse_id, vendor_id, location_id, warehouse_name)
    VALUES (:1, :2, :3, :4)
    """,
    [
        (
            int(r["warehouse_id"]),
            int(r["vendor_id"]),
            int(r["location_id"]),
            r["warehouse_name"]
        )
        for r in rows
    ]
)

print("Warehouses loaded:", len(rows))


# 8. Inventory
rows = read_csv("inventory.csv")

insert_many(
    """
    INSERT INTO inventory
    (inventory_id, warehouse_id, product_id, quantity, reorder_level)
    VALUES (:1, :2, :3, :4, :5)
    """,
    [
        (
            int(r["inventory_id"]),
            int(r["warehouse_id"]),
            int(r["product_id"]),
            int(r["quantity"]),
            int(r["reorder_level"])
        )
        for r in rows
    ]
)

print("Inventory loaded:", len(rows))


# 9. Orders
rows = read_csv("orders.csv")

insert_many(
    """
    INSERT INTO orders
    (order_id, user_id, order_date, total_amount, order_status)
    VALUES
    (:1, :2, TO_TIMESTAMP(:3, 'YYYY-MM-DD HH24:MI:SS'), :4, :5)
    """,
    [
        (
            int(r["order_id"]),
            int(r["user_id"]),
            datetime.fromisoformat(
                r["order_date"]
            ).strftime("%Y-%m-%d %H:%M:%S"),
            float(r["total_amount"]),
            r["order_status"]
        )
        for r in rows
    ]
)

print("Orders loaded:", len(rows))


# 10. Order Items
rows = read_csv("order_items.csv")

insert_many(
    """
    INSERT INTO order_items
    (order_item_id, order_id, product_id,
     quantity, unit_price, subtotal)
    VALUES (:1, :2, :3, :4, :5, :6)
    """,
    [
        (
            int(r["order_item_id"]),
            int(r["order_id"]),
            int(r["product_id"]),
            int(r["quantity"]),
            float(r["unit_price"]),
            float(r["subtotal"])
        )
        for r in rows
    ]
)

print("Order items loaded:", len(rows))


# 11. Payments
rows = read_csv("payments.csv")

insert_many(
    """
    INSERT INTO payments
    (payment_id, order_id, payment_method, amount,
     payment_date, payment_status, transaction_ref)
    VALUES
    (:1, :2, :3, :4,
     TO_TIMESTAMP(:5, 'YYYY-MM-DD HH24:MI:SS'),
     :6, :7)
    """,
    [
        (
            int(r["payment_id"]),
            int(r["order_id"]),
            r["payment_method"],
            float(r["amount"]),
            datetime.fromisoformat(
                r["payment_date"]
            ).strftime("%Y-%m-%d %H:%M:%S"),
            r["payment_status"],
            r["transaction_ref"]
        )
        for r in rows
    ]
)

print("Payments loaded:", len(rows))


# 12. Delivery Routes
rows = read_csv("delivery_routes.csv")

insert_many(
    """
    INSERT INTO delivery_routes
    (route_id, source_location_id,
     destination_location_id, distance_km,
     travel_time_min, shipping_cost)
    VALUES (:1, :2, :3, :4, :5, :6)
    """,
    [
        (
            int(r["route_id"]),
            int(r["source_location_id"]),
            int(r["destination_location_id"]),
            float(r["distance_km"]),
            int(r["travel_time_min"]),
            float(r["shipping_cost"])
        )
        for r in rows
    ]
)

print("Delivery routes loaded:", len(rows))


# 13. Fulfillment
rows = read_csv("fulfillment.csv")

insert_many(
    """
    INSERT INTO fulfillment
    (fulfillment_id, order_item_id, vendor_id,
     warehouse_id, quantity_allocated,
     shipping_cost, estimated_days,
     fulfillment_status)
    VALUES (:1, :2, :3, :4, :5, :6, :7, :8)
    """,
    [
        (
            int(r["fulfillment_id"]),
            int(r["order_item_id"]),
            int(r["vendor_id"]),
            int(r["warehouse_id"]),
            int(r["quantity_allocated"]),
            float(r["shipping_cost"]),
            int(r["estimated_days"]),
            r["fulfillment_status"]
        )
        for r in rows
    ]
)

print("Fulfillment records loaded:", len(rows))


# 14. Shipments
rows = read_csv("shipments.csv")

insert_many(
    """
    INSERT INTO shipments
    (shipment_id, order_id, warehouse_id,
     destination_location_id, shipping_cost,
     estimated_delivery_date, tracking_number,
     shipment_status)
    VALUES
    (:1, :2, :3, :4, :5,
     TO_DATE(:6, 'YYYY-MM-DD'), :7, :8)
    """,
    [
        (
            int(r["shipment_id"]),
            int(r["order_id"]),
            int(r["warehouse_id"]),
            int(r["destination_location_id"]),
            float(r["shipping_cost"]),
            r["estimated_delivery_date"],
            r["tracking_number"],
            r["shipment_status"]
        )
        for r in rows
    ]
)

print("Shipments loaded:", len(rows))


# 15. Reviews
rows = read_csv("reviews.csv")

insert_many(
    """
    INSERT INTO reviews
    (review_id, user_id, product_id,
     vendor_id, rating, review_text, review_date)
    VALUES
    (:1, :2, :3, :4, :5, :6,
     TO_TIMESTAMP(:7, 'YYYY-MM-DD HH24:MI:SS'))
    """,
    [
        (
            int(r["review_id"]),
            int(r["user_id"]),
            int(r["product_id"]),
            int(r["vendor_id"]),
            int(r["rating"]),
            r["review_text"],
            datetime.fromisoformat(
                r["review_date"]
            ).strftime("%Y-%m-%d %H:%M:%S")
        )
        for r in rows
    ]
)

print("Reviews loaded:", len(rows))


# Point the key sequences past the rows just loaded, so new orders never
# reuse an ID.  The package exists once CrownHaul_advanced_oracle21c.sql
# has been applied; before that there is nothing to sync.
try:
    cursor.callproc("crownhaul_ops.sync_sequences")
    print("Key sequences synced past the loaded data.")
except oracledb.DatabaseError:
    print("Note: run CrownHaul_advanced_oracle21c.sql next to create sequences, "
          "triggers and views (it syncs the sequences itself).")


cursor.close()
connection.close()

print("\n===================================")
print("CROWNHAUL DATA IMPORT COMPLETED!")
print("===================================")