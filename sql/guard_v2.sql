-- Guard v2: returns json so result columns keep the order the query asked for.
drop function if exists guard.run_readonly(text);
create or replace function guard.run_readonly(q text) returns json
language plpgsql security definer
set statement_timeout = '5s' set search_path = core, analytics
as $fn$
declare result json; bare text; plan jsonb; cost numeric;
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
  execute format('select coalesce(json_agg(t), ''[]''::json) from (select * from (%s) s limit 500) t', q) into result;
  return result;
end $fn$;
alter function guard.run_readonly(text) owner to basira_reader;
revoke all on function guard.run_readonly(text) from public;
grant usage on schema guard to current_user;
grant execute on function guard.run_readonly(text) to current_user;
