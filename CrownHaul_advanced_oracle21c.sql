-- =====================================================================
-- CrownHaul - advanced Oracle objects (run AFTER the base schema and
-- load_data.py).  SQL*Plus / SQL Developer script format: PL/SQL units
-- end with a line containing only "/".
--
--   1. Sequences for every generated key
--   2. Composite foreign key: a fulfillment row may only use a warehouse
--      owned by its own vendor; user roles CUSTOMER / VENDOR / ADMIN
--   3. Supporting tables: inventory_audit, reorder_requests,
--      order_status_history
--   4. Package crownhaul_ops (stock status, shipment workflow, restock,
--      sequence sync, report refresh)
--   5. Triggers: inventory audit, automatic reorder requests, order
--      status history, shipment date validation
--   6. Views (incl. window functions) and a materialized view
--
-- Required privileges for the CrownHaul user (Oracle XE "RESOURCE" does
-- not include views):
--   GRANT CREATE VIEW, CREATE MATERIALIZED VIEW TO crownhaul;
-- =====================================================================

-- ---------------------------------------------------------------------
-- 1. Sequences (restarted past the loaded data by crownhaul_ops.sync_sequences)
-- ---------------------------------------------------------------------
CREATE SEQUENCE orders_seq      START WITH 1 INCREMENT BY 1 CACHE 20;
CREATE SEQUENCE order_items_seq START WITH 1 INCREMENT BY 1 CACHE 20;
CREATE SEQUENCE payments_seq    START WITH 1 INCREMENT BY 1 CACHE 20;
CREATE SEQUENCE fulfillment_seq START WITH 1 INCREMENT BY 1 CACHE 20;
CREATE SEQUENCE shipments_seq   START WITH 1 INCREMENT BY 1 CACHE 20;

-- ---------------------------------------------------------------------
-- 2. Composite foreign key: (warehouse_id, vendor_id) must exist together
-- ---------------------------------------------------------------------
ALTER TABLE warehouses ADD CONSTRAINT uq_warehouse_vendor UNIQUE (warehouse_id, vendor_id);

ALTER TABLE fulfillment ADD CONSTRAINT fk_fulfillment_vendor_warehouse
    FOREIGN KEY (warehouse_id, vendor_id) REFERENCES warehouses (warehouse_id, vendor_id);

-- ---------------------------------------------------------------------
-- 2b. Roles: CUSTOMER, VENDOR (linked to the vendor they work for), ADMIN
-- ---------------------------------------------------------------------
ALTER TABLE users DROP CONSTRAINT chk_users_role;
ALTER TABLE users ADD CONSTRAINT chk_users_role CHECK (role IN ('CUSTOMER', 'VENDOR', 'ADMIN'));
ALTER TABLE users ADD (vendor_id NUMBER(10),
                       last_login_at TIMESTAMP,
                       CONSTRAINT fk_user_vendor FOREIGN KEY (vendor_id) REFERENCES vendors (vendor_id));
-- A vendor account must name its vendor; nobody else may.
ALTER TABLE users ADD CONSTRAINT chk_users_vendor_link CHECK (
    (role = 'VENDOR' AND vendor_id IS NOT NULL) OR (role <> 'VENDOR' AND vendor_id IS NULL));
CREATE INDEX idx_users_vendor ON users (vendor_id);

-- ---------------------------------------------------------------------
-- 3. Supporting tables (identity columns)
-- ---------------------------------------------------------------------
CREATE TABLE inventory_audit (
    audit_id      NUMBER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    inventory_id  NUMBER(10) NOT NULL,
    warehouse_id  NUMBER(10) NOT NULL,
    product_id    NUMBER(10) NOT NULL,
    old_quantity  NUMBER(10) NOT NULL,
    new_quantity  NUMBER(10) NOT NULL,
    change_qty    NUMBER(10) GENERATED ALWAYS AS (new_quantity - old_quantity) VIRTUAL,
    changed_at    TIMESTAMP DEFAULT SYSTIMESTAMP NOT NULL,
    changed_by    VARCHAR2(128) DEFAULT USER NOT NULL,
    CONSTRAINT fk_audit_inventory FOREIGN KEY (inventory_id) REFERENCES inventory (inventory_id)
);

CREATE INDEX idx_audit_inventory ON inventory_audit (inventory_id, changed_at);

CREATE TABLE reorder_requests (
    request_id          NUMBER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    inventory_id        NUMBER(10) NOT NULL,
    warehouse_id        NUMBER(10) NOT NULL,
    product_id          NUMBER(10) NOT NULL,
    quantity_at_request NUMBER(10) NOT NULL,
    reorder_level       NUMBER(10) NOT NULL,
    suggested_quantity  NUMBER(10) NOT NULL,
    status              VARCHAR2(20) DEFAULT 'OPEN' NOT NULL,
    created_at          TIMESTAMP DEFAULT SYSTIMESTAMP NOT NULL,
    closed_at           TIMESTAMP,
    CONSTRAINT fk_reorder_inventory FOREIGN KEY (inventory_id) REFERENCES inventory (inventory_id),
    CONSTRAINT chk_reorder_status CHECK (status IN ('OPEN', 'FULFILLED', 'CANCELLED')),
    CONSTRAINT chk_reorder_suggested CHECK (suggested_quantity > 0),
    CONSTRAINT chk_reorder_closed CHECK ((status = 'OPEN' AND closed_at IS NULL)
                                         OR (status <> 'OPEN' AND closed_at IS NOT NULL))
);

-- At most one OPEN request per inventory row (function-based unique index:
-- rows that are not OPEN map to NULL, which a unique index ignores).
CREATE UNIQUE INDEX uq_reorder_one_open ON reorder_requests (
    CASE WHEN status = 'OPEN' THEN inventory_id END
);

CREATE TABLE order_status_history (
    history_id  NUMBER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    order_id    NUMBER(10) NOT NULL,
    old_status  VARCHAR2(30) NOT NULL,
    new_status  VARCHAR2(30) NOT NULL,
    changed_at  TIMESTAMP DEFAULT SYSTIMESTAMP NOT NULL,
    changed_by  VARCHAR2(128) DEFAULT USER NOT NULL,
    CONSTRAINT fk_history_order FOREIGN KEY (order_id) REFERENCES orders (order_id)
);

CREATE INDEX idx_history_order ON order_status_history (order_id, changed_at);

-- ---------------------------------------------------------------------
-- 4. Package crownhaul_ops
--    None of these procedures commit: the caller owns the transaction.
--    Error codes: -20001 not found, -20002 invalid shipment transition,
--                 -20003 invalid argument.
-- ---------------------------------------------------------------------
CREATE OR REPLACE PACKAGE crownhaul_ops AS
    FUNCTION stock_status (p_quantity IN NUMBER, p_reorder_level IN NUMBER)
        RETURN VARCHAR2 DETERMINISTIC;

    PROCEDURE update_shipment_status (p_shipment_id IN NUMBER, p_new_status IN VARCHAR2);

    PROCEDURE restock (p_inventory_id IN NUMBER, p_quantity IN NUMBER);

    PROCEDURE sync_sequences;

    PROCEDURE refresh_reports;
END crownhaul_ops;
/

CREATE OR REPLACE PACKAGE BODY crownhaul_ops AS

    FUNCTION stock_status (p_quantity IN NUMBER, p_reorder_level IN NUMBER)
        RETURN VARCHAR2 DETERMINISTIC
    IS
    BEGIN
        IF p_quantity <= 0 THEN
            RETURN 'OUT_OF_STOCK';
        ELSIF p_quantity <= p_reorder_level THEN
            RETURN 'LOW';
        END IF;
        RETURN 'OK';
    END stock_status;

    -- Move one shipment through CREATED -> IN_TRANSIT -> DELIVERED (or to
    -- CANCELLED before delivery), update its fulfillment rows, and derive
    -- the order status from ALL of the order's shipments.
    PROCEDURE update_shipment_status (p_shipment_id IN NUMBER, p_new_status IN VARCHAR2)
    IS
        v_order_id      shipments.order_id%TYPE;
        v_warehouse_id  shipments.warehouse_id%TYPE;
        v_current       shipments.shipment_status%TYPE;
        v_new           shipments.shipment_status%TYPE := UPPER(TRIM(p_new_status));
        v_total         PLS_INTEGER;
        v_delivered     PLS_INTEGER;
        v_moving        PLS_INTEGER;
        v_cancelled     PLS_INTEGER;
        v_order_status  orders.order_status%TYPE;
    BEGIN
        BEGIN
            SELECT order_id, warehouse_id, shipment_status
              INTO v_order_id, v_warehouse_id, v_current
              FROM shipments
             WHERE shipment_id = p_shipment_id
               FOR UPDATE;
        EXCEPTION
            WHEN NO_DATA_FOUND THEN
                RAISE_APPLICATION_ERROR(-20001, 'Shipment ' || p_shipment_id || ' does not exist.');
        END;

        IF NOT ((v_current = 'CREATED'    AND v_new IN ('IN_TRANSIT', 'CANCELLED'))
             OR (v_current = 'IN_TRANSIT' AND v_new IN ('DELIVERED', 'CANCELLED'))) THEN
            RAISE_APPLICATION_ERROR(-20002,
                'Shipment ' || p_shipment_id || ' cannot move from ' || v_current || ' to ' || v_new || '.');
        END IF;

        UPDATE shipments SET shipment_status = v_new WHERE shipment_id = p_shipment_id;

        UPDATE fulfillment f
           SET f.fulfillment_status = CASE v_new
                                          WHEN 'IN_TRANSIT' THEN 'SHIPPED'
                                          ELSE v_new
                                      END
         WHERE f.warehouse_id = v_warehouse_id
           AND f.order_item_id IN (SELECT order_item_id FROM order_items WHERE order_id = v_order_id);

        SELECT COUNT(*),
               COUNT(CASE WHEN shipment_status = 'DELIVERED' THEN 1 END),
               COUNT(CASE WHEN shipment_status IN ('IN_TRANSIT', 'DELIVERED') THEN 1 END),
               COUNT(CASE WHEN shipment_status = 'CANCELLED' THEN 1 END)
          INTO v_total, v_delivered, v_moving, v_cancelled
          FROM shipments
         WHERE order_id = v_order_id;

        v_order_status := CASE
                              WHEN v_cancelled = v_total THEN 'CANCELLED'
                              WHEN v_delivered = v_total - v_cancelled THEN 'DELIVERED'
                              WHEN v_moving > 0 THEN 'SHIPPED'
                              ELSE NULL
                          END;

        IF v_order_status IS NOT NULL THEN
            UPDATE orders
               SET order_status = v_order_status
             WHERE order_id = v_order_id
               AND order_status <> v_order_status;   -- fires trg_order_status_history
        END IF;
    END update_shipment_status;

    PROCEDURE restock (p_inventory_id IN NUMBER, p_quantity IN NUMBER)
    IS
    BEGIN
        IF p_quantity IS NULL OR p_quantity <= 0 THEN
            RAISE_APPLICATION_ERROR(-20003, 'Restock quantity must be greater than zero.');
        END IF;
        UPDATE inventory                                     -- fires audit + reorder triggers
           SET quantity = quantity + p_quantity
         WHERE inventory_id = p_inventory_id;
        IF SQL%ROWCOUNT = 0 THEN
            RAISE_APPLICATION_ERROR(-20001, 'Inventory row ' || p_inventory_id || ' does not exist.');
        END IF;
    END restock;

    -- Restart each sequence just past the highest key already in its table
    -- (run after bulk-loading rows with explicit IDs).  DDL: commits.
    PROCEDURE sync_sequences
    IS
        TYPE t_pair IS RECORD (seq VARCHAR2(30), tab VARCHAR2(30), col VARCHAR2(30));
        TYPE t_pairs IS TABLE OF t_pair;
        v_pairs t_pairs := t_pairs(
            t_pair('ORDERS_SEQ', 'ORDERS', 'ORDER_ID'),
            t_pair('ORDER_ITEMS_SEQ', 'ORDER_ITEMS', 'ORDER_ITEM_ID'),
            t_pair('PAYMENTS_SEQ', 'PAYMENTS', 'PAYMENT_ID'),
            t_pair('FULFILLMENT_SEQ', 'FULFILLMENT', 'FULFILLMENT_ID'),
            t_pair('SHIPMENTS_SEQ', 'SHIPMENTS', 'SHIPMENT_ID'));
        v_next NUMBER;
    BEGIN
        FOR i IN 1 .. v_pairs.COUNT LOOP
            EXECUTE IMMEDIATE 'SELECT NVL(MAX(' || v_pairs(i).col || '), 0) + 1 FROM ' || v_pairs(i).tab
                INTO v_next;
            EXECUTE IMMEDIATE 'ALTER SEQUENCE ' || v_pairs(i).seq || ' RESTART START WITH ' || v_next;
        END LOOP;
    END sync_sequences;

    PROCEDURE refresh_reports
    IS
    BEGIN
        DBMS_MVIEW.REFRESH('MV_MONTHLY_REVENUE', method => 'C');
    END refresh_reports;

END crownhaul_ops;
/

-- ---------------------------------------------------------------------
-- 5. Triggers
-- ---------------------------------------------------------------------

-- Every stock change is recorded: who, when, from what to what.
CREATE OR REPLACE TRIGGER trg_inventory_audit
AFTER UPDATE OF quantity ON inventory
FOR EACH ROW
WHEN (NEW.quantity <> OLD.quantity)
BEGIN
    INSERT INTO inventory_audit (inventory_id, warehouse_id, product_id, old_quantity, new_quantity)
    VALUES (:NEW.inventory_id, :NEW.warehouse_id, :NEW.product_id, :OLD.quantity, :NEW.quantity);
END;
/

-- Falling to the reorder level opens a reorder request (one at a time);
-- climbing back above it marks the open request FULFILLED.
CREATE OR REPLACE TRIGGER trg_inventory_reorder
AFTER UPDATE OF quantity ON inventory
FOR EACH ROW
WHEN (NEW.quantity <> OLD.quantity)
BEGIN
    IF :NEW.quantity <= :NEW.reorder_level AND :OLD.quantity > :OLD.reorder_level THEN
        INSERT INTO reorder_requests (inventory_id, warehouse_id, product_id, quantity_at_request,
                                      reorder_level, suggested_quantity)
        SELECT :NEW.inventory_id, :NEW.warehouse_id, :NEW.product_id, :NEW.quantity,
               :NEW.reorder_level, GREATEST(:NEW.reorder_level * 3 - :NEW.quantity, 1)
          FROM dual
         WHERE NOT EXISTS (SELECT 1 FROM reorder_requests
                            WHERE inventory_id = :NEW.inventory_id AND status = 'OPEN');
    ELSIF :NEW.quantity > :NEW.reorder_level AND :OLD.quantity <= :OLD.reorder_level THEN
        UPDATE reorder_requests
           SET status = 'FULFILLED', closed_at = SYSTIMESTAMP
         WHERE inventory_id = :NEW.inventory_id AND status = 'OPEN';
    END IF;
END;
/

-- Order status changes are kept as history.
CREATE OR REPLACE TRIGGER trg_order_status_history
AFTER UPDATE OF order_status ON orders
FOR EACH ROW
WHEN (NEW.order_status <> OLD.order_status)
BEGIN
    INSERT INTO order_status_history (order_id, old_status, new_status)
    VALUES (:NEW.order_id, :OLD.order_status, :NEW.order_status);
END;
/

-- A shipment can never be due before its order was placed.
CREATE OR REPLACE TRIGGER trg_shipment_date_check
BEFORE INSERT OR UPDATE OF estimated_delivery_date ON shipments
FOR EACH ROW
WHEN (NEW.estimated_delivery_date IS NOT NULL)
DECLARE
    v_order_date orders.order_date%TYPE;
BEGIN
    SELECT order_date INTO v_order_date FROM orders WHERE order_id = :NEW.order_id;
    IF :NEW.estimated_delivery_date < TRUNC(v_order_date) THEN
        RAISE_APPLICATION_ERROR(-20004,
            'Shipment delivery date ' || TO_CHAR(:NEW.estimated_delivery_date, 'YYYY-MM-DD')
            || ' is before order date ' || TO_CHAR(v_order_date, 'YYYY-MM-DD') || '.');
    END IF;
END;
/

-- ---------------------------------------------------------------------
-- 6. Views
-- ---------------------------------------------------------------------

-- Stock position per warehouse and product, with an open-reorder flag.
CREATE OR REPLACE VIEW v_inventory_status AS
SELECT i.inventory_id,
       w.warehouse_id,
       w.warehouse_name,
       v.vendor_id,
       v.vendor_name,
       p.product_id,
       p.product_name,
       i.quantity,
       i.reorder_level,
       crownhaul_ops.stock_status(i.quantity, i.reorder_level) AS stock_status,
       CASE WHEN EXISTS (SELECT 1 FROM reorder_requests r
                          WHERE r.inventory_id = i.inventory_id AND r.status = 'OPEN')
            THEN 'Y' ELSE 'N' END AS reorder_open
  FROM inventory i
  JOIN warehouses w ON w.warehouse_id = i.warehouse_id
  JOIN vendors v    ON v.vendor_id = w.vendor_id
  JOIN products p   ON p.product_id = i.product_id;

-- One row per order: lines, warehouses used, money, payment and progress.
CREATE OR REPLACE VIEW v_order_summary AS
SELECT o.order_id,
       o.user_id,
       o.order_date,
       o.order_status,
       (SELECT COUNT(*) FROM order_items oi WHERE oi.order_id = o.order_id) AS item_lines,
       (SELECT COUNT(*) FROM shipments s WHERE s.order_id = o.order_id)     AS shipments,
       (SELECT NVL(SUM(oi.subtotal), 0) FROM order_items oi WHERE oi.order_id = o.order_id) AS product_amount,
       (SELECT NVL(SUM(s.shipping_cost), 0) FROM shipments s WHERE s.order_id = o.order_id) AS shipping_cost,
       o.total_amount,
       pay.payment_method,
       pay.payment_status
  FROM orders o
  LEFT JOIN payments pay ON pay.order_id = o.order_id;

-- Vendor leaderboard: window functions rank vendors and show revenue share.
CREATE OR REPLACE VIEW v_vendor_performance AS
WITH sales AS (
    SELECT f.vendor_id,
           COUNT(DISTINCT oi.order_id) AS orders_fulfilled,
           SUM(oi.quantity)            AS units_sold,
           SUM(oi.subtotal)            AS revenue
      FROM fulfillment f
      JOIN order_items oi ON oi.order_item_id = f.order_item_id
      JOIN orders o       ON o.order_id = oi.order_id
     WHERE o.order_status <> 'CANCELLED'
     GROUP BY f.vendor_id
),
ratings AS (
    SELECT vendor_id, ROUND(AVG(rating), 2) AS avg_review_rating, COUNT(*) AS reviews
      FROM reviews
     GROUP BY vendor_id
)
SELECT v.vendor_id,
       v.vendor_name,
       v.rating                                   AS vendor_rating,
       (SELECT COUNT(*) FROM warehouses w WHERE w.vendor_id = v.vendor_id)     AS warehouses,
       (SELECT COUNT(*) FROM vendor_products vp WHERE vp.vendor_id = v.vendor_id) AS listings,
       NVL(s.orders_fulfilled, 0)                 AS orders_fulfilled,
       NVL(s.units_sold, 0)                       AS units_sold,
       NVL(s.revenue, 0)                          AS revenue,
       r.avg_review_rating,
       NVL(r.reviews, 0)                          AS reviews,
       RANK() OVER (ORDER BY NVL(s.revenue, 0) DESC) AS revenue_rank,
       ROUND(100 * RATIO_TO_REPORT(NVL(s.revenue, 0)) OVER (), 2) AS revenue_share_pct
  FROM vendors v
  LEFT JOIN sales s   ON s.vendor_id = v.vendor_id
  LEFT JOIN ratings r ON r.vendor_id = v.vendor_id;

-- Monthly revenue report, refreshed on demand (crownhaul_ops.refresh_reports).
-- Window functions add a running total and month-over-month growth.
CREATE MATERIALIZED VIEW mv_monthly_revenue
BUILD IMMEDIATE
REFRESH COMPLETE ON DEMAND
AS
WITH monthly AS (
    SELECT TRUNC(o.order_date, 'MM')                         AS month_start,
           COUNT(*)                                          AS orders,
           SUM(o.total_amount)                               AS revenue,
           SUM(o.total_amount - NVL(items.product_amount, 0)) AS shipping_revenue
      FROM orders o
      LEFT JOIN (SELECT order_id, SUM(subtotal) AS product_amount
                   FROM order_items GROUP BY order_id) items ON items.order_id = o.order_id
     WHERE o.order_status <> 'CANCELLED'
     GROUP BY TRUNC(o.order_date, 'MM')
)
SELECT month_start,
       orders,
       ROUND(revenue, 2)                                         AS revenue,
       ROUND(shipping_revenue, 2)                                AS shipping_revenue,
       ROUND(revenue / orders, 2)                                AS avg_order_value,
       ROUND(SUM(revenue) OVER (ORDER BY month_start), 2)        AS running_revenue,
       ROUND(100 * (revenue - LAG(revenue) OVER (ORDER BY month_start))
                 / NULLIF(LAG(revenue) OVER (ORDER BY month_start), 0), 2) AS growth_pct
  FROM monthly;

-- ---------------------------------------------------------------------
-- 7. Index tuning (see docs/INDEX_TUNING.md for the EXPLAIN PLAN evidence)
-- ---------------------------------------------------------------------
-- Order history: filter by customer AND return newest first from the index
-- itself (no sort).  Makes the old single-column idx_orders_user redundant.
CREATE INDEX idx_orders_user_date ON orders (user_id, order_date DESC);
DROP INDEX idx_orders_user;

-- (An index on orders(order_date) was benchmarked at 250,000 orders and the
-- optimizer still preferred a full scan, so it is deliberately NOT created.)

-- Vendor work queue: a vendor's fulfillment rows by status.  Also indexes
-- the vendor_id foreign key.
CREATE INDEX idx_fulfillment_vendor_status ON fulfillment (vendor_id, fulfillment_status);

-- Covers the composite foreign key (warehouse_id, vendor_id); replaces the
-- single-column warehouse index, which it makes redundant.
CREATE INDEX idx_fulfillment_wh_vendor ON fulfillment (warehouse_id, vendor_id);
DROP INDEX idx_fulfillment_warehouse;

-- Warehouse dispatch queue: a warehouse's shipments by status (also indexes
-- the warehouse_id foreign key).
CREATE INDEX idx_shipments_wh_status ON shipments (warehouse_id, shipment_status);

-- Remaining unindexed foreign keys.  Without these, updating or deleting a
-- parent row makes Oracle lock the whole child table.
CREATE INDEX idx_shipments_destination ON shipments (destination_location_id);
CREATE INDEX idx_reviews_user ON reviews (user_id);
CREATE INDEX idx_reorder_inventory ON reorder_requests (inventory_id);
CREATE INDEX idx_warehouses_vendor ON warehouses (vendor_id);

BEGIN
    DBMS_STATS.GATHER_SCHEMA_STATS(USER);
END;
/

-- Stock that is already at or below its reorder level when this script runs
-- never "crosses" the threshold, so the trigger would not see it: open its
-- reorder requests once here.
INSERT INTO reorder_requests (inventory_id, warehouse_id, product_id, quantity_at_request,
                              reorder_level, suggested_quantity)
SELECT i.inventory_id, i.warehouse_id, i.product_id, i.quantity, i.reorder_level,
       GREATEST(i.reorder_level * 3 - i.quantity, 1)
  FROM inventory i
 WHERE i.quantity <= i.reorder_level
   AND NOT EXISTS (SELECT 1 FROM reorder_requests r
                    WHERE r.inventory_id = i.inventory_id AND r.status = 'OPEN');

-- Point the sequences past the loaded data.
BEGIN
    crownhaul_ops.sync_sequences;
END;
/
