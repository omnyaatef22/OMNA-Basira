with p as (select DAYX::date as day),
b as (select p.day - 7 * g as d from p, generate_series(1, 8) g),
cur as (select l.* from core.invoice_lines l, p where l.invoice_date = p.day and l.line_type = 'product'),
base as (select l.* from core.invoice_lines l where l.invoice_date in (select d from b) and l.line_type = 'product'),
by_country as (select country, round(coalesce(c, 0) - coalesce(bb, 0)) as delta, round(coalesce(c, 0)) as now, round(coalesce(bb, 0)) as usual from
  (select country, sum(line_amount) c from cur where invoice_type = 'sale' group by 1) x full join (select country, sum(line_amount) / 8 bb from base where invoice_type = 'sale' group by 1) y using (country)
  order by abs(coalesce(c, 0) - coalesce(bb, 0)) desc limit 5),
by_product as (select coalesce(pr.description, stock_code) item, round(coalesce(c, 0) - coalesce(bb, 0)) as delta, round(coalesce(c, 0)) as now, round(coalesce(bb, 0)) as usual from
  (select stock_code, sum(line_amount) c from cur where invoice_type = 'sale' group by 1) x full join (select stock_code, sum(line_amount) / 8 bb from base where invoice_type = 'sale' group by 1) y using (stock_code)
  left join core.products pr using (stock_code) order by abs(coalesce(c, 0) - coalesce(bb, 0)) desc limit 5),
kind as (select l.*, case when l.customer_id is null then 'guest' when cu.first_seen = l.invoice_date then 'new' else 'returning' end as ck from cur l left join core.customers cu using (customer_id)),
kind_b as (select l.*, case when l.customer_id is null then 'guest' when cu.first_seen = l.invoice_date then 'new' else 'returning' end as ck from base l left join core.customers cu using (customer_id)),
by_kind as (select ck, round(coalesce(c, 0)) now, round(coalesce(bb, 0)) usual, coalesce(o, 0) orders_now, round(coalesce(ob, 0), 1) orders_usual from
  (select ck, sum(line_amount) c, count(distinct invoice) o from kind where invoice_type = 'sale' group by 1) x full join (select ck, sum(line_amount) / 8 bb, count(distinct invoice) / 8.0 ob from kind_b where invoice_type = 'sale' group by 1) y using (ck)),
canc as (select coalesce(pr.description, stock_code) item, customer_id, round(-sum(line_amount)) lost from cur left join core.products pr using (stock_code) where invoice_type = 'cancellation' group by 1, 2 order by 3 desc limit 5),
big as (select invoice, customer_id, country, round(sum(line_amount)) amount from cur where invoice_type = 'sale' group by 1, 2, 3 order by 4 desc limit 3)
select (select day::text from p) as day, (select json_agg(by_country) from by_country) by_country, (select json_agg(by_product) from by_product) by_product,
  (select json_agg(by_kind) from by_kind) by_customer_type, (select json_agg(canc) from canc) top_cancellations, (select json_agg(big) from big) biggest_orders
