DROP TABLE IF EXISTS reviews, returns, deliveries, payments, order_items, orders, products, customers CASCADE;

CREATE TABLE customers (
    customer_id  VARCHAR(12) PRIMARY KEY,
    signup_date  DATE        NOT NULL,
    city         VARCHAR(50) NOT NULL,
    state        VARCHAR(50) NOT NULL,
    region       VARCHAR(20) NOT NULL
);

CREATE TABLE products (
    product_id    VARCHAR(12)   PRIMARY KEY,
    product_name  VARCHAR(100)  NOT NULL,
    category      VARCHAR(50)   NOT NULL,
    list_price    NUMERIC(10,2) NOT NULL
);

CREATE TABLE orders (
    order_id     VARCHAR(12) PRIMARY KEY,
    customer_id  VARCHAR(12) NOT NULL REFERENCES customers (customer_id),
    order_date   DATE        NOT NULL,
    status       VARCHAR(20) NOT NULL CHECK (status IN ('delivered', 'cancelled', 'returned'))
);

CREATE TABLE order_items (
    order_item_id  VARCHAR(12)   PRIMARY KEY,
    order_id       VARCHAR(12)   NOT NULL REFERENCES orders (order_id),
    product_id     VARCHAR(12)   NOT NULL REFERENCES products (product_id),
    quantity       INTEGER       NOT NULL CHECK (quantity > 0),
    unit_price     NUMERIC(10,2) NOT NULL
);

CREATE TABLE payments (
    payment_id      VARCHAR(12)   PRIMARY KEY,
    order_id        VARCHAR(12)   NOT NULL REFERENCES orders (order_id),
    payment_method  VARCHAR(30)   NOT NULL,
    amount          NUMERIC(12,2) NOT NULL
);

CREATE TABLE deliveries (
    order_id        VARCHAR(12) PRIMARY KEY REFERENCES orders (order_id),
    courier         VARCHAR(30) NOT NULL,
    promised_date   DATE        NOT NULL,
    delivered_date  DATE
);

CREATE TABLE returns (
    return_id    VARCHAR(12) PRIMARY KEY,
    order_id     VARCHAR(12) NOT NULL UNIQUE REFERENCES orders (order_id),
    reason       VARCHAR(50) NOT NULL,
    return_date  DATE        NOT NULL
);

CREATE TABLE reviews (
    review_id    VARCHAR(12) PRIMARY KEY,
    order_id     VARCHAR(12) NOT NULL REFERENCES orders (order_id),
    customer_id  VARCHAR(12) NOT NULL REFERENCES customers (customer_id),
    product_id   VARCHAR(12) NOT NULL REFERENCES products (product_id),
    rating       SMALLINT    NOT NULL CHECK (rating BETWEEN 1 AND 5),
    review_text  TEXT,
    review_date  DATE        NOT NULL
);

CREATE INDEX idx_orders_customer     ON orders (customer_id);
CREATE INDEX idx_orders_date         ON orders (order_date);
CREATE INDEX idx_items_order         ON order_items (order_id);
CREATE INDEX idx_items_product       ON order_items (product_id);
CREATE INDEX idx_payments_order      ON payments (order_id);
CREATE INDEX idx_reviews_order       ON reviews (order_id);
CREATE INDEX idx_reviews_product     ON reviews (product_id);
CREATE INDEX idx_customers_region    ON customers (region);
