with d as (select app.business_date() as today),
r90 as (select l.* from core.invoice_lines l, d where l.invoice_date > d.today - 90 and l.invoice_date <= d.today and l.line_type = 'product' and l.invoice_type = 'sale'),
tot as (select sum(line_amount) v from r90),
cust as (select sum(v) / (select v from tot) s from (select customer_id, sum(line_amount) v from r90 where customer_id is not null group by 1 order by 2 desc limit 10) x),
prod as (select sum(v) / (select v from tot) s from (select stock_code, sum(line_amount) v from r90 group by 1 order by 2 desc limit 10) x),
uk as (select sum(line_amount) filter (where country = 'United Kingdom') / sum(line_amount) s from r90),
k28 as (select sum(revenue) filter (where day > d.today - 28) cur, sum(revenue) filter (where day between d.today - 364 - 27 and d.today - 364) ly,
  sum(cancelled_value) filter (where day > d.today - 28) / nullif(sum(revenue) filter (where day > d.today - 28), 0) canc_now,
  sum(cancelled_value) filter (where day between d.today - 56 and d.today - 28) / nullif(sum(revenue) filter (where day between d.today - 56 and d.today - 28), 0) canc_before
  from analytics.daily_kpis k, d where k.day <= d.today),
fc as (select sum(yhat) f from analytics.forecasts where as_of = (select max(as_of) from analytics.forecasts) and horizon <= 14),
fc_ly as (select sum(revenue) v from analytics.daily_kpis k, d where k.day between d.today - 364 and d.today - 364 + 13),
churn as (select sum(monetary) filter (where segment = 'at_risk') v, sum(monetary) t from analytics.churn_scores where scored_at = (select max(scored_at) from analytics.churn_scores)),
inc as (select count(*) n from app.incidents where status = 'open'),
raw as (
  select 'customer_concentration' k, 'Top 10 customers share of revenue' t, (select s from cust) v, 0.25 med, 0.40 hi, 'share of last 90 days' u union all
  select 'product_concentration', 'Top 10 products share of revenue', (select s from prod), 0.15, 0.25, 'share of last 90 days' union all
  select 'home_market_dependence', 'United Kingdom share of revenue', (select s from uk), 0.85, 0.92, 'share of last 90 days' union all
  select 'revenue_trend', 'Revenue drop vs same 4 weeks last year', (select greatest(0, 1 - cur / nullif(ly, 0)) from k28), 0.05, 0.15, 'drop vs last year' union all
  select 'cancellation_rate', 'Cancellations rising', (select greatest(0, canc_now - coalesce(canc_before, 0)) from k28), 0.01, 0.03, 'rise in cancelled share' union all
  select 'forecast_shortfall', 'Next 2 weeks below last year', (select greatest(0, 1 - (select f from fc) / nullif((select v from fc_ly), 0))), 0.05, 0.15, 'forecast gap' union all
  select 'churn_value_at_risk', 'Revenue from customers at risk', (select v / nullif(t, 0) from churn), 0.10, 0.20, 'share of yearly spend' union all
  select 'open_incidents', 'Open incidents', (select n from inc)::numeric, 3, 8, 'count'),
scored as (select k, t, coalesce(v, 0) v, u, case when coalesce(v, 0) >= hi then 'high' when coalesce(v, 0) >= med then 'medium' else 'low' end sev,
  round(least(100, coalesce(v, 0) / nullif(hi, 0) * 75)::numeric, 1) score from raw)
select k as risk_key, t as title, sev as severity, score, v as value, u as unit from scored
