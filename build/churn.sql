with d as (select app.business_date() as today),
c as (select l.customer_id, max(l.invoice_date) last_buy, min(l.invoice_date) first_buy,
        count(distinct l.invoice) filter (where l.invoice_date > d.today - 365) freq,
        count(distinct l.invoice) all_orders,
        coalesce(sum(l.line_amount) filter (where l.invoice_date > d.today - 365), 0) monetary
      from core.invoice_lines l, d where l.customer_id is not null and l.line_type = 'product' and l.invoice_type = 'sale' and l.invoice_date <= d.today
        and l.invoice_date > d.today - 730 group by 1),
s as (select c.*, d.today - c.last_buy as recency, case when all_orders > 1 then (c.last_buy - c.first_buy)::numeric / (all_orders - 1) end as gap from c, d),
sc as (select s.*, round((1 - exp(-recency / greatest(coalesce(gap, 90) * 1.5, 21)))::numeric, 3) as score from s),
q as (select percentile_cont(0.75) within group (order by monetary) p75 from sc where monetary > 0),
seg as (select sc.*, case when sc.first_buy > (select today from d) - 60 then 'new'
      when sc.recency > 365 or sc.score >= 0.85 then 'lost'
      when sc.score >= 0.55 then 'at_risk'
      when sc.monetary >= q.p75 and sc.score < 0.35 then 'champion' else 'loyal' end as segment from sc, q),
ins as (insert into analytics.churn_scores (customer_id, scored_at, recency_days, frequency, monetary, avg_gap_days, score, segment, reason)
  select customer_id, (select today from d), recency, freq, monetary, round(gap, 1), score, segment,
    format('Last order %s days ago; usually orders every %s days; %s orders worth £%s in the last year', recency, coalesce(round(gap)::text, 'n/a'), freq, round(monetary))
  from seg on conflict (customer_id, scored_at) do update set score = excluded.score, segment = excluded.segment, reason = excluded.reason, recency_days = excluded.recency_days,
    frequency = excluded.frequency, monetary = excluded.monetary, avg_gap_days = excluded.avg_gap_days returning segment, monetary, score, customer_id, recency_days, reason)
select (select today from d)::text as scored_at,
  (select json_object_agg(segment, n) from (select segment, count(*) n from ins group by 1) x) as segments,
  (select round(sum(monetary)) from ins where segment = 'at_risk') as value_at_risk,
  (select json_agg(t) from (select customer_id, round(monetary) monetary, score, recency_days, reason from ins where segment = 'at_risk' order by monetary desc limit 10) t) as top_at_risk
