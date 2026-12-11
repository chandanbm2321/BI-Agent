# Metric Definitions

Every number in this project follows these definitions. The same file is later given to the
LLM so its generated SQL uses the same meanings.

| Metric | Definition | SQL idea |
|---|---|---|
| Revenue (without the word gross or net) | Means **gross revenue**. State this in the assumptions. Use net revenue only when the user says net, delivered only, or after returns | See gross revenue |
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
| Month-on-month change (also called growth, drop, fall or increase) | The percentage change versus the previous month: (this month minus previous month) divided by previous month, times 100. Use the rupee difference only when the user explicitly asks for the amount, the rupees or the absolute change | `LAG()` window function |

## Assumptions
- All amounts are in INR and are not adjusted for inflation.
- "Last month" and similar phrases mean the last full calendar month in the data, which ends December 2025.
- Cancelled orders are excluded from revenue but included when calculating the cancellation rate.
- Diwali boosts sales in October and November. When comparing months, keep that seasonality in mind.

## How to read common phrases (do not ask the user about these)
- "Last month", "recently" or "this month": the latest month in the data (December 2025). State it in the assumptions.
- "This year" or "last year": the latest year in the data (2025) or the year before it (2024). State it in the assumptions.
- "South India", "the South" and similar: `region = 'South'`. The same applies to North, East, West and Central.
- Revenue without the word gross or net: gross revenue.
