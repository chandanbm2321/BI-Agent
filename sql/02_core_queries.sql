-- Core analytics queries for the synthetic Indian e-commerce database.
-- Metric definitions are in docs/metrics.md. Run them one at a time in pgAdmin.
-- Revenue here means gross revenue: non-cancelled orders, quantity * unit_price.

-- Q1. Headline numbers: revenue, orders and average order value
WITH order_totals AS (
    SELECT o.order_id, SUM(oi.quantity * oi.unit_price) AS order_value
    FROM orders o
    JOIN order_items oi ON oi.order_id = o.order_id
    WHERE o.status <> 'cancelled'
    GROUP BY o.order_id
)
SELECT ROUND(SUM(order_value))       AS gross_revenue_inr,
       COUNT(*)                      AS orders,
       ROUND(AVG(order_value), 2)    AS avg_order_value_inr
FROM order_totals;

-- Q2. Monthly revenue trend
SELECT date_trunc('month', o.order_date)::date AS month,
       ROUND(SUM(oi.quantity * oi.unit_price)) AS revenue_inr
FROM orders o
JOIN order_items oi ON oi.order_id = o.order_id
WHERE o.status <> 'cancelled'
GROUP BY 1
ORDER BY 1;

-- Q3. Top 5 products by revenue
SELECT p.product_name, p.category,
       ROUND(SUM(oi.quantity * oi.unit_price)) AS revenue_inr
FROM order_items oi
JOIN orders o   ON o.order_id = oi.order_id
JOIN products p ON p.product_id = oi.product_id
WHERE o.status <> 'cancelled'
GROUP BY p.product_name, p.category
ORDER BY revenue_inr DESC
LIMIT 5;

-- Q4. Revenue by region
SELECT c.region,
       ROUND(SUM(oi.quantity * oi.unit_price)) AS revenue_inr
FROM orders o
JOIN customers c    ON c.customer_id = o.customer_id
JOIN order_items oi ON oi.order_id = o.order_id
WHERE o.status <> 'cancelled'
GROUP BY c.region
ORDER BY revenue_inr DESC;

-- Q5. Month-on-month revenue change by region, 2025 (uses a CTE and LAG)
WITH monthly AS (
    SELECT c.region,
           date_trunc('month', o.order_date)::date AS month,
           SUM(oi.quantity * oi.unit_price)        AS revenue
    FROM orders o
    JOIN customers c    ON c.customer_id = o.customer_id
    JOIN order_items oi ON oi.order_id = o.order_id
    WHERE o.status <> 'cancelled'
    GROUP BY c.region, date_trunc('month', o.order_date)
),
with_prev AS (
    SELECT region, month, revenue,
           LAG(revenue) OVER (PARTITION BY region ORDER BY month) AS prev_revenue
    FROM monthly
)
SELECT region, month,
       ROUND(revenue)                                          AS revenue_inr,
       ROUND(100.0 * (revenue - prev_revenue) / prev_revenue, 1) AS mom_change_pct
FROM with_prev
WHERE month >= DATE '2025-01-01'
ORDER BY region, month;

-- Q6. Late-delivery rate by region, September and October 2025
SELECT c.region,
       date_trunc('month', o.order_date)::date AS month,
       COUNT(*)                                AS delivered_orders,
       ROUND(100.0 * COUNT(*) FILTER (WHERE d.delivered_date > d.promised_date) / COUNT(*), 1)
                                               AS late_pct
FROM deliveries d
JOIN orders o    ON o.order_id = d.order_id
JOIN customers c ON c.customer_id = o.customer_id
WHERE d.delivered_date IS NOT NULL
  AND o.order_date >= DATE '2025-09-01'
  AND o.order_date <  DATE '2025-11-01'
GROUP BY c.region, date_trunc('month', o.order_date)
ORDER BY c.region, month;

-- Q7. Average rating by region, September and October 2025 (duplicate reviews removed)
WITH unique_reviews AS (
    SELECT DISTINCT ON (order_id, product_id)
           order_id, product_id, rating
    FROM reviews
    ORDER BY order_id, product_id, review_id
)
SELECT c.region,
       date_trunc('month', o.order_date)::date AS month,
       COUNT(*)                                AS reviews,
       ROUND(AVG(r.rating), 2)                 AS avg_rating
FROM unique_reviews r
JOIN orders o    ON o.order_id = r.order_id
JOIN customers c ON c.customer_id = o.customer_id
WHERE o.order_date >= DATE '2025-09-01'
  AND o.order_date <  DATE '2025-11-01'
GROUP BY c.region, date_trunc('month', o.order_date)
ORDER BY c.region, month;

-- Q8. Cancellation rate by region and month, June to September 2025
SELECT c.region,
       date_trunc('month', o.order_date)::date AS month,
       COUNT(*)                                AS orders,
       ROUND(100.0 * COUNT(*) FILTER (WHERE o.status = 'cancelled') / COUNT(*), 1)
                                               AS cancel_pct
FROM orders o
JOIN customers c ON c.customer_id = o.customer_id
WHERE o.order_date >= DATE '2025-06-01'
  AND o.order_date <  DATE '2025-10-01'
GROUP BY c.region, date_trunc('month', o.order_date)
ORDER BY c.region, month;

-- Q9. Return rate by category (share of order lines in returned orders)
SELECT p.category,
       COUNT(*) AS order_lines,
       ROUND(100.0 * COUNT(*) FILTER (WHERE o.status = 'returned') / COUNT(*), 1)
                AS return_pct
FROM order_items oi
JOIN orders o   ON o.order_id = oi.order_id
JOIN products p ON p.product_id = oi.product_id
WHERE o.status <> 'cancelled'
GROUP BY p.category
ORDER BY return_pct DESC;

-- Q10. Top 3 products in each category by revenue (uses ROW_NUMBER)
WITH product_revenue AS (
    SELECT p.category, p.product_name,
           SUM(oi.quantity * oi.unit_price) AS revenue
    FROM order_items oi
    JOIN orders o   ON o.order_id = oi.order_id
    JOIN products p ON p.product_id = oi.product_id
    WHERE o.status <> 'cancelled'
    GROUP BY p.category, p.product_name
),
ranked AS (
    SELECT category, product_name, revenue,
           ROW_NUMBER() OVER (PARTITION BY category ORDER BY revenue DESC) AS rank_in_category
    FROM product_revenue
)
SELECT category, rank_in_category, product_name, ROUND(revenue) AS revenue_inr
FROM ranked
WHERE rank_in_category <= 3
ORDER BY category, rank_in_category;
