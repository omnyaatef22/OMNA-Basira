from wf import *

PAGE = r"""const esc = s => String(s ?? '').replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
const page = (title, body) => `<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Basira · ${esc(title)}</title>
<style>body{margin:0;background:#f4efe3;font:15px/1.55 "Segoe UI",Arial,sans-serif;color:#1d2433}main{max-width:720px;margin:32px auto;background:#fff;border-radius:14px;overflow:hidden;box-shadow:0 8px 30px #0f2a2e22}
header{background:#0f2a2e;color:#f4efe3;padding:22px 26px}header small{color:#e7b65b;letter-spacing:2px}h1{margin:6px 0 0;font-size:22px}section{padding:22px 26px}
table{border-collapse:collapse;width:100%;font-size:13px}th{text-align:left;border-bottom:2px solid #0f2a2e;padding:6px}td{border-bottom:1px solid #eee;padding:6px}
.b{display:inline-block;border:0;border-radius:8px;padding:11px 18px;font-size:15px;cursor:pointer;margin-right:8px}.ok{background:#0f2a2e;color:#f4efe3}.no{background:#efe7d6;color:#7a2e1d}
.tag{display:inline-block;padding:2px 10px;border-radius:20px;background:#efe7d6;font-size:12px}</style></head><body><main><header><small>BASIRA · بصيرة</small><h1>${esc(title)}</h1></header><section>${body}</section></main></body></html>`;
"""

def build():
    W = {}
    # ------------------------------------------------------------ 16 approvals
    w = WF("Basira 16 · Approvals & Execution"); W["16"] = w
    webhook(w, "Decision Link", "GET", "basira-decision", (0, 0), cors=False)
    code(w, "Read Token", "const t = String($json.query?.token || '').replace(/[^a-f0-9]/g, '').slice(0, 32);\nreturn [{ json: { token: t } }];", (220, 0))
    pg(w, "Find Decision", "=select decision_id, kind, title, payload, status, created_at::text, expires_at::text, (expires_at < now()) as expired, result, note from app.decisions where token = '{{ $json.token }}' and length('{{ $json.token }}') = 32", (440, 0))
    code(w, "Decision Page", PAGE + r"""
const d = $json, token = $('Read Token').first().json.token, money = v => '£' + Math.round(Number(v) || 0).toLocaleString('en-GB');
if (!d.decision_id) return [{ json: { html: page('Link not found', '<p>This decision link is not valid.</p>') } }];
const P = d.payload || {};
let detail = '';
if (d.kind === 'price_change') detail = '<table><tr><th>Product</th><th>Now</th><th>Proposed</th><th>Gain / quarter</th></tr>' + (P.items || []).map(r => `<tr><td>${esc(r.item)}</td><td>£${Number(r.list_price).toFixed(2)}</td><td>£${Number(r.new_price).toFixed(2)}</td><td>${money(r.quarterly_gain)}</td></tr>`).join('') + '</table>';
if (d.kind === 'recovery_campaign') detail = `<p>Budget ${money(P.budget)} · expected to win back ${money(P.expected_value)}</p><table><tr><th>Customer</th><th>Action</th><th>Cost</th><th>Expected</th></tr>` + (P.customers || []).slice(0, 40).map(c => `<tr><td>${c.customer_id}</td><td>${esc(c.action)}</td><td>${money(c.cost)}</td><td>${money(c.expected)}</td></tr>`).join('') + '</table>';
if (d.kind === 'pipeline_load') { const q = P.quality || {}; detail = `<p>${q.good} of ${q.total} lines passed (quality ${q.score}%), dated ${esc(q.first)} to ${esc(q.last)}. ${q.new_products} new products, ${q.new_customers} new customers.</p><table><tr><th>Check</th><th>Lines rejected</th></tr>` + Object.entries(q.issues || {}).map(([k, v]) => `<tr><td>${esc(k)}</td><td>${v}</td></tr>`).join('') + '</table>'; }
if (d.kind === 'retrain') detail = `<p>${esc(P.reason || 'Refit the forecast model.')}</p>`;
const open = d.status === 'pending' && !d.expired;
const buttons = open ? `<form method="post" style="margin-top:20px"><input type="hidden" name="token" value="${token}">
  <button class="b ok" name="action" value="approve">Approve and run</button><button class="b no" name="action" value="reject">Reject</button></form>`
  : `<p class="tag">${d.expired && d.status === 'pending' ? 'expired' : esc(d.status)}</p>` + (d.result ? `<pre style="white-space:pre-wrap;font-size:12px">${esc(JSON.stringify(d.result, null, 1))}</pre>` : '');
return [{ json: { html: page(d.title, `<p class="tag">${esc(d.kind.replace('_', ' '))}</p> <small>created ${esc(d.created_at.slice(0, 16))}</small>${detail}${buttons}`) } }];
""", (660, 0))
    respond_html(w, "Show Decision", (880, 0))
    webhook(w, "Decision Answer", "POST", "basira-decision", (0, 300), cors=False)
    code(w, "Read Answer", r"""
const b = $json.body || {}, t = String(b.token || '').replace(/[^a-f0-9]/g, '').slice(0, 32), a = b.action === 'approve' ? 'approved' : 'rejected';
return [{ json: { token: t, status: a } }];
""", (220, 300))
    pg(w, "Record Answer", "=update app.decisions set status = '{{ $json.status }}', decided_at = now(), decided_by = 'owner (email link)' where token = '{{ $json.token }}' and length('{{ $json.token }}') = 32 and status = 'pending' and expires_at > now() returning decision_id, kind, title, status, payload", (440, 300))
    iff(w, "Approved?", "={{ $json.status === 'approved' }}", (660, 300))
    code(w, "Build Action", r"""
// What approval actually does, per kind of decision.
const d = $json, id = Number(d.decision_id);
let sql = 'select 1 as ok', after = 'select 1 as ok';
if (d.kind === 'price_change') sql = `with x as (select * from jsonb_to_recordset((select payload->'items' from app.decisions where decision_id = ${id})) as r(stock_code text, new_price numeric)),
u as (update core.products p set list_price = x.new_price from x where p.stock_code = x.stock_code returning p.stock_code) select count(*) as prices_updated from u`;
if (d.kind === 'pipeline_load') { const run = Number(d.payload?.run_id);
  sql = `with p as (insert into core.products (stock_code, description, list_price) select distinct on (stock_code) stock_code, 'NEW ITEM ' || stock_code, unit_price from app.staging_lines where run_id = ${run} and line_type = 'product' order by stock_code on conflict do nothing returning 1),
c as (insert into core.customers (customer_id, country, first_seen) select distinct on (customer_id) customer_id, country, invoice_date from app.staging_lines where run_id = ${run} and customer_id is not null order by customer_id, invoice_date on conflict do nothing returning 1),
l as (insert into core.invoice_lines (invoice, stock_code, quantity, unit_price, line_amount, invoice_ts, customer_id, country, line_type, invoice_type)
  select invoice, stock_code, quantity, unit_price, line_amount, invoice_ts, customer_id, country, line_type, invoice_type from app.staging_lines where run_id = ${run} returning 1),
u as (update app.pipeline_runs set status = 'loaded', decided_at = now() where run_id = ${run} returning 1)
select (select count(*) from l) as lines_loaded, (select count(*) from p) as new_products, (select count(*) from c) as new_customers`;
  after = `select analytics.refresh_daily_kpis(min(invoice_date), max(invoice_date)) as kpi_days_rebuilt from app.staging_lines where run_id = ${run}`; }
if (d.kind === 'recovery_campaign') sql = `select jsonb_array_length(payload->'customers') as customers_in_campaign, (payload->>'budget')::numeric as budget from app.decisions where decision_id = ${id}`;
return [{ json: { ...d, sql, after, forecast: ['pipeline_load', 'retrain'].includes(d.kind) } }];
""", (880, 200))
    pg(w, "Run Action", "={{ $json.sql }}", (1100, 200), onError="continueRegularOutput")
    pg(w, "After Action", "={{ $('Build Action').first().json.after }}", (1320, 200), onError="continueRegularOutput")
    iff(w, "Refit Forecast?", "={{ $('Build Action').first().json.forecast }}", (1540, 200))
    call(w, "Refit Forecast", "11", {"mode": "after_decision"}, (1760, 100))
    code(w, "Execution Result", LIT + r"""
const d = $('Build Action').first().json, run = $('Run Action').first().json, after = $('After Action').first().json;
const failed = !!(run.error || after.error);
const result = { ...run, ...after, ...(failed ? { error: String(run.error?.message || run.error || after.error?.message || after.error) } : {}) };
delete result.ok;
return [{ json: { failed, result, sql: `with u as (update app.decisions set status = ${lit(failed ? 'failed' : 'executed')}, executed_at = now(), result = ${jlit(result)} where decision_id = ${Number(d.decision_id)} returning decision_id)
insert into app.audit_log (actor, action, detail) select 'owner', ${lit(failed ? 'decision_failed' : 'decision_executed')}, jsonb_build_object('decision_id', decision_id, 'kind', ${lit(d.kind)}) from u` } }];
""", (1980, 200))
    pg(w, "Save Execution", "={{ $json.sql }}", (2200, 200))
    code(w, "Done Page", PAGE + r"""
const r = $('Execution Result').first().json, d = $('Build Action').first().json;
const body = r.failed ? `<p>The decision was approved, but running it failed:</p><pre>${esc(r.result.error)}</pre>` : `<p>Approved and done.</p><table>${Object.entries(r.result).map(([k, v]) => `<tr><td>${esc(k.replace(/_/g, ' '))}</td><td>${esc(v)}</td></tr>`).join('')}</table><p>Basira will measure the outcome in two weeks.</p>`;
return [{ json: { html: page(d.title, body) } }];
""", (2420, 200))
    respond_html(w, "Show Done", (2640, 200))
    code(w, "Not Approved Page", PAGE + r"""
const d = $json;
if (!d.decision_id) return [{ json: { html: page('Nothing changed', '<p>This decision was already answered, has expired, or the link is not valid.</p>') } }];
return [{ json: { html: page(d.title, '<p>Rejected. Nothing was changed.</p>'), audit: true } }];
""", (880, 420))
    pg(w, "Log Rejection", "=insert into app.audit_log (actor, action, detail) select 'owner', 'decision_rejected', jsonb_build_object('decision_id', {{ Number($('Record Answer').first().json.decision_id) || 0 }}) where {{ Number($('Record Answer').first().json.decision_id) || 0 }} > 0", (1100, 420), onError="continueRegularOutput")
    code(w, "Rejection Out", "return [$('Not Approved Page').first()];", (1320, 420))
    respond_html(w, "Show Not Approved", (1540, 420))
    schedule(w, "Every Hour", (0, 620), field="hours", hoursInterval=1)
    pg(w, "Expire Old Decisions", "with e as (update app.decisions set status = 'expired' where status = 'pending' and expires_at < now() returning decision_id, kind) insert into app.audit_log (actor, action, detail) select 'basira', 'decision_expired', jsonb_build_object('decision_id', decision_id, 'kind', kind) from e", (220, 620))
    w.chain("Decision Link", "Read Token", "Find Decision", "Decision Page", "Show Decision")
    w.chain("Decision Answer", "Read Answer", "Record Answer", "Approved?"); w.link("Approved?", "Build Action", 0); w.link("Approved?", "Not Approved Page", 1)
    w.chain("Build Action", "Run Action", "After Action", "Refit Forecast?"); w.link("Refit Forecast?", "Refit Forecast", 0); w.link("Refit Forecast?", "Execution Result", 1); w.link("Refit Forecast", "Execution Result")
    w.chain("Execution Result", "Save Execution", "Done Page", "Show Done")
    w.chain("Not Approved Page", "Log Rejection", "Rejection Out", "Show Not Approved")
    w.chain("Every Hour", "Expire Old Decisions")

    # ------------------------------------------------------------ 17 recovery optimizer
    w = WF("Basira 17 · Customer Recovery Optimizer"); W["17"] = w
    schedule(w, "Every Monday 09:30", (0, 0), field="weeks", triggerAtDay=[1], triggerAtHour=9, triggerAtMinute=30)
    pg(w, "At-Risk Customers", """select c.customer_id, c.monetary, c.score, c.frequency, c.recency_days, c.reason, cu.country, app.setting('recovery_budget', '2000')::numeric as budget,
  round(c.monetary / greatest(c.frequency, 1), 2) as avg_order
from analytics.churn_scores c join core.customers cu using (customer_id)
where c.scored_at = (select max(scored_at) from analytics.churn_scores) and c.segment = 'at_risk' and c.monetary >= 200
  and not exists (select 1 from app.decisions d where d.kind = 'recovery_campaign' and d.status in ('pending', 'approved', 'executed') and d.created_at > now() - interval '28 days'
                  and d.payload->'customers' @> jsonb_build_array(jsonb_build_object('customer_id', c.customer_id)))
order by c.monetary desc limit 400""", (220, 0))
    code(w, "Choose Actions", NUM + LIT + r"""
// For each customer pick the action with the best expected return, then fill the budget by return per pound.
// Win-back rates are planning assumptions; the closed loop (workflow 18) measures what really happened.
const C = $input.all().map(i => i.json).filter(c => c.customer_id); if (!C.length) return [];
const budget = num(C[0].budget, 2000);
const ACTIONS = [{ action: 'personal call', cost: () => 12, lift: 0.22 }, { action: '10% voucher', cost: c => num(c.avg_order) * 0.10 * 0.6, lift: 0.15 }, { action: 'email reminder', cost: () => 0.5, lift: 0.05 }];
const plans = C.map(c => { const quarter = num(c.monetary) / 4;
  const opts = ACTIONS.map(a => { const cost = Math.max(0.5, a.cost(c)); const expected = quarter * a.lift * num(c.score); return { ...a, cost, expected, roi: (expected - cost) / cost }; }).filter(o => o.expected > o.cost);
  opts.sort((a, b) => (b.expected - b.cost) - (a.expected - a.cost)); return opts[0] ? { customer_id: c.customer_id, country: c.country, spend_12m: Math.round(num(c.monetary)), risk: num(c.score),
    action: opts[0].action, cost: Math.round(opts[0].cost * 100) / 100, expected: Math.round(opts[0].expected), roi: opts[0].roi } : null; }).filter(Boolean);
plans.sort((a, b) => b.roi - a.roi);
const chosen = []; let spent = 0;
for (const p of plans) { if (spent + p.cost > budget) continue; chosen.push(p); spent += p.cost; }
if (!chosen.length) return [];
const expected = chosen.reduce((a, p) => a + p.expected, 0);
const payload = { budget, spent: Math.round(spent), expected_value: Math.round(expected), customers: chosen.map(({ roi, ...p }) => p) };
const title = `Win-back campaign: ${chosen.length} customers, ${gbp(spent)} for about ${gbp(expected)}`;
return [{ json: { payload, title, sql: `insert into app.decisions (kind, title, payload, token, expires_at) values ('recovery_campaign', ${lit(title)}, ${jlit(payload)}, md5(random()::text || clock_timestamp()::text), now() + interval '72 hours') returning decision_id, token` } }];
""", (440, 0))
    pg(w, "Save Campaign", "={{ $json.sql }}", (660, 0))
    settings(w, "Settings", (880, 0))
    code(w, "Campaign Message", S() + NUM + MAIL + r"""
const x = $('Choose Actions').first().json, d = $('Save Campaign').first().json, link = `${S.webhook_base}/basira-decision?token=${d.token}`, P = x.payload;
const counts = P.customers.reduce((a, c) => (a[c.action] = (a[c.action] || 0) + 1, a), {});
const html = mail('Win-back campaign waiting for approval', `<p>${esc(x.title)}.</p><p>${Object.entries(counts).map(([k, v]) => `${v} × ${esc(k)}`).join(' · ')}</p>`
  + table(['Customer', 'Country', 'Spent (12 mo)', 'Risk', 'Action', 'Cost', 'Expected'], P.customers.slice(0, 25).map(c => [c.customer_id, c.country, gbp(c.spend_12m), Math.round(c.risk * 100) + '%', c.action, '£' + c.cost, gbp(c.expected)]))
  + `<p><a href="${link}" style="background:#0f2a2e;color:#f4efe3;padding:10px 16px;border-radius:6px;text-decoration:none">Review and decide</a></p>`);
return [{ json: { email: S.owner_email, chat: S.telegram_chat_id, subject: 'Basira · approve a win-back campaign?', html, tg: `<b>Basira recovery</b>\n${esc(x.title)}\nDecide: ${link}` } }];
""", (1100, 0))
    notify(w, "Campaign", 1320, 0, "Campaign Message")
    w.chain("Every Monday 09:30", "At-Risk Customers", "Choose Actions", "Save Campaign", "Settings", "Campaign Message")

    # ------------------------------------------------------------ 18 closed loop
    w = WF("Basira 18 · Closed Loop (did the decision work?)"); W["18"] = w
    schedule(w, "Every Day 10:10", (0, 0), field="days", triggerAtHour=10, triggerAtMinute=10)
    pg(w, "Decisions to Measure", """select decision_id, kind, title, payload, app.business_date(executed_at::date)::text as on_day
from analytics_executed_decisions_placeholder""".replace("analytics_executed_decisions_placeholder",
        "app.decisions where status = 'executed' and executed_at < now() - interval '14 days' and coalesce(result->>'measured_at', '') = '' and kind in ('price_change', 'recovery_campaign', 'pipeline_load') order by executed_at limit 20"), (220, 0))
    code(w, "Measurement Queries", r"""
// One query per decision. The business clock replays history, so these numbers test whether Basira picked the right products and customers.
return $input.all().map(i => i.json).filter(d => d.decision_id).map(d => { const id = Number(d.decision_id), day = String(d.on_day).replace(/[^0-9-]/g, '');
  let m = `select jsonb_build_object('note', 'nothing to measure') as m`;
  if (d.kind === 'price_change') m = `select jsonb_build_object('revenue_before', round(sum(line_amount) filter (where invoice_date > '${day}'::date - 14 and invoice_date <= '${day}'::date)),
    'revenue_after', round(sum(line_amount) filter (where invoice_date > '${day}'::date and invoice_date <= '${day}'::date + 14)),
    'units_before', sum(quantity) filter (where invoice_date > '${day}'::date - 14 and invoice_date <= '${day}'::date), 'units_after', sum(quantity) filter (where invoice_date > '${day}'::date and invoice_date <= '${day}'::date + 14)) as m
    from core.invoice_lines where line_type = 'product' and invoice_type = 'sale' and stock_code in (select x->>'stock_code' from app.decisions, jsonb_array_elements(payload->'items') x where decision_id = ${id})`;
  if (d.kind === 'recovery_campaign') m = `select jsonb_build_object('customers', count(*), 'came_back', count(*) filter (where back), 'win_back_rate', round(avg(back::int)::numeric, 3), 'revenue_after', round(coalesce(sum(spent), 0))) as m
    from (select (x->>'customer_id')::int as customer_id, exists (select 1 from core.invoice_lines l where l.customer_id = (x->>'customer_id')::int and l.invoice_type = 'sale' and l.invoice_date > '${day}'::date and l.invoice_date <= '${day}'::date + 30) as back,
      (select sum(line_amount) from core.invoice_lines l where l.customer_id = (x->>'customer_id')::int and l.invoice_type = 'sale' and l.line_type = 'product' and l.invoice_date > '${day}'::date and l.invoice_date <= '${day}'::date + 30) as spent
      from app.decisions, jsonb_array_elements(payload->'customers') x where decision_id = ${id}) t`;
  if (d.kind === 'pipeline_load') m = `select jsonb_build_object('staged', (select count(*) from app.staging_lines where run_id = (select (payload->>'run_id')::bigint from app.decisions where decision_id = ${id})),
    'in_main_tables', (select count(*) from core.invoice_lines l join app.staging_lines s on s.invoice = l.invoice and s.stock_code = l.stock_code and s.invoice_ts = l.invoice_ts and s.quantity = l.quantity
      where s.run_id = (select (payload->>'run_id')::bigint from app.decisions where decision_id = ${id}))) as m`;
  return { json: { decision_id: id, kind: d.kind, title: d.title, sql: `with m as (${m}) update app.decisions set result = coalesce(result, '{}'::jsonb) || jsonb_build_object('measured_at', now(), 'outcome', (select m from m))
    where decision_id = ${id} returning decision_id, kind, title, result->'outcome' as outcome` } }; });
""", (440, 0))
    pg(w, "Measure Outcome", "={{ $json.sql }}", (660, 0), onError="continueRegularOutput")
    code(w, "Outcome Summary", LIT + NUM + r"""
const rows = $input.all().map(i => i.json).filter(r => r.decision_id);
if (!rows.length) return [];
const line = r => { const o = r.outcome || {};
  if (r.kind === 'price_change') return `${r.title}: units ${o.units_before} → ${o.units_after}, revenue ${gbp(o.revenue_before)} → ${gbp(o.revenue_after)}`;
  if (r.kind === 'recovery_campaign') return `${r.title}: ${o.came_back} of ${o.customers} customers came back (${Math.round(num(o.win_back_rate) * 100)}%), ${gbp(o.revenue_after)} spent`;
  return `${r.title}: ${o.in_main_tables} of ${o.staged} staged lines are in the main tables`; };
const rec = rows.filter(r => r.kind === 'recovery_campaign').map(r => num(r.outcome?.win_back_rate));
const sql = rec.length ? `insert into analytics.model_runs (model, metric, value, detail) values ('recovery', 'win_back_rate', ${rec.reduce((a, b) => a + b, 0) / rec.length}, ${jlit({ decisions: rec.length })})` : 'select 1';
return [{ json: { lines: rows.map(line), sql } }];
""", (880, 0))
    pg(w, "Learn From Outcomes", "={{ $json.sql }}", (1100, 0))
    settings(w, "Settings", (1320, 0))
    code(w, "Outcome Message", S() + MAIL + r"""
const x = $('Outcome Summary').first().json;
return [{ json: { email: S.owner_email, chat: S.telegram_chat_id, subject: `Basira · ${x.lines.length} decision outcome(s) measured`,
  html: mail('What happened after your decisions', '<ul>' + x.lines.map(l => `<li>${esc(l)}</li>`).join('') + '</ul>'), tg: '<b>Basira closed loop</b>\n' + x.lines.map(l => '• ' + esc(l)).join('\n') } }];
""", (1540, 0))
    notify(w, "Outcome", 1760, 0, "Outcome Message")
    w.chain("Every Day 10:10", "Decisions to Measure", "Measurement Queries", "Measure Outcome", "Outcome Summary", "Learn From Outcomes", "Settings", "Outcome Message")

    # ------------------------------------------------------------ 19 self-healing
    w = WF("Basira 19 · Self-Healing Monitor", error_wf=False); W["19"] = w
    w.add("When a Basira Workflow Fails", "n8n-nodes-base.errorTrigger", 1, {}, (0, 0))
    code(w, "Read Failure", LIT + r"""
const e = $json.execution || {}, wf = $json.workflow || {}, msg = String(e.error?.message || 'Unknown error').slice(0, 600);
const transient = /timeout|timed out|ECONNRESET|ETIMEDOUT|429|quota|rate|503|502|socket|terminat/i.test(msg);
const detail = { workflow: wf.name || '', node: e.lastNodeExecuted || '', message: msg, execution_id: e.id || '', transient };
return [{ json: { ...detail, sql: `with i as (insert into app.incidents (kind, title, severity, detail) values ('workflow_error', ${lit('Failure in ' + (wf.name || 'a workflow'))}, ${lit(transient ? 'low' : 'medium')}, ${jlit(detail)}) returning incident_id)
select (select incident_id from i) as incident_id, (select count(*) from app.incidents where kind = 'workflow_error' and detail->>'workflow' = ${lit(wf.name || '')} and created_at > now() - interval '1 hour') as recent` } }];
""", (220, 0))
    pg(w, "Log Failure", "={{ $json.sql }}", (440, 0))
    iff(w, "Worth Telling?", "={{ !$('Read Failure').first().json.transient || $json.recent >= 3 }}", (660, 0))
    settings(w, "Settings", (880, -100))
    code(w, "Failure Message", S() + MAIL + r"""
const f = $('Read Failure').first().json, r = $('Log Failure').first().json;
return [{ json: { email: S.owner_email, chat: S.telegram_chat_id, subject: `Basira · ${f.workflow} failed`, tg: `<b>Basira · workflow failed</b>\n${esc(f.workflow)} at ${esc(f.node)}\n${esc(f.message.slice(0, 300))}`,
  html: mail('A workflow failed', `<p><b>${esc(f.workflow)}</b> stopped at <b>${esc(f.node)}</b>.</p><pre style="white-space:pre-wrap">${esc(f.message)}</pre><p>Incident #${r.incident_id}. ${f.transient ? 'This looks temporary but has happened ' + r.recent + ' times in an hour.' : ''}</p>`) } }];
""", (1100, -100))
    notify(w, "Failure", 1320, -100, "Failure Message")
    schedule(w, "Every 30 Minutes", (0, 400), field="minutes", minutesInterval=30)
    pg(w, "Health Check", """select app.business_date()::text as today,
  (select max(as_of) from analytics.forecasts)::text as forecast_as_of,
  (select count(*) from (select distinct invoice_date from core.invoice_lines except select day from analytics.daily_kpis) x) as days_missing_kpis,
  (select min(invoice_date)::text from (select distinct invoice_date from core.invoice_lines except select day from analytics.daily_kpis) x) as first_missing,
  (select round(avg((not ok and coalesce(blocked_reason, '') not like 'blocked%' and sql is not null)::int)::numeric, 3) from app.questions where at > now() - interval '24 hours' and channel <> 'test') as failed_question_rate,
  (select count(*) from app.questions where at > now() - interval '24 hours' and channel <> 'test') as questions_24h,
  (select count(*) from app.incidents where status = 'open' and created_at < now() - interval '3 days') as stale_incidents,
  round(pg_database_size(current_database()) / 1048576.0) as db_mb""", (220, 400))
    code(w, "Diagnose", LIT + NUM + r"""
const h = $json, problems = [], fixes = [];
if (num(h.days_missing_kpis) > 0) { problems.push({ key: 'kpis_missing', title: `${h.days_missing_kpis} day(s) of sales have no KPI row` }); fixes.push(`select analytics.refresh_daily_kpis('${String(h.first_missing).replace(/[^0-9-]/g, '')}'::date) as rebuilt`); }
const stale = !h.forecast_as_of || h.forecast_as_of < h.today;
if (stale) problems.push({ key: 'forecast_stale', title: 'Forecast is older than today' });
if (num(h.questions_24h) >= 10 && num(h.failed_question_rate) > 0.3) problems.push({ key: 'questions_failing', title: `${Math.round(num(h.failed_question_rate) * 100)}% of questions failed in 24 hours` });
if (num(h.db_mb) > 400) problems.push({ key: 'db_size', title: `Database uses ${h.db_mb} MB of the 500 MB free plan` });
if (num(h.stale_incidents) > 0) problems.push({ key: 'stale_incidents', title: `${h.stale_incidents} incident(s) open for more than 3 days` });
const keys = problems.map(p => p.key);
const sql = [`update app.incidents set status = 'closed', closed_at = now() where kind = 'health' and status = 'open' and not (detail->>'key' = any(array[${keys.map(lit).join(',') || "''"}]::text[]))`,
  ...problems.map(p => `insert into app.incidents (kind, title, severity, detail) select 'health', ${lit(p.title)}, 'low', ${jlit({ key: p.key, health: h })} where not exists (select 1 from app.incidents where kind = 'health' and status = 'open' and detail->>'key' = ${lit(p.key)})`),
  ...fixes].join('; ');
return [{ json: { problems, stale, sql, new_problem: problems.length > 0 } }];
""", (440, 400))
    pg(w, "Heal", "={{ $json.sql }}", (660, 400), onError="continueRegularOutput")
    iff(w, "Forecast Stale?", "={{ $('Diagnose').first().json.stale }}", (880, 400))
    call(w, "Run Forecast", "11", {"mode": "self_heal"}, (1100, 300))
    w.chain("When a Basira Workflow Fails", "Read Failure", "Log Failure", "Worth Telling?"); w.link("Worth Telling?", "Settings", 0); w.chain("Settings", "Failure Message")
    w.chain("Every 30 Minutes", "Health Check", "Diagnose", "Heal", "Forecast Stale?"); w.link("Forecast Stale?", "Run Forecast", 0)

    # ------------------------------------------------------------ 20 executive briefing + overview
    w = WF("Basira 20 · Executive Briefing & Live Overview"); W["20"] = w
    schedule(w, "Every Monday 09:45", (0, 0), field="weeks", triggerAtDay=[1], triggerAtHour=9, triggerAtMinute=45)
    pg(w, "Week in Numbers", """with d as (select max(day) as day from analytics.daily_kpis where day < app.business_date() and orders > 0)
select (select day::text from d) as week_ending,
  (select json_build_object('revenue', round(sum(revenue)), 'orders', sum(orders), 'new_customers', sum(new_customers), 'cancelled', round(sum(cancelled_value))) from analytics.daily_kpis k, d where k.day > d.day - 7 and k.day <= d.day) as this_week,
  (select json_build_object('revenue', round(sum(revenue)), 'orders', sum(orders), 'new_customers', sum(new_customers), 'cancelled', round(sum(cancelled_value))) from analytics.daily_kpis k, d where k.day > d.day - 14 and k.day <= d.day - 7) as last_week,
  (select json_build_object('revenue', round(sum(revenue)), 'orders', sum(orders)) from analytics.daily_kpis k, d where k.day > d.day - 371 and k.day <= d.day - 364) as same_week_last_year,
  (select json_build_object('next_14_days', round(sum(yhat)), 'low', round(sum(lo)), 'high', round(sum(hi))) from analytics.forecasts where as_of = (select max(as_of) from analytics.forecasts)) as forecast,
  (select json_agg(r) from (select title, severity, detail from analytics.risks where severity <> 'low' order by score desc limit 5) r) as risks,
  (select json_agg(a) from (select day, metric, direction, explanation from analytics.anomaly_alerts order by day desc limit 3) a) as anomalies,
  (select json_object_agg(segment, n) from (select segment, count(*) n from analytics.churn_scores where scored_at = (select max(scored_at) from analytics.churn_scores) group by 1) s) as customers,
  (select json_agg(x) from (select title, status, result->'outcome' as outcome from app.decisions where created_at > now() - interval '30 days' order by created_at desc limit 5) x) as decisions""", (220, 0))
    code(w, "Briefing Request", GEM + r"""
const system = `You are Basira, writing the Monday briefing for the owner of a UK online gift and homeware wholesaler.
Write it twice: in English and in Arabic (Modern Standard Arabic). Each version: a one-line headline, then 4 short bullet points (sales, customers, risks, what to decide this week). Use only the numbers given; money is GBP.
JSON only: {"headline_en": "...", "bullets_en": ["..."], "headline_ar": "...", "bullets_ar": ["..."]}`;
return [{ json: { body: gem(system, JSON.stringify($json), true, 0.4) } }];
""", (440, 0))
    gemini(w, "Write Briefing", (660, 0))
    code(w, "Briefing", TXT + LIT + r"""
const B = pj(text($json)) || {}, N = $('Week in Numbers').first().json;
const briefing = { week_ending: N.week_ending, headline_en: B.headline_en || 'Weekly briefing', bullets_en: B.bullets_en || [], headline_ar: B.headline_ar || 'الملخص الأسبوعي', bullets_ar: B.bullets_ar || [], numbers: N };
return [{ json: { briefing, sql: `insert into app.audit_log (actor, action, detail) values ('wf20', 'briefing', ${jlit(briefing)})` } }];
""", (880, 0))
    pg(w, "Save Briefing", "={{ $json.sql }}", (1100, 0))
    settings(w, "Settings", (1320, 0))
    code(w, "Briefing Message", S() + MAIL + r"""
const b = $('Briefing').first().json.briefing;
const html = mail(b.headline_en, '<ul>' + b.bullets_en.map(x => `<li>${esc(x)}</li>`).join('') + '</ul>'
  + `<div dir="rtl" style="border-top:1px solid #e4dfd2;margin-top:14px;padding-top:10px"><b>${esc(b.headline_ar)}</b><ul>` + b.bullets_ar.map(x => `<li>${esc(x)}</li>`).join('') + '</ul></div>'
  + `<p><a href="${S.site_url}">Open the Basira dashboard</a></p>`);
return [{ json: { email: S.owner_email, chat: S.telegram_chat_id, subject: `Basira weekly briefing · ${b.week_ending}`, html, tg: `<b>${esc(b.headline_en)}</b>\n` + b.bullets_en.map(x => '• ' + esc(x)).join('\n') } }];
""", (1540, 0))
    notify(w, "Briefing", 1760, 0, "Briefing Message")
    webhook(w, "Overview (website)", "GET", "basira-overview", (0, 400))
    pg(w, "Overview Numbers", """with d as (select app.business_date() as today)
select (select today::text from d) as today,
  (select json_agg(k order by day) from (select day::text, revenue, orders, avg_order_value from analytics.daily_kpis, d where day > d.today - 43 and day < d.today) k) as last_6_weeks,
  (select json_build_object('revenue', round(sum(revenue)), 'orders', sum(orders), 'new_customers', sum(new_customers), 'cancelled', round(sum(cancelled_value))) from analytics.daily_kpis, d where day > d.today - 29 and day < d.today) as last_28,
  (select json_build_object('revenue', round(sum(revenue)), 'orders', sum(orders), 'new_customers', sum(new_customers), 'cancelled', round(sum(cancelled_value))) from analytics.daily_kpis, d where day > d.today - 29 - 364 and day < d.today - 364) as last_28_last_year,
  (select json_agg(f order by target_date) from (select target_date::text, yhat, lo, hi from analytics.forecasts where as_of = (select max(as_of) from analytics.forecasts)) f) as forecast,
  (select json_agg(r order by score desc) from (select risk_key, title, severity, score, detail from analytics.risks) r) as risks,
  (select json_agg(a) from (select day::text, metric, value, expected, z, direction, explanation from analytics.anomaly_alerts order by day desc, abs(z) desc limit 6) a) as anomalies,
  (select json_agg(n order by abs(z) desc) from (select k.day::text as day, k.revenue, round(b.mu) as usual, round(((k.revenue - b.mu) / nullif(b.sd, 0))::numeric, 2) as z
    from analytics.daily_kpis k, d, lateral (select avg(revenue) mu, stddev_samp(revenue) sd from analytics.daily_kpis k2 where k2.day in (k.day - 7, k.day - 14, k.day - 21, k.day - 28, k.day - 35, k.day - 42, k.day - 49, k.day - 56) and k2.orders > 0) b
    where k.day > d.today - 43 and k.day < d.today and k.orders > 0 order by abs((k.revenue - b.mu) / nullif(b.sd, 0)) desc nulls last limit 5) n) as notable_days,
  (select json_object_agg(segment, n) from (select segment, count(*) n from analytics.churn_scores where scored_at = (select max(scored_at) from analytics.churn_scores) group by 1) s) as customer_segments,
  (select json_agg(x) from (select decision_id, kind, title, status, created_at::date::text as created, result->'outcome' as outcome from app.decisions order by created_at desc limit 6) x) as decisions,
  (select json_build_object('passed', passed, 'total', total, 'at', at) from app.test_runs order by at desc limit 1) as last_test,
  (select json_build_object('asked', count(*), 'answered', count(*) filter (where ok), 'blocked', count(*) filter (where blocked_reason like 'blocked%')) from app.questions where channel <> 'test') as questions,
  (select detail from app.audit_log where action = 'briefing' order by at desc limit 1) as briefing,
  (select json_agg(m) from (select distinct on (model, metric) model, metric, value, at from analytics.model_runs order by model, metric, at desc) m) as models,
  (select count(*) from app.incidents where status = 'open') as open_incidents""", (220, 400))
    respond_json(w, "Send Overview", (440, 400))
    w.chain("Every Monday 09:45", "Week in Numbers", "Briefing Request", "Write Briefing", "Briefing", "Save Briefing", "Settings", "Briefing Message")
    w.chain("Overview (website)", "Overview Numbers", "Send Overview")
    return W
