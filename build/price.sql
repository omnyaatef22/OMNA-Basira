with d as (select app.business_date() as today),
top as (select l.stock_code from core.invoice_lines l, d where l.line_type = 'product' and l.invoice_type = 'sale' and l.invoice_date > d.today - 365 and l.invoice_date <= d.today
  group by 1 order by sum(l.line_amount) desc limit 60),
wk as (select l.stock_code, date_trunc('week', l.invoice_date) w, sum(l.quantity) qty, sum(l.line_amount) / nullif(sum(l.quantity), 0) price
  from core.invoice_lines l join top using (stock_code), d where l.line_type = 'product' and l.invoice_type = 'sale' and l.invoice_date > d.today - 365 and l.invoice_date <= d.today
    and l.quantity between 1 and 500 group by 1, 2)
select wk.stock_code, p.description, p.list_price, json_agg(json_build_array(round(wk.price, 3), wk.qty) order by wk.w) as weeks,
  round(sum(wk.qty * wk.price) / 52) as weekly_revenue
from wk join core.products p using (stock_code) group by 1, 2, 3
