-- CrownHaul - Oracle 21c Schema
CREATE TABLE categories (
    category_id NUMBER(10) PRIMARY KEY,
    category_name VARCHAR2(100) NOT NULL UNIQUE,
    description VARCHAR2(255)
);

CREATE TABLE users (
    user_id NUMBER(10) PRIMARY KEY,
    name VARCHAR2(100) NOT NULL,
    email VARCHAR2(150) NOT NULL UNIQUE,
    password_hash VARCHAR2(255) NOT NULL,
    phone VARCHAR2(15),
    role VARCHAR2(20) DEFAULT 'CUSTOMER' NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT chk_users_role CHECK (role IN ('CUSTOMER','ADMIN'))
);

CREATE TABLE vendors (
    vendor_id NUMBER(10) PRIMARY KEY,
    vendor_name VARCHAR2(100) NOT NULL,
    email VARCHAR2(150) UNIQUE,
    phone VARCHAR2(15),
    rating NUMBER(3,2),
    status VARCHAR2(20) DEFAULT 'ACTIVE' NOT NULL,
    CONSTRAINT chk_vendor_rating CHECK (rating BETWEEN 0 AND 5),
    CONSTRAINT chk_vendor_status CHECK (status IN ('ACTIVE','INACTIVE','SUSPENDED'))
);

CREATE TABLE products (
    product_id NUMBER(10) PRIMARY KEY,
    category_id NUMBER(10) NOT NULL,
    product_name VARCHAR2(150) NOT NULL,
    brand VARCHAR2(100),
    description VARCHAR2(1000),
    CONSTRAINT fk_product_category FOREIGN KEY (category_id) REFERENCES categories(category_id)
);

CREATE TABLE locations (
    location_id NUMBER(10) PRIMARY KEY,
    location_name VARCHAR2(100) NOT NULL,
    city VARCHAR2(100) NOT NULL,
    latitude NUMBER(10,7),
    longitude NUMBER(10,7),
    location_type VARCHAR2(30) NOT NULL,
    CONSTRAINT chk_location_type CHECK (location_type IN ('WAREHOUSE','HUB','CUSTOMER_ZONE'))
);

CREATE TABLE vendor_products (
    vendor_product_id NUMBER(10) PRIMARY KEY,
    vendor_id NUMBER(10) NOT NULL,
    product_id NUMBER(10) NOT NULL,
    price NUMBER(10,2) NOT NULL,
    seller_rating NUMBER(3,2),
    return_days NUMBER(4) DEFAULT 7,
    status VARCHAR2(20) DEFAULT 'ACTIVE' NOT NULL,
    CONSTRAINT fk_vp_vendor FOREIGN KEY (vendor_id) REFERENCES vendors(vendor_id),
    CONSTRAINT fk_vp_product FOREIGN KEY (product_id) REFERENCES products(product_id),
    CONSTRAINT uq_vendor_product UNIQUE (vendor_id, product_id),
    CONSTRAINT chk_vp_price CHECK (price >= 0),
    CONSTRAINT chk_vp_rating CHECK (seller_rating BETWEEN 0 AND 5),
    CONSTRAINT chk_vp_return_days CHECK (return_days >= 0)
);

CREATE TABLE warehouses (
    warehouse_id NUMBER(10) PRIMARY KEY,
    vendor_id NUMBER(10) NOT NULL,
    location_id NUMBER(10) NOT NULL UNIQUE,
    warehouse_name VARCHAR2(100) NOT NULL,
    CONSTRAINT fk_warehouse_vendor FOREIGN KEY (vendor_id) REFERENCES vendors(vendor_id),
    CONSTRAINT fk_warehouse_location FOREIGN KEY (location_id) REFERENCES locations(location_id)
);

CREATE TABLE inventory (
    inventory_id NUMBER(10) PRIMARY KEY,
    warehouse_id NUMBER(10) NOT NULL,
    product_id NUMBER(10) NOT NULL,
    quantity NUMBER(10) DEFAULT 0 NOT NULL,
    reorder_level NUMBER(10) DEFAULT 0 NOT NULL,
    CONSTRAINT fk_inventory_warehouse FOREIGN KEY (warehouse_id) REFERENCES warehouses(warehouse_id),
    CONSTRAINT fk_inventory_product FOREIGN KEY (product_id) REFERENCES products(product_id),
    CONSTRAINT uq_inventory_item UNIQUE (warehouse_id, product_id),
    CONSTRAINT chk_inventory_quantity CHECK (quantity >= 0),
    CONSTRAINT chk_inventory_reorder CHECK (reorder_level >= 0)
);

CREATE TABLE orders (
    order_id NUMBER(10) PRIMARY KEY,
    user_id NUMBER(10) NOT NULL,
    order_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP NOT NULL,
    total_amount NUMBER(12,2) DEFAULT 0 NOT NULL,
    order_status VARCHAR2(30) DEFAULT 'PLACED' NOT NULL,
    CONSTRAINT fk_order_user FOREIGN KEY (user_id) REFERENCES users(user_id),
    CONSTRAINT chk_order_amount CHECK (total_amount >= 0),
    CONSTRAINT chk_order_status CHECK (order_status IN ('PLACED','PROCESSING','SHIPPED','DELIVERED','CANCELLED'))
);

CREATE TABLE order_items (
    order_item_id NUMBER(10) PRIMARY KEY,
    order_id NUMBER(10) NOT NULL,
    product_id NUMBER(10) NOT NULL,
    quantity NUMBER(10) NOT NULL,
    unit_price NUMBER(10,2) NOT NULL,
    subtotal NUMBER(12,2) NOT NULL,
    CONSTRAINT fk_order_item_order FOREIGN KEY (order_id) REFERENCES orders(order_id),
    CONSTRAINT fk_order_item_product FOREIGN KEY (product_id) REFERENCES products(product_id),
    CONSTRAINT chk_order_item_quantity CHECK (quantity > 0),
    CONSTRAINT chk_order_item_price CHECK (unit_price >= 0),
    CONSTRAINT chk_order_item_subtotal CHECK (subtotal >= 0)
);

CREATE TABLE payments (
    payment_id NUMBER(10) PRIMARY KEY,
    order_id NUMBER(10) NOT NULL UNIQUE,
    payment_method VARCHAR2(30) NOT NULL,
    amount NUMBER(12,2) NOT NULL,
    payment_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    payment_status VARCHAR2(30) NOT NULL,
    transaction_ref VARCHAR2(100) UNIQUE,
    CONSTRAINT fk_payment_order FOREIGN KEY (order_id) REFERENCES orders(order_id),
    CONSTRAINT chk_payment_amount CHECK (amount >= 0),
    CONSTRAINT chk_payment_method CHECK (payment_method IN ('UPI','CARD','NET_BANKING','COD')),
    CONSTRAINT chk_payment_status CHECK (payment_status IN ('PENDING','SUCCESS','FAILED','REFUNDED'))
);

CREATE TABLE delivery_routes (
    route_id NUMBER(10) PRIMARY KEY,
    source_location_id NUMBER(10) NOT NULL,
    destination_location_id NUMBER(10) NOT NULL,
    distance_km NUMBER(8,2) NOT NULL,
    travel_time_min NUMBER(10) NOT NULL,
    shipping_cost NUMBER(10,2) NOT NULL,
    CONSTRAINT fk_route_source FOREIGN KEY (source_location_id) REFERENCES locations(location_id),
    CONSTRAINT fk_route_destination FOREIGN KEY (destination_location_id) REFERENCES locations(location_id),
    CONSTRAINT chk_route_locations CHECK (source_location_id <> destination_location_id),
    CONSTRAINT chk_route_distance CHECK (distance_km > 0),
    CONSTRAINT chk_route_time CHECK (travel_time_min > 0),
    CONSTRAINT chk_route_cost CHECK (shipping_cost >= 0)
);

CREATE TABLE fulfillment (
    fulfillment_id NUMBER(10) PRIMARY KEY,
    order_item_id NUMBER(10) NOT NULL,
    vendor_id NUMBER(10) NOT NULL,
    warehouse_id NUMBER(10) NOT NULL,
    quantity_allocated NUMBER(10) NOT NULL,
    shipping_cost NUMBER(10,2) DEFAULT 0 NOT NULL,
    estimated_days NUMBER(5) NOT NULL,
    fulfillment_status VARCHAR2(30) DEFAULT 'ALLOCATED' NOT NULL,
    CONSTRAINT fk_fulfillment_item FOREIGN KEY (order_item_id) REFERENCES order_items(order_item_id),
    CONSTRAINT fk_fulfillment_vendor FOREIGN KEY (vendor_id) REFERENCES vendors(vendor_id),
    CONSTRAINT fk_fulfillment_warehouse FOREIGN KEY (warehouse_id) REFERENCES warehouses(warehouse_id),
    CONSTRAINT chk_fulfillment_qty CHECK (quantity_allocated > 0),
    CONSTRAINT chk_fulfillment_cost CHECK (shipping_cost >= 0),
    CONSTRAINT chk_fulfillment_days CHECK (estimated_days >= 0),
    CONSTRAINT chk_fulfillment_status CHECK (fulfillment_status IN ('ALLOCATED','PROCESSING','SHIPPED','DELIVERED','CANCELLED'))
);

CREATE TABLE shipments (
    shipment_id NUMBER(10) PRIMARY KEY,
    order_id NUMBER(10) NOT NULL,
    warehouse_id NUMBER(10) NOT NULL,
    destination_location_id NUMBER(10) NOT NULL,
    shipping_cost NUMBER(10,2) DEFAULT 0 NOT NULL,
    estimated_delivery_date DATE,
    tracking_number VARCHAR2(100) NOT NULL UNIQUE,
    shipment_status VARCHAR2(30) DEFAULT 'CREATED' NOT NULL,
    CONSTRAINT fk_shipment_order FOREIGN KEY (order_id) REFERENCES orders(order_id),
    CONSTRAINT fk_shipment_warehouse FOREIGN KEY (warehouse_id) REFERENCES warehouses(warehouse_id),
    CONSTRAINT fk_shipment_destination FOREIGN KEY (destination_location_id) REFERENCES locations(location_id),
    CONSTRAINT chk_shipment_cost CHECK (shipping_cost >= 0),
    CONSTRAINT chk_shipment_status CHECK (shipment_status IN ('CREATED','IN_TRANSIT','DELIVERED','CANCELLED'))
);

CREATE TABLE reviews (
    review_id NUMBER(10) PRIMARY KEY,
    user_id NUMBER(10) NOT NULL,
    product_id NUMBER(10) NOT NULL,
    vendor_id NUMBER(10) NOT NULL,
    rating NUMBER(1) NOT NULL,
    review_text VARCHAR2(1000),
    review_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_review_user FOREIGN KEY (user_id) REFERENCES users(user_id),
    CONSTRAINT fk_review_product FOREIGN KEY (product_id) REFERENCES products(product_id),
    CONSTRAINT fk_review_vendor FOREIGN KEY (vendor_id) REFERENCES vendors(vendor_id),
    CONSTRAINT chk_review_rating CHECK (rating BETWEEN 1 AND 5)
);

CREATE INDEX idx_products_category ON products(category_id);
CREATE INDEX idx_vp_product ON vendor_products(product_id);
CREATE INDEX idx_vp_vendor ON vendor_products(vendor_id);
CREATE INDEX idx_inventory_product ON inventory(product_id);
CREATE INDEX idx_orders_user ON orders(user_id);
CREATE INDEX idx_order_items_order ON order_items(order_id);
CREATE INDEX idx_order_items_product ON order_items(product_id);
CREATE INDEX idx_fulfillment_order_item ON fulfillment(order_item_id);
CREATE INDEX idx_fulfillment_warehouse ON fulfillment(warehouse_id);
CREATE INDEX idx_shipments_order ON shipments(order_id);
CREATE INDEX idx_routes_source ON delivery_routes(source_location_id);
CREATE INDEX idx_routes_destination ON delivery_routes(destination_location_id);
CREATE INDEX idx_reviews_product ON reviews(product_id);
CREATE INDEX idx_reviews_vendor ON reviews(vendor_id);

COMMIT;

SELECT table_name FROM user_tables ORDER BY table_name;
