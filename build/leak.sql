with d as (select app.business_date() as today),
l as (select l.* from core.invoice_lines l, d where l.invoice_date > d.today - 90 and l.invoice_date <= d.today),
rev as (select sum(line_amount) v from l where line_type = 'product' and invoice_type = 'sale'),
canc as (select -sum(line_amount) v, count(distinct invoice) n from l where line_type = 'product' and invoice_type = 'cancellation'),
canc_top as (select coalesce(p.description, l.stock_code) item, round(-sum(l.line_amount)) lost, count(distinct l.invoice) times
  from l left join core.products p using (stock_code) where l.line_type = 'product' and l.invoice_type = 'cancellation' group by 1 order by 2 desc limit 5),
canc_cust as (select l.customer_id, round(-sum(l.line_amount)) lost, count(distinct l.invoice) times from l where l.line_type = 'product' and l.invoice_type = 'cancellation' and l.customer_id is not null
  group by 1 having count(distinct l.invoice) >= 3 order by 2 desc limit 5),
under as (select coalesce(p.description, l.stock_code) item, round(sum((p.list_price - l.unit_price) * l.quantity)) gap, count(*) lines
  from l join core.products p using (stock_code) where l.line_type = 'product' and l.invoice_type = 'sale' and p.list_price > 0 and l.unit_price < p.list_price * 0.7
  group by 1 order by 2 desc limit 5),
under_total as (select sum((p.list_price - l.unit_price) * l.quantity) v from l join core.products p using (stock_code)
  where l.line_type = 'product' and l.invoice_type = 'sale' and p.list_price > 0 and l.unit_price < p.list_price * 0.7),
other as (select -sum(line_amount) filter (where line_type = 'discount') discounts, -sum(line_amount) filter (where line_type = 'bad_debt') bad_debt,
  sum(abs(line_amount)) filter (where line_type in ('manual', 'adjustment')) manual, count(*) filter (where line_type in ('manual', 'adjustment')) manual_lines from l),
nopost as (select count(*) n, round(sum(v)) v from (select l.invoice, sum(l.line_amount) v from l where l.invoice_type = 'sale' and l.country <> 'United Kingdom' group by 1
  having bool_and(l.line_type <> 'postage') and bool_or(l.line_type = 'product')) x)
select (select today from d)::text today, round((select v from rev)) revenue, round((select v from canc)) cancelled, (select n from canc) cancelled_orders,
  (select json_agg(canc_top) from canc_top) top_cancelled, (select json_agg(canc_cust) from canc_cust) repeat_cancellers,
  round((select v from under_total)) below_list, (select json_agg(under) from under) top_below_list,
  round((select discounts from other)) discounts, round((select bad_debt from other)) bad_debt, round((select manual from other)) manual, (select manual_lines from other) manual_lines,
  (select n from nopost) export_orders_no_postage, (select v from nopost) export_value_no_postage
