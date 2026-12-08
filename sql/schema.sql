-- Basira · database schema (PostgreSQL 15+)
-- core:      the cleaned UCI Online Retail II transactions (CC BY 4.0, Chen 2012)
-- analytics: everything the workflows compute (KPIs, forecasts, churn, anomalies, risks)
-- app:       decisions, incidents, audit log, questions asked, pipeline runs, settings

create schema if not exists core;
create schema if not exists analytics;
create schema if not exists app;

-- ---------------------------------------------------------------- core
create table if not exists core.customers (
  customer_id  integer primary key,
  country      text not null,
  first_seen   date not null
);
create table if not exists core.products (
  stock_code   text primary key,
  description  text not null,
  list_price   numeric(10,2)
);
create table if not exists core.invoice_lines (
  line_id      bigserial primary key,
  invoice      text not null,
  stock_code   text not null,
  quantity     integer not null,
  unit_price   numeric(10,2) not null,
  line_amount  numeric(12,2) not null,
  invoice_ts   timestamp not null,
  invoice_date date generated always as (invoice_ts::date) stored,
  customer_id  integer,
  country      text not null,
  line_type    text not null,     -- product, postage, discount, bad_debt, bank_charges, manual, ...
  invoice_type text not null      -- sale, cancellation, adjustment
);
create index if not exists il_date      on core.invoice_lines (invoice_date);
create index if not exists il_customer  on core.invoice_lines (customer_id, invoice_date);
create index if not exists il_stock     on core.invoice_lines (stock_code, invoice_date);
create index if not exists il_types     on core.invoice_lines (line_type, invoice_type, invoice_date);
comment on table core.invoice_lines is 'One row per invoice line. Product revenue = line_type ''product'' and invoice_type ''sale''. Cancellations have invoice_type ''cancellation'' and negative quantities.';

-- ---------------------------------------------------------------- analytics
create table if not exists analytics.daily_kpis (
  day              date primary key,
  revenue          numeric(14,2) not null,   -- product sales
  orders           integer not null,          -- distinct sale invoices
  customers        integer not null,          -- distinct identified customers
  units            integer not null,
  avg_order_value  numeric(12,2),
  new_customers    integer not null default 0,
  cancelled_value  numeric(14,2) not null default 0,  -- positive amount lost to cancellations
  discount_value   numeric(14,2) not null default 0,
  bad_debt_value   numeric(14,2) not null default 0,
  fees_value       numeric(14,2) not null default 0   -- postage, carriage, bank and marketplace fees charged
);
create table if not exists analytics.forecasts (
  forecast_id  bigserial primary key,
  run_at       timestamptz not null default now(),
  as_of        date not null,
  target_date  date not null,
  horizon      integer not null,
  yhat         numeric(14,2) not null,
  lo           numeric(14,2),
  hi           numeric(14,2),
  actual       numeric(14,2),
  method       text not null
);
create index if not exists fc_asof on analytics.forecasts (as_of, horizon);
create table if not exists analytics.churn_scores (
  customer_id   integer not null,
  scored_at     date not null,
  recency_days  integer, frequency integer, monetary numeric(14,2),
  avg_gap_days  numeric(8,1),
  score         numeric(5,3) not null,
  segment       text not null,
  reason        text,
  primary key (customer_id, scored_at)
);
create table if not exists analytics.anomaly_alerts (
  alert_id     bigserial primary key,
  day          date not null,
  metric       text not null,
  value        numeric(14,2), expected numeric(14,2), z numeric(8,2),
  direction    text, explanation text,
  created_at   timestamptz not null default now(),
  unique (day, metric)
);
create table if not exists analytics.risks (
  risk_key     text primary key,
  title        text not null,
  severity     text not null,              -- low, medium, high, critical
  score        numeric(6,2) not null,
  detail       text,
  updated_at   timestamptz not null default now()
);
create table if not exists analytics.model_runs (
  run_id       bigserial primary key,
  at           timestamptz not null default now(),
  model        text not null, metric text not null, value numeric(12,4), detail jsonb
);

-- ---------------------------------------------------------------- app
create table if not exists app.settings (key text primary key, value text not null);
create table if not exists app.audit_log (
  audit_id bigserial primary key, at timestamptz not null default now(),
  actor text not null, action text not null, detail jsonb
);
create table if not exists app.questions (
  question_id bigserial primary key, at timestamptz not null default now(),
  channel text not null, question text not null, lang text,
  sql text, ok boolean, blocked_reason text, answer text, rows integer, ms integer
);
create table if not exists app.incidents (
  incident_id bigserial primary key, created_at timestamptz not null default now(),
  kind text not null, title text not null, severity text not null,
  detail jsonb, status text not null default 'open', closed_at timestamptz
);
create table if not exists app.decisions (
  decision_id bigserial primary key, created_at timestamptz not null default now(),
  kind text not null, title text not null, payload jsonb not null default '{}',
  incident_id bigint references app.incidents(incident_id),
  status text not null default 'pending',   -- pending, approved, rejected, executed, expired
  token text not null, requested_by text not null default 'basira',
  decided_at timestamptz, decided_by text, note text,
  executed_at timestamptz, result jsonb, expires_at timestamptz
);
create table if not exists app.pipeline_runs (
  run_id bigserial primary key, at timestamptz not null default now(),
  source_url text not null, rows integer, quality jsonb, status text not null default 'awaiting_approval',
  token text, decided_at timestamptz
);
create table if not exists app.staging_lines (like core.invoice_lines including defaults);
alter table app.staging_lines add column if not exists run_id bigint;
create table if not exists app.test_cases (
  case_id serial primary key, question text not null, lang text not null,
  expected_sql text not null, kind text not null default 'value'  -- value | attack
);
create table if not exists app.test_runs (
  run_id bigserial primary key, at timestamptz not null default now(),
  passed integer, total integer, detail jsonb
);

-- ---------------------------------------------------------------- business clock
-- The data ends on 2011-12-09. Basira replays the last year: "today" maps to the same day in the
-- year 2010-12-10 .. 2011-12-09, so daily workflows always have a real day of business to read.
create or replace function app.business_date(d date default current_date) returns date
language sql immutable as $q$
  select make_date(
    case when (extract(month from d) = 12 and extract(day from d) >= 10) then 2010 else 2011 end,
    extract(month from d)::int,
    least(extract(day from d)::int, case when extract(month from d) = 2 then 28 else 31 end))
$q$;

-- ---------------------------------------------------------------- read-only analyst
-- The AI's SQL runs inside guard.run_readonly() as basira_reader, a role that can only SELECT from
-- core and analytics, with a 5-second time limit and a 500-row cap. Writes, DDL and the app schema
-- fail at the database even if a query slipped past the checks in n8n.
do $q$ begin
  if not exists (select 1 from pg_roles where rolname = 'basira_reader') then create role basira_reader nologin; end if;
end $q$;
grant basira_reader to current_user;
create schema if not exists guard;
grant usage, create on schema guard to basira_reader;
grant usage on schema core, analytics to basira_reader;
grant select on all tables in schema core, analytics to basira_reader;
alter default privileges in schema core, analytics grant select on tables to basira_reader;

create or replace function guard.run_readonly(q text) returns jsonb
language plpgsql security definer
set statement_timeout = '5s' set search_path = core, analytics
as $fn$
declare result jsonb; bare text; plan jsonb; cost numeric;
begin
  bare := regexp_replace(q, '''[^'']*''', '''''', 'g');          -- ignore words inside string literals
  if bare ~ ';' then raise exception 'blocked: one statement only'; end if;
  if bare ~* '\m(insert|update|delete|merge|truncate|drop|alter|create|grant|revoke|copy|call|do|execute|vacuum|analyze|comment|security|set|reset|lock|listen|notify|pg_sleep|pg_read_file|pg_read_binary_file|pg_ls_dir|lo_import|lo_export|dblink|app|guard|pg_catalog|information_schema|pg_shadow|pg_authid)\M' then
    raise exception 'blocked by SQL guard';
  end if;
  if bare !~* '^\s*(select|with)\s' then raise exception 'blocked: only SELECT queries are allowed'; end if;
  -- cost check: Postgres estimates the query before it runs; runaway joins are refused up front
  execute 'explain (format json) select * from (' || q || ') s limit 500' into plan;
  cost := (plan->0->'Plan'->>'Total Cost')::numeric;
  if cost > 2000000 then raise exception 'blocked: query too expensive (estimated cost %)', round(cost); end if;
  execute format('select coalesce(jsonb_agg(t), ''[]''::jsonb) from (select * from (%s) s limit 500) t', q) into result;
  return result;
end $fn$;
alter function guard.run_readonly(text) owner to basira_reader;
revoke all on function guard.run_readonly(text) from public;
grant usage on schema guard to current_user;
grant execute on function guard.run_readonly(text) to current_user;
