-- Rebuilds analytics.daily_kpis for a date range (whole history when called with defaults).
create or replace function analytics.refresh_daily_kpis(d1 date default '2009-12-01', d2 date default '2011-12-31') returns integer
language plpgsql as $fn$
declare n integer;
begin
  delete from analytics.daily_kpis where day between d1 and d2;
  insert into analytics.daily_kpis (day, revenue, orders, customers, units, avg_order_value, new_customers, cancelled_value, discount_value, bad_debt_value, fees_value)
  select d.day,
    coalesce(s.revenue, 0), coalesce(s.orders, 0), coalesce(s.customers, 0), coalesce(s.units, 0),
    case when coalesce(s.orders, 0) > 0 then round(s.revenue / s.orders, 2) end,
    coalesce(nc.n, 0), coalesce(x.cancelled, 0), coalesce(x.discount, 0), coalesce(x.bad_debt, 0), coalesce(x.fees, 0)
  from (select distinct invoice_date as day from core.invoice_lines where invoice_date between d1 and d2) d
  left join (select invoice_date as day, sum(line_amount) revenue, count(distinct invoice) orders, count(distinct customer_id) customers, sum(quantity) units
             from core.invoice_lines where line_type = 'product' and invoice_type = 'sale' and invoice_date between d1 and d2 group by 1) s using (day)
  left join (select first_seen as day, count(*) n from core.customers where first_seen between d1 and d2 group by 1) nc using (day)
  left join (select invoice_date as day,
               -sum(line_amount) filter (where invoice_type = 'cancellation' and line_type = 'product') cancelled,
               -sum(line_amount) filter (where line_type = 'discount') discount,
               -sum(line_amount) filter (where line_type = 'bad_debt') bad_debt,
               sum(line_amount) filter (where line_type in ('postage','carriage','bank_charges','marketplace_fee') and invoice_type = 'sale') fees
             from core.invoice_lines where invoice_date between d1 and d2 group by 1) x using (day);
  get diagnostics n = row_count;
  return n;
end $fn$;
