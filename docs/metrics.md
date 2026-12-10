# Metric Definitions

Every number in this project follows these definitions. The same file is later given to the
LLM so its generated SQL uses the same meanings.

| Metric | Definition | SQL idea |
|---|---|---|
| Gross revenue | Sum of `quantity * unit_price` over order lines in orders whose status is not `cancelled`. Returned orders still count | `WHERE o.status <> 'cancelled'` |
| Net revenue | Gross revenue minus the value of returned orders. Equivalent to delivered orders only | `WHERE o.status = 'delivered'` |
| Order count | Distinct non-cancelled orders | `COUNT(DISTINCT order_id)` |
| Average order value (AOV) | Gross revenue divided by order count | Sum order totals in a CTE, then `AVG` |
| Cancellation rate | Cancelled orders divided by all orders, in percent, by order date | `COUNT(*) FILTER (WHERE status = 'cancelled') / COUNT(*)` |
| Return rate | Returned order lines divided by non-cancelled order lines, in percent | Join to `orders`, count `status = 'returned'` |
| Late delivery | `delivered_date` is later than `promised_date`. Deliveries with an empty `delivered_date` are excluded | `delivered_date > promised_date` |
| Late-delivery rate | Late deliveries divided by deliveries with a delivered date, in percent, grouped by order date | |
| Customer satisfaction | Average review rating, with duplicate reviews counted once per `(order_id, product_id)` | `DISTINCT ON (order_id, product_id)` |
| Region of an order | The `region` of the customer who placed it | Join `orders` to `customers` |
| Month of an order | The calendar month of `order_date`, not of delivery | `date_trunc('month', order_date)` |
| Month-on-month change | (this month minus previous month) divided by previous month, in percent | `LAG()` window function |

## Assumptions
- All amounts are in INR and are not adjusted for inflation.
- "Last month" and similar phrases mean the last full calendar month in the data, which ends December 2025.
- Cancelled orders are excluded from revenue but included when calculating the cancellation rate.
- Diwali boosts sales in October and November. When comparing months, keep that seasonality in mind.

## Ambiguous phrases the agent should ask about
- "Revenue": gross or net?
- "Last month" or "recently": which date range?
- "South India": the `region = 'South'` group of states and cities in this dataset.
