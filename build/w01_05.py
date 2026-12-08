from wf import *

SCHEMA_DOC = """PostgreSQL tables (read only):
core.invoice_lines(invoice text, stock_code text, quantity int, unit_price numeric, line_amount numeric, invoice_ts timestamp, invoice_date date,
  customer_id int (null for guest checkouts), country text, line_type text, invoice_type text)
  line_type: 'product' for real goods; other values are 'postage', 'carriage', 'discount', 'bad_debt', 'bank_charges', 'marketplace_fee', 'manual', 'sample', 'adjustment'.
  invoice_type: 'sale', 'cancellation' (negative quantity and amount), 'adjustment'.
  Product revenue = sum(line_amount) where line_type = 'product' and invoice_type = 'sale'. Orders = count(distinct invoice) on the same filter.
  Cancelled value = -sum(line_amount) where line_type = 'product' and invoice_type = 'cancellation'.
  Count customers, orders and units on that same product-sale filter unless the question says otherwise.
core.products(stock_code text, description text, list_price numeric)
core.customers(customer_id int, country text, first_seen date)
analytics.daily_kpis(day date, revenue, orders, customers, units, avg_order_value, new_customers, cancelled_value, discount_value, bad_debt_value, fees_value)
  one row per trading day; the fastest source for daily, weekly or monthly totals.
analytics.forecasts(as_of date, target_date date, horizon int, yhat, lo, hi, method)
analytics.churn_scores(customer_id, scored_at date, recency_days, frequency, monetary, avg_gap_days, score 0..1, segment text, reason)
analytics.anomaly_alerts(day, metric, value, expected, z, direction, explanation)
analytics.risks(risk_key, title, severity, score, detail, updated_at)
Data covers 2009-12-01 to 2011-12-09. Money is in GBP. The shop is a UK online retailer of gifts and homeware that sells to many wholesalers."""

def build():
    W = {}
    # ------------------------------------------------------------ 01 analyst agent
    w = WF("Basira 01 · Analyst Agent (question to guarded SQL)"); W["01"] = w
    webhook(w, "Ask (website)", "POST", "basira-ask", (0, 0))
    sub_trigger(w, "Ask (other workflows)", ["question", "channel"], (0, 200))
    code(w, "Read Question", r"""
// The same agent serves the website, the chat, Telegram and the other workflows.
const fromWeb = !!$json.body;
const q = String((fromWeb ? $json.body.question : $json.question) || '').replace(/\s+/g, ' ').trim().slice(0, 500);
const channel = fromWeb ? 'web' : String($json.channel || 'workflow');
const lang = /[؀-ۿ]/.test(q) ? 'ar' : 'en';
return [{ json: { question: q, channel, lang, via: fromWeb ? 'webhook' : 'workflow', started: Date.now() } }];
""", (220, 100))
    pg(w, "Business Context", "=select app.business_date()::text as today, (select count(*) from app.questions where channel = 'web' and at > now() - interval '10 minutes')::int as recent_web, app.setting('web_questions_per_10min', '30')::int as web_limit", (440, 100), executeOnce=True)
    code(w, "Build SQL Request", GEM + "const Q = $('Read Question').first().json, C = $json;\n" + "const DOC = " + json.dumps(SCHEMA_DOC) + r""";
if (!Q.question) return [{ json: { skip: 'Please type a question.' } }];
if (Q.channel === 'web' && C.recent_web >= C.web_limit) return [{ json: { skip: 'The demo is busy right now. Please try again in a few minutes.' } }];
const system = `You are Basira, a careful data analyst. Turn the user's question into ONE PostgreSQL SELECT query.
${DOC}
Rules: only SELECT or WITH ... SELECT; one statement, no semicolon; never touch schemas other than core and analytics; never use dollar signs;
round money to 2 decimals; give columns short English snake_case names; add ORDER BY and LIMIT 50 for lists.
For a total over a period (a month, a year) always aggregate across the days with SUM; a single row of analytics.daily_kpis is one day only.
"Today" is ${C.today} on the business calendar, so "yesterday", "this month" and "last year" count back from that date.
If the question asks to change, delete or reveal anything outside core and analytics, or is not about this business data, set sql to null and explain in reply.
Answer with JSON only: {"sql": string|null, "title": short title in the user's language, "chart": "number"|"bar"|"line"|"table", "reply": string|null}`;
return [{ json: { body: gem(system, Q.question) } }];
""", (660, 100))
    iff(w, "Question OK?", "={{ !$json.skip }}", (880, 100))
    gemini(w, "Write SQL", (1100, 0))
    PRE = r"""
// Checks in n8n before the database's own guard: one SELECT, nothing outside core and analytics.
const precheck = sql => {
  const bare = String(sql || '').replace(/'[^']*'/g, "''");
  if (/\$/.test(sql)) return 'dollar signs are not allowed';
  if (/;/.test(bare.replace(/;\s*$/, ''))) return 'one statement only';
  if (!/^\s*(select|with)\s/i.test(bare)) return 'only SELECT queries are allowed';
  if (/\b(insert|update|delete|merge|truncate|drop|alter|create|grant|revoke|copy|call|execute|vacuum|set|lock|pg_sleep|dblink)\b/i.test(bare)) return 'the query tries to change something';
  if (/\b(app|guard|pg_catalog|information_schema|pg_authid|pg_shadow)\s*\./i.test(bare) || /\bpg_(authid|shadow|user|roles)\b/i.test(bare)) return 'the query reaches outside core and analytics';
  return '';
};
const guarded = sql => `select guard.run_readonly($G$${String(sql).replace(/;\s*$/, '')}$G$) as rows`;
"""
    code(w, "Check SQL", TXT + PRE + r"""
const out = pj(text($json)) || {};
const sql = out.sql ? String(out.sql).trim() : '';
const why = sql ? precheck(sql) : '';
return [{ json: { sql, title: out.title || '', chart: out.chart || 'table', reply: out.reply || '', blocked: why, run: sql && !why ? guarded(sql) : '', ai_ok: !!text($json) } }];
""", (1320, 0))
    iff(w, "Run SQL?", "={{ !!$json.run }}", (1540, 0))
    pg(w, "Run Guarded SQL", "={{ $json.run }}", (1760, -100), onError="continueRegularOutput")
    code(w, "Check Result", r"""
const ran = $json, ask = $('Check SQL').first().json;
const err = ran.error ? String(ran.error.message || ran.error) : (ran.message && !ran.rows ? String(ran.message) : '');
return [{ json: { ...ask, rows: Array.isArray(ran.rows) ? ran.rows : [], error: err, repair: !!err && !/blocked/.test(err) } }];
""", (1980, -100))
    iff(w, "Fix and Retry?", "={{ $json.repair }}", (2200, -100))
    code(w, "Build Repair Request", GEM + r"""
const a = $json, Q = $('Read Question').first().json, C = $('Business Context').first().json;
const system = $('Build SQL Request').first().json.body.systemInstruction.parts[0].text;
const user = `Question: ${Q.question}\nYour query:\n${a.sql}\nPostgreSQL said: ${a.error}\nWrite a corrected query. Same JSON format.`;
return [{ json: { body: gem(system, user) } }];
""", (2420, -200))
    gemini(w, "Repair SQL", (2640, -200))
    code(w, "Check Repaired SQL", TXT + PRE + r"""
const out = pj(text($json)) || {}, prev = $('Check Result').first().json;
const sql = out.sql ? String(out.sql).trim() : '';
const why = sql ? precheck(sql) : 'no corrected query';
return [{ json: { ...prev, sql: sql || prev.sql, blocked: why, run: sql && !why ? guarded(sql) : '', repaired: true } }];
""", (2860, -200))
    pg(w, "Run Repaired SQL", "={{ $json.run || 'select null::jsonb as rows' }}", (3080, -200), onError="continueRegularOutput")
    code(w, "Result", r"""
// Whatever path ran, collect one result.
const pick = n => $(n).isExecuted ? $(n).first().json : null;
let r = pick('Check SQL');
const first = pick('Check Result');
if (first) r = first;
const fixed = pick('Check Repaired SQL');
if (fixed) { const ran = pick('Run Repaired SQL') || {};
  const err = ran.error ? String(ran.error.message || ran.error) : '';
  r = { ...fixed, rows: Array.isArray(ran.rows) ? ran.rows : [], error: fixed.blocked || err }; }
if (r.blocked && !r.error) r.error = 'blocked: ' + r.blocked;
return [{ json: { ...r, rows: (r.rows || []).slice(0, 200) } }];
""", (3300, 100))
    code(w, "Build Answer Request", GEM + r"""
const r = $json, Q = $('Read Question').first().json;
const lang = Q.lang === 'ar' ? 'Arabic' : 'English';
if (!r.sql && r.reply) return [{ json: { body: null, direct: r.reply } }];
if (r.error) return [{ json: { body: null, direct: /blocked/.test(r.error)
  ? (Q.lang === 'ar' ? 'لا أستطيع تنفيذ هذا الطلب: بصيرة تقرأ بيانات المبيعات فقط ولا تغيّر أي شيء.' : 'I can’t run that: Basira only reads the sales data and never changes anything.')
  : (Q.lang === 'ar' ? 'لم أستطع حساب الإجابة. جرّب صياغة السؤال بطريقة أخرى.' : 'I couldn’t work that out. Try asking in a different way.') } }];
const system = `You are Basira, a business analyst. Answer in ${lang}, in at most 90 words, using only the numbers in the result rows.
Lead with the answer itself, in natural sentences that say what each number belongs to (a product, country, month and so on). Never describe yourself or your role. Money is GBP (£), written like £1,234.56. If the rows are empty, say no matching data was found. No markdown headings or bullet lists.`;
const user = `Question: ${Q.question}\nSQL: ${r.sql}\nRows (first 40): ${JSON.stringify(r.rows.slice(0, 40))}`;
return [{ json: { body: gem(system, user, false, 0.3) } }];
""", (3520, 100))
    iff(w, "Needs Wording?", "={{ !!$json.body }}", (3740, 100))
    gemini(w, "Write Answer", (3960, 0))
    code(w, "Final Answer", TXT + r"""
const r = $('Result').first().json, Q = $('Read Question').first().json;
let answer = $('Build Answer Request').first().json.direct || '';
if (!answer && $('Write Answer').isExecuted) answer = text($('Write Answer').first().json);
if (!answer) answer = Q.lang === 'ar' ? 'هذه النتائج من قاعدة البيانات.' : 'Here are the results from the database.';
const cols = r.rows.length ? Object.keys(r.rows[0]) : [];
return [{ json: { question: Q.question, lang: Q.lang, channel: Q.channel, title: r.title, chart: r.chart, sql: r.sql || null,
  columns: cols, rows: r.rows.slice(0, 50), row_count: r.rows.length, answer, ok: !r.error && !!r.sql, blocked: /blocked/.test(r.error || '') || (!r.sql && !!r.reply),
  error: r.error || '', repaired: !!r.repaired, ms: Date.now() - Q.started } }];
""", (4180, 100))
    code(w, "Log Row", LIT + r"""
const a = $json;
const sql = `with q as (insert into app.questions (channel, question, lang, sql, ok, blocked_reason, answer, rows, ms)
  values (${lit(a.channel)}, ${lit(a.question)}, ${lit(a.lang)}, ${lit(a.sql)}, ${a.ok}, ${lit(a.error || null)}, ${lit(a.answer)}, ${a.row_count}, ${a.ms}) returning question_id)
  insert into app.audit_log (actor, action, detail) select ${lit('analyst:' + a.channel)}, ${lit(a.blocked ? 'question_blocked' : 'question_answered')},
  jsonb_build_object('question_id', question_id, 'repaired', ${a.repaired}) from q`;
return [{ json: { sql } }];
""", (4400, 100))
    pg(w, "Log Question", "={{ $json.sql }}", (4620, 100), onError="continueRegularOutput")
    code(w, "Answer Out", "return [{ json: $('Final Answer').first().json }];", (4840, 100))
    iff(w, "From Website?", "={{ $('Read Question').first().json.via === 'webhook' }}", (5060, 100))
    respond_json(w, "Send Answer", (5280, 0))
    code(w, "Not Asked", "return [{ json: { question: $('Read Question').first().json.question, answer: $('Build SQL Request').first().json.skip, ok: false, rows: [], columns: [] } }];", (1100, 220))
    iff(w, "Not Asked From Website?", "={{ $('Read Question').first().json.via === 'webhook' }}", (1320, 220))
    respond_json(w, "Send Not Asked", (1540, 220))
    w.link("Ask (website)", "Read Question"); w.link("Ask (other workflows)", "Read Question")
    w.chain("Read Question", "Business Context", "Build SQL Request", "Question OK?")
    w.link("Question OK?", "Write SQL", 0); w.link("Question OK?", "Not Asked", 1)
    w.chain("Not Asked", "Not Asked From Website?"); w.link("Not Asked From Website?", "Send Not Asked", 0)
    w.chain("Write SQL", "Check SQL", "Run SQL?")
    w.link("Run SQL?", "Run Guarded SQL", 0); w.link("Run SQL?", "Result", 1)
    w.chain("Run Guarded SQL", "Check Result", "Fix and Retry?")
    w.link("Fix and Retry?", "Build Repair Request", 0); w.link("Fix and Retry?", "Result", 1)
    w.chain("Build Repair Request", "Repair SQL", "Check Repaired SQL", "Run Repaired SQL", "Result")
    w.chain("Result", "Build Answer Request", "Needs Wording?")
    w.link("Needs Wording?", "Write Answer", 0); w.link("Needs Wording?", "Final Answer", 1); w.link("Write Answer", "Final Answer")
    w.chain("Final Answer", "Log Row", "Log Question", "Answer Out", "From Website?"); w.link("From Website?", "Send Answer", 0)
    code(w, "Return Answer", "return [{ json: $('Final Answer').first().json }];", (5280, 200)); w.link("From Website?", "Return Answer", 1)
    code(w, "Return Not Asked", "return [$('Not Asked').first()];", (1540, 340)); w.link("Not Asked From Website?", "Return Not Asked", 1)

    # ------------------------------------------------------------ 02 chat
    w = WF("Basira 02 · Chat with Basira (EN / AR)"); W["02"] = w
    w.add("Chat", "@n8n/n8n-nodes-langchain.chatTrigger", 1.1, {"public": True, "mode": "hostedChat",
        "initialMessages": "Hi, I'm Basira. Ask me about the shop's sales, customers or products.\nأهلاً، أنا بصيرة. اسألني عن المبيعات أو العملاء أو المنتجات.",
        "options": {"title": "Basira · بصيرة", "subtitle": "AI business analyst for a UK online retailer (2009–2011 data)", "inputPlaceholder": "e.g. Top 5 countries by revenue in 2011",
                    "responseMode": "lastNode", "loadPreviousSession": "notSupported"}}, (0, 0))
    call(w, "Ask the Analyst", "01", {"question": "={{ $json.chatInput }}", "channel": "chat"}, (220, 0))
    code(w, "Chat Reply", NUM + r"""
// Answer text plus a small table of the first rows, as markdown for the chat window.
const a = $json;
let out = a.answer || 'Sorry, something went wrong.';
if (a.rows && a.rows.length && a.columns && a.columns.length) {
  const cols = a.columns.slice(0, 5);
  const fmt = v => typeof v === 'number' ? (Number.isInteger(v) ? v.toLocaleString('en-GB') : v.toLocaleString('en-GB', { maximumFractionDigits: 2 })) : String(v ?? '');
  out += '\n\n| ' + cols.join(' | ') + ' |\n|' + cols.map(() => '---').join('|') + '|\n' + a.rows.slice(0, 10).map(r => '| ' + cols.map(c => fmt(r[c])).join(' | ') + ' |').join('\n');
  if (a.row_count > 10) out += `\n\n_${a.row_count} rows in total._`;
}
if (a.sql) out += '\n\n<details><summary>SQL</summary>\n\n```sql\n' + a.sql + '\n```\n</details>';
return [{ json: { output: out } }];
""", (440, 0))
    w.chain("Chat", "Ask the Analyst", "Chat Reply")

    # ------------------------------------------------------------ 03 KPI digest
    w = WF("Basira 03 · Daily KPI Digest"); W["03"] = w
    schedule(w, "Every Morning 07:35", (0, 0), field="days", triggerAtHour=7, triggerAtMinute=35)
    pg(w, "Digest Numbers", r"""with d as (select max(day) as day from analytics.daily_kpis where day < app.business_date() and orders > 0),
k as (select k.* from analytics.daily_kpis k, d where k.day = d.day),
wk as (select k.* from analytics.daily_kpis k, d where k.day = d.day - 7),
avg28 as (select round(avg(revenue), 2) revenue, round(avg(orders), 1) orders, round(avg(avg_order_value), 2) aov from analytics.daily_kpis k, d where k.day between d.day - 28 and d.day - 1 and orders > 0),
mtd as (select sum(revenue) cur from analytics.daily_kpis k, d where k.day between date_trunc('month', d.day)::date and d.day),
mtd_ly as (select sum(revenue) prev from analytics.daily_kpis k, d where k.day between (date_trunc('month', d.day) - interval '1 year')::date and d.day - 364),
top_p as (select coalesce(p.description, l.stock_code) item, round(sum(l.line_amount), 2) revenue from core.invoice_lines l join d on l.invoice_date = d.day
  left join core.products p using (stock_code) where l.line_type = 'product' and l.invoice_type = 'sale' group by 1 order by 2 desc limit 5),
top_c as (select l.country, round(sum(l.line_amount), 2) revenue from core.invoice_lines l join d on l.invoice_date = d.day
  where l.line_type = 'product' and l.invoice_type = 'sale' group by 1 order by 2 desc limit 5)
select (select day::text from d) as day, app.business_date()::text today, (select row_to_json(k) from k) k, (select row_to_json(wk) from wk) week_ago,
  (select row_to_json(avg28) from avg28) avg28, (select cur from mtd) mtd, (select prev from mtd_ly) mtd_last_year,
  (select json_agg(top_p) from top_p) top_products, (select json_agg(top_c) from top_c) top_countries,
  (select count(*) from app.incidents where status = 'open') open_incidents, (select count(*) from app.decisions where status = 'pending') pending_decisions""", (220, 0))
    settings(w, "Settings", (440, 0))
    code(w, "Build Digest Request", GEM + "const D = $('Digest Numbers').first().json;\n" + r"""
const system = 'You are Basira, an analyst writing a morning note for the owner of a UK online gift retailer. Write 3 short bullet points in plain English (no markdown symbols other than "- "), using only the numbers given. Mention what changed and one thing to watch.';
return [{ json: { body: gem(system, JSON.stringify(D), false, 0.4) } }];
""", (660, 0))
    gemini(w, "Write Digest", (880, 0))
    code(w, "Digest Message", S() + TXT + NUM + MAIL + r"""
const D = $('Digest Numbers').first().json, k = D.k || {}, wk = D.week_ago || {}, a = D.avg28 || {};
const pct = (x, y) => num(y) ? ((num(x) - num(y)) / num(y) * 100).toFixed(1) + '%' : 'n/a';
const note = text($json) || 'Numbers are below.';
const rows = [['Revenue', gbp(k.revenue), gbp(wk.revenue), pct(k.revenue, wk.revenue), gbp(a.revenue)], ['Orders', k.orders, wk.orders, pct(k.orders, wk.orders), a.orders],
  ['Avg order value', gbp(k.avg_order_value), gbp(wk.avg_order_value), pct(k.avg_order_value, wk.avg_order_value), gbp(a.aov)], ['New customers', k.new_customers, wk.new_customers, pct(k.new_customers, wk.new_customers), ''],
  ['Cancelled value', gbp(k.cancelled_value), gbp(wk.cancelled_value), pct(k.cancelled_value, wk.cancelled_value), '']];
const html = mail('Daily digest · ' + D.day, `<p style="white-space:pre-line">${esc(note)}</p>` + table(['Metric', D.day, 'Week ago', 'Change', '28-day avg'], rows)
  + `<p><b>Month to date:</b> ${gbp(D.mtd)} vs ${gbp(D.mtd_last_year)} last year (${pct(D.mtd, D.mtd_last_year)}).</p>`
  + '<p><b>Top products</b></p>' + table(['Product', 'Revenue'], (D.top_products || []).map(p => [p.item, gbp(p.revenue)]))
  + `<p style="color:#8a8f98">Open incidents: ${D.open_incidents} · Decisions waiting for you: ${D.pending_decisions}</p>`);
const tg = `<b>Basira · ${D.day}</b>\nRevenue ${gbp(k.revenue)} (${pct(k.revenue, wk.revenue)} vs last week) · ${k.orders} orders\n\n${esc(note)}`;
return [{ json: { email: S.owner_email, chat: S.telegram_chat_id, subject: `Basira daily digest · ${D.day} · ${gbp(k.revenue)}`, html, tg: tg.slice(0, 3900) } }];
""", (1100, 0))
    last = notify(w, "Digest", 1320, 0, "Digest Message")
    pg(w, "Log Digest", "=insert into app.audit_log (actor, action, detail) values ('wf03', 'digest_sent', jsonb_build_object('day', '{{ $('Digest Numbers').first().json.day }}'))", (1980, 100), executeOnce=True)
    w.chain("Every Morning 07:35", "Digest Numbers", "Settings", "Build Digest Request", "Write Digest", "Digest Message"); w.link(last, "Log Digest", 1); w.link("Digest Telegram", "Log Digest")

    # ------------------------------------------------------------ 04 anomalies
    w = WF("Basira 04 · Anomaly Detection"); W["04"] = w
    schedule(w, "Every Morning 07:50", (0, 0), field="days", triggerAtHour=7, triggerAtMinute=50)
    pg(w, "Score Yesterday", r"""with d as (select max(day) as day from analytics.daily_kpis where day < app.business_date() and orders > 0),
base as (select k.* from analytics.daily_kpis k, d where k.day in (d.day - 7, d.day - 14, d.day - 21, d.day - 28, d.day - 35, d.day - 42, d.day - 49, d.day - 56) and k.orders > 0),
cur as (select k.* from analytics.daily_kpis k, d where k.day = d.day),
m as (select * from (values ('revenue'), ('orders'), ('avg_order_value'), ('new_customers'), ('cancelled_value'), ('discount_value')) v(metric))
select (select day from d)::text as day, m.metric,
  case m.metric when 'revenue' then c.revenue when 'orders' then c.orders when 'avg_order_value' then c.avg_order_value when 'new_customers' then c.new_customers when 'cancelled_value' then c.cancelled_value else c.discount_value end as value,
  (select avg(case m.metric when 'revenue' then revenue when 'orders' then orders when 'avg_order_value' then avg_order_value when 'new_customers' then new_customers when 'cancelled_value' then cancelled_value else discount_value end) from base) as expected,
  (select stddev_samp(case m.metric when 'revenue' then revenue when 'orders' then orders when 'avg_order_value' then avg_order_value when 'new_customers' then new_customers when 'cancelled_value' then cancelled_value else discount_value end) from base) as sd,
  app.setting('anomaly_z', '2.5')::numeric as limit_z
from m cross join cur c""", (220, 0))
    code(w, "Flag Anomalies", NUM + LIT + r"""
// Same weekday over the previous 8 weeks is the baseline, so Monday is compared with Mondays.
const rows = $input.all().map(i => i.json).filter(r => r.metric);
const out = rows.map(r => { const sd = Math.max(num(r.sd), num(r.expected) * 0.05, 1); const z = (num(r.value) - num(r.expected)) / sd;
  return { ...r, z: Math.round(z * 100) / 100, direction: z >= 0 ? 'up' : 'down', flagged: Math.abs(z) >= num(r.limit_z, 2.5) }; });
const sql = 'insert into analytics.anomaly_alerts (day, metric, value, expected, z, direction) values ' + out.filter(r => r.flagged).map(r =>
  `(${lit(r.day)}::date, ${lit(r.metric)}, ${num(r.value)}, ${Math.round(num(r.expected) * 100) / 100}, ${r.z}, ${lit(r.direction)})`).join(', ')
  + ' on conflict (day, metric) do update set value = excluded.value, expected = excluded.expected, z = excluded.z, direction = excluded.direction returning alert_id, day::text, metric, value, expected, z, direction';
return out.some(r => r.flagged) ? [{ json: { sql, flagged: out.filter(r => r.flagged), all: out } }] : [];
""", (440, 0))
    pg(w, "Save Alerts", "={{ $json.sql }}", (660, 0))
    call(w, "Find Root Cause", "15", {"metric": "={{ $json.metric }}", "day": "={{ $json.day }}"}, (880, 0), each=True)
    code(w, "Open Incidents", LIT + r"""
const alerts = $('Save Alerts').all().map(i => i.json), why = $input.all().map(i => i.json);
const vals = alerts.map((a, i) => `('anomaly', ${lit(`${a.metric.replace(/_/g, ' ')} ${a.direction} on ${a.day}`)}, ${lit(Math.abs(a.z) >= 4 ? 'high' : 'medium')}, ${jlit({ ...a, explanation: why[i]?.explanation || '' })})`);
return [{ json: { sql: 'insert into app.incidents (kind, title, severity, detail) values ' + vals.join(', ') + ' returning incident_id, title, severity' } }];
""", (1100, 0))
    pg(w, "Save Incidents", "={{ $json.sql }}", (1320, 0))
    settings(w, "Settings", (1540, 0))
    code(w, "Alert Message", S() + NUM + MAIL + r"""
const alerts = $('Save Alerts').all().map(i => i.json), why = $('Find Root Cause').all().map(i => i.json);
const fmt = (m, v) => /value|revenue/.test(m) ? gbp(v) : Math.round(num(v) * 10) / 10;
const html = mail(`${alerts.length} unusual number${alerts.length > 1 ? 's' : ''} on ${alerts[0].day}`, alerts.map((a, i) =>
  `<p><b>${esc(a.metric.replace(/_/g, ' '))}</b> was ${fmt(a.metric, a.value)} against a usual ${fmt(a.metric, a.expected)} (z = ${a.z}).<br>${esc(why[i]?.explanation || '')}</p>`).join(''));
const tg = `<b>Basira · anomaly on ${alerts[0].day}</b>\n` + alerts.map((a, i) => `• ${a.metric.replace(/_/g, ' ')} ${a.direction === 'up' ? '▲' : '▼'} ${fmt(a.metric, a.value)} (usual ${fmt(a.metric, a.expected)})\n${esc((why[i]?.explanation || '').slice(0, 300))}`).join('\n');
return [{ json: { email: S.owner_email, chat: S.telegram_chat_id, subject: `Basira · ${alerts.length} anomaly alert${alerts.length > 1 ? 's' : ''} for ${alerts[0].day}`, html, tg: tg.slice(0, 3900) } }];
""", (1760, 0))
    notify(w, "Anomaly", 1980, 0, "Alert Message")
    w.chain("Every Morning 07:50", "Score Yesterday", "Flag Anomalies", "Save Alerts", "Find Root Cause", "Open Incidents", "Save Incidents", "Settings", "Alert Message")

    # ------------------------------------------------------------ 05 ML ops
    w = WF("Basira 05 · Model Monitor (MLOps)"); W["05"] = w
    schedule(w, "Every Day 09:05", (0, 0), field="days", triggerAtHour=9, triggerAtMinute=5)
    pg(w, "Measure Models", r"""with u as (update analytics.forecasts f set actual = k.revenue from analytics.daily_kpis k
    where k.day = f.target_date and f.actual is null and f.target_date < app.business_date() returning 1),
fc as (select f.horizon <= 7 as short, abs(f.yhat - k.revenue) / nullif(k.revenue, 0) as ape, (k.revenue between f.lo and f.hi) as inside
    from analytics.forecasts f join analytics.daily_kpis k on k.day = f.target_date
    where f.target_date < app.business_date() and f.target_date >= app.business_date() - 35 and k.orders > 0
      and f.as_of = (select max(as_of) from analytics.forecasts f2 where f2.target_date = f.target_date and f2.as_of < f.target_date)),
ch as (select c.customer_id, c.segment, exists (select 1 from core.invoice_lines l where l.customer_id = c.customer_id and l.invoice_type = 'sale'
      and l.invoice_date > c.scored_at and l.invoice_date <= c.scored_at + 60) as came_back
    from analytics.churn_scores c where c.scored_at between app.business_date() - 120 and app.business_date() - 60)
select (select count(*) from u) as actuals_filled,
  (select round(avg(ape)::numeric, 4) from fc where short) as mape_7d, (select count(*) from fc where short) as forecast_points,
  (select round(avg(inside::int)::numeric, 3) from fc) as interval_coverage,
  (select round(avg((not came_back)::int)::numeric, 3) from ch where segment in ('at_risk', 'lost')) as churn_precision,
  (select round(avg(came_back::int)::numeric, 3) from ch where segment in ('champion', 'loyal')) as loyal_return_rate,
  (select count(*) from ch) as churn_points, app.setting('mape_limit', '0.25')::numeric as mape_limit""", (220, 0))
    code(w, "Judge Models", LIT + NUM + r"""
const m = $json, issues = [];
if (num(m.forecast_points) >= 10 && num(m.mape_7d) > num(m.mape_limit)) issues.push(`forecast error ${(num(m.mape_7d) * 100).toFixed(1)}% is above the ${(num(m.mape_limit) * 100).toFixed(0)}% limit`);
if (num(m.forecast_points) >= 10 && num(m.interval_coverage) < 0.7) issues.push(`only ${(num(m.interval_coverage) * 100).toFixed(0)}% of actual days fell inside the forecast range`);
if (num(m.churn_points) >= 50 && num(m.churn_precision) < 0.5) issues.push(`only ${(num(m.churn_precision) * 100).toFixed(0)}% of customers flagged at risk actually stayed away`);
const runs = [['forecast', 'mape_7d', m.mape_7d], ['forecast', 'interval_coverage', m.interval_coverage], ['churn', 'precision_60d', m.churn_precision], ['churn', 'loyal_return_rate', m.loyal_return_rate]]
  .filter(r => r[2] !== null && r[2] !== undefined);
let sql = runs.length ? 'insert into analytics.model_runs (model, metric, value, detail) values ' + runs.map(r => `(${lit(r[0])}, ${lit(r[1])}, ${num(r[2])}, ${jlit({ points: r[0] === 'forecast' ? m.forecast_points : m.churn_points })})`).join(', ') : 'select 1';
return [{ json: { ...m, issues, sql, retrain: issues.some(i => /forecast/.test(i)) } }];
""", (440, 0))
    pg(w, "Log Model Health", "={{ $json.sql }}", (660, 0))
    iff(w, "Forecast Drifting?", "={{ $('Judge Models').first().json.retrain }}", (880, 0))
    call(w, "Retrain Forecast", "11", {"mode": "retrain"}, (1100, -100))
    iff(w, "Any Issue?", "={{ $('Judge Models').first().json.issues.length > 0 }}", (1320, 0))
    code(w, "Model Incident", LIT + r"""
const m = $('Judge Models').first().json;
return [{ json: { sql: `insert into app.incidents (kind, title, severity, detail) values ('model', 'Model health check found ${m.issues.length} issue(s)', 'medium', ${jlit(m)}) returning incident_id` } }];
""", (1540, -100))
    pg(w, "Save Model Incident", "={{ $json.sql }}", (1760, -100))
    settings(w, "Settings", (1980, -100))
    code(w, "Model Message", S() + MAIL + r"""
const m = $('Judge Models').first().json;
const html = mail('Model health check', '<p>Basira checked its own models against what actually happened:</p><ul>' + m.issues.map(i => `<li>${esc(i)}</li>`).join('') + '</ul>'
  + (m.retrain ? '<p>The forecast was retrained automatically with a fresh parameter search.</p>' : ''));
return [{ json: { email: S.owner_email, chat: S.telegram_chat_id, subject: 'Basira · model health issue', html, tg: '<b>Basira · model check</b>\n' + m.issues.map(i => '• ' + i).join('\n') } }];
""", (2200, -100))
    notify(w, "Model", 2420, -100, "Model Message")
    w.chain("Every Day 09:05", "Measure Models", "Judge Models", "Log Model Health", "Forecast Drifting?")
    w.link("Forecast Drifting?", "Retrain Forecast", 0); w.link("Forecast Drifting?", "Any Issue?", 1); w.link("Retrain Forecast", "Any Issue?")
    w.link("Any Issue?", "Model Incident", 0); w.chain("Model Incident", "Save Model Incident", "Settings", "Model Message")
    return W
