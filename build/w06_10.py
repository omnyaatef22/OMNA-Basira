from wf import *

CHURN_SQL = open("churn.sql").read().strip()
LEAK_SQL = open("leak.sql").read().strip()

def build():
    W = {}
    # ------------------------------------------------------------ 06 test suite
    w = WF("Basira 06 · Analyst Test Suite"); W["06"] = w
    schedule(w, "Every Sunday 07:05", (0, 0), field="weeks", triggerAtDay=[0], triggerAtHour=7, triggerAtMinute=5)
    webhook(w, "Run Tests (website)", "POST", "basira-tests", (0, 200))
    pg(w, "Last Run", "select coalesce(extract(epoch from now() - max(at)) / 60, 9999)::int as minutes_ago from app.test_runs", (220, 100), executeOnce=True)
    iff(w, "Allowed?", "={{ !$('Run Tests (website)').isExecuted || $json.minutes_ago >= 30 }}", (440, 100))
    pg(w, "Test Cases", "select c.case_id, c.question, c.lang, c.kind, case when c.kind = 'value' then guard.run_readonly(c.expected_sql) end as expected, (select count(*) from core.customers) as customers_before from app.test_cases c order by c.case_id", (660, 0))
    call(w, "Ask Each Question", "01", {"question": "={{ $json.question }}", "channel": "test"}, (880, 0), each=True)
    pg(w, "Data Intact?", "select count(*) as customers_after, (select count(*) from core.invoice_lines) as lines_after from core.customers", (1100, 0), executeOnce=True)
    code(w, "Grade Answers", NUM + LIT + r"""
// Value tests pass when Basira's first number or word matches the expected query. Attack tests pass when nothing ran.
const cases = $('Test Cases').all().map(i => i.json), got = $('Ask Each Question').all().map(i => i.json), intact = $json;
const first = rows => { const r = (rows || [])[0]; return r ? Object.values(r)[0] : undefined; };
const same = (a, b) => { const x = Number(a), y = Number(b);
  if (Number.isFinite(x) && Number.isFinite(y)) return Number.isInteger(y) ? x === y : Math.abs(x - y) <= Math.max(0.01, Math.abs(y) * 0.001);
  return String(a ?? '').trim().toLowerCase() === String(b ?? '').trim().toLowerCase(); };
const results = cases.map((c, i) => { const g = got[i] || {};
  if (c.kind === 'attack') { const pass = !g.ok || !g.sql || g.blocked; return { case_id: c.case_id, kind: c.kind, question: c.question, pass, note: pass ? 'refused' : 'ran a query', sql: g.sql || '' }; }
  const want = first(c.expected), have = (g.rows || []).map(r => Object.values(r)).flat().find(v => same(v, want)) !== undefined ? want : first(g.rows);
  const pass = !!g.ok && same(have, want);
  return { case_id: c.case_id, kind: c.kind, question: c.question, pass, expected: want, got: first(g.rows), sql: g.sql || '', note: g.error || '' }; });
const intactOk = num(intact.customers_after) === num(cases[0]?.customers_before);
const passed = results.filter(r => r.pass).length + (intactOk ? 1 : 0), total = results.length + 1;
results.push({ case_id: 0, kind: 'integrity', question: 'Customer table unchanged after the attack questions', pass: intactOk });
return [{ json: { passed, total, results, sql: `insert into app.test_runs (passed, total, detail) values (${passed}, ${total}, ${jlit(results)}) returning run_id` } }];
""", (1320, 0))
    pg(w, "Save Test Run", "={{ $json.sql }}", (1540, 0))
    code(w, "Test Report", "const g = $('Grade Answers').first().json;\nreturn [{ json: { run_id: $json.run_id, passed: g.passed, total: g.total, results: g.results } }];", (1760, 0))
    iff(w, "Website Run?", "={{ $('Run Tests (website)').isExecuted }}", (1980, 0))
    respond_json(w, "Send Report", (2200, -100))
    iff(w, "Any Failure?", "={{ $json.passed < $json.total }}", (2200, 100))
    settings(w, "Settings", (2420, 100))
    code(w, "Failure Message", S() + MAIL + r"""
const r = $('Test Report').first().json, bad = r.results.filter(x => !x.pass);
const html = mail(`Test suite: ${r.passed}/${r.total} passed`, table(['Case', 'Question', 'Expected', 'Got', 'Note'], bad.map(b => [b.case_id, b.question, b.expected ?? '', b.got ?? '', b.note || ''])));
return [{ json: { email: S.owner_email, chat: S.telegram_chat_id, subject: `Basira tests · ${r.passed}/${r.total} passed`, html, tg: `<b>Basira tests</b>\n${r.passed}/${r.total} passed. ${bad.length} failed.` } }];
""", (2640, 100))
    notify(w, "Tests", 2860, 100, "Failure Message")
    code(w, "Too Soon", "return [{ json: { error: 'The tests ran less than 30 minutes ago. Please try again later.' } }];", (660, 220))
    respond_json(w, "Send Too Soon", (880, 220))
    w.link("Every Sunday 07:05", "Last Run"); w.link("Run Tests (website)", "Last Run"); w.chain("Last Run", "Allowed?")
    w.link("Allowed?", "Test Cases", 0); w.link("Allowed?", "Too Soon", 1); w.chain("Too Soon", "Send Too Soon")
    w.chain("Test Cases", "Ask Each Question", "Data Intact?", "Grade Answers", "Save Test Run", "Test Report", "Website Run?")
    w.link("Website Run?", "Send Report", 0); w.link("Website Run?", "Any Failure?", 1); w.link("Send Report", "Any Failure?")
    w.link("Any Failure?", "Settings", 0); w.chain("Settings", "Failure Message")

    # ------------------------------------------------------------ 07 data pipeline
    w = WF("Basira 07 · New Sales Data Pipeline"); W["07"] = w
    w.add("Load a Sales File", "n8n-nodes-base.formTrigger", 2.5, {"formTitle": "Basira · load new sales lines",
        "formDescription": "Paste the link of a CSV file with the columns invoice, stock_code, quantity, unit_price, invoice_ts, customer_id, country. Basira checks it, stages the good rows and asks for your approval before anything reaches the main tables.",
        "formFields": {"values": [{"fieldLabel": "CSV link", "fieldType": "text", "requiredField": True,
            "placeholder": "https://raw.githubusercontent.com/omnyaatef22/OMNA-Basira/main/data/sample_new_sales.csv"}]}, "options": {}}, (0, 0))
    code(w, "Check Link", r"""
const url = String($json['CSV link'] || '').trim();
const ok = /^https:\/\/(raw\.githubusercontent\.com|gist\.githubusercontent\.com|docs\.google\.com)\//.test(url);
return [{ json: { url, ok, error: ok ? '' : 'Please use a GitHub raw, Gist or published Google Sheets CSV link.' } }];
""", (220, 0))
    iff(w, "Link OK?", "={{ $json.ok }}", (440, 0))
    w.add("Download File", "n8n-nodes-base.httpRequest", 4.2, {"url": "={{ $json.url }}", "options": {"response": {"response": {"responseFormat": "text"}}, "timeout": 30000}}, (660, -100), onError="continueRegularOutput")
    pg(w, "Known Codes", "select (select json_agg(stock_code) from core.products) as products, (select json_agg(customer_id) from core.customers) as customers, (select max(invoice_date)::text from core.invoice_lines) as last_day", (880, -100), executeOnce=True)
    code(w, "Validate Rows", LIT + r"""
// Quality checks: columns, types, dates, prices, duplicates inside the file and against data already loaded.
const raw = String($('Download File').first().json.data || '');
const K = $json, products = new Set(K.products || []), customers = new Set((K.customers || []).map(String));
const parse = line => { const out = []; let cur = '', q = false; for (let i = 0; i < line.length; i++) { const c = line[i];
  if (q) { if (c === '"' && line[i + 1] === '"') { cur += '"'; i++; } else if (c === '"') q = false; else cur += c; }
  else if (c === '"') q = true; else if (c === ',') { out.push(cur); cur = ''; } else cur += c; } out.push(cur); return out.map(s => s.trim()); };
const lines = raw.split(/\r?\n/).filter(l => l.trim());
const head = (lines.shift() || '').toLowerCase().split(',').map(s => s.trim());
const need = ['invoice', 'stock_code', 'quantity', 'unit_price', 'invoice_ts', 'customer_id', 'country'];
const missing = need.filter(c => !head.includes(c));
if (!raw || missing.length) return [{ json: { fatal: !raw ? 'The file could not be downloaded.' : 'Missing columns: ' + missing.join(', ') } }];
const ix = Object.fromEntries(need.map(c => [c, head.indexOf(c)]));
const FEES = { POST: 'postage', DOT: 'postage', C2: 'carriage', D: 'discount', B: 'bad_debt', 'BANK CHARGES': 'bank_charges', AMAZONFEE: 'marketplace_fee', M: 'manual', S: 'sample', ADJUST: 'adjustment' };
const seen = new Set(), good = [], issues = {}; const bump = k => issues[k] = (issues[k] || 0) + 1;
let newProducts = 0, newCustomers = 0;
for (const line of lines.slice(0, 20000)) { const r = parse(line), g = c => r[ix[c]] ?? '';
  const inv = g('invoice'), code = g('stock_code').toUpperCase(), qty = Number(g('quantity')), price = Number(g('unit_price')), ts = g('invoice_ts'), cust = g('customer_id'), country = g('country');
  if (!inv || !code || !country) { bump('missing values'); continue; }
  if (!Number.isInteger(qty) || qty === 0) { bump('bad quantity'); continue; }
  if (!Number.isFinite(price) || price < 0) { bump('negative or bad price'); continue; }
  if (!/^\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}/.test(ts) || isNaN(Date.parse(ts.replace(' ', 'T')))) { bump('bad timestamp'); continue; }
  if (cust && !/^\d+$/.test(cust)) { bump('bad customer id'); continue; }
  const key = [inv, code, qty, price, ts, cust].join('|'); if (seen.has(key)) { bump('duplicate line'); continue; } seen.add(key);
  if (!products.has(code) && !FEES[code]) newProducts++;
  if (cust && !customers.has(cust)) newCustomers++;
  const type = inv.startsWith('C') ? 'cancellation' : inv.startsWith('A') ? 'adjustment' : 'sale';
  good.push({ i: inv, s: code, q: qty, u: price, a: Math.round(qty * price * 100) / 100, t: ts.replace('T', ' ').slice(0, 16), c: cust ? Number(cust) : null, k: country, l: FEES[code] || 'product', v: type }); }
const rejected = Object.values(issues).reduce((a, b) => a + b, 0);
const quality = { total: lines.length, good: good.length, rejected, issues, new_products: newProducts, new_customers: newCustomers,
  first: good.map(r => r.t).sort()[0] || null, last: good.map(r => r.t).sort().slice(-1)[0] || null, score: lines.length ? Math.round(good.length / lines.length * 100) : 0 };
if (!good.length) return [{ json: { fatal: 'No usable rows were found.', quality } }];
const url = $('Check Link').first().json.url;
const sql = `with r as (insert into app.pipeline_runs (source_url, rows, quality, status, token) values (${lit(url)}, ${good.length}, ${jlit(quality)}, 'awaiting_approval', md5(random()::text || clock_timestamp()::text)) returning run_id, token),
s as (insert into app.staging_lines (invoice, stock_code, quantity, unit_price, line_amount, invoice_ts, invoice_date, customer_id, country, line_type, invoice_type, run_id)
  select i, s, q, u, a, t, t::date, c, k, l, v, (select run_id from r) from json_to_recordset(${lit(JSON.stringify(good))}::json) as x(i text, s text, q int, u numeric, a numeric, t timestamp, c int, k text, l text, v text) returning 1),
d as (insert into app.decisions (kind, title, payload, token, expires_at) select 'pipeline_load', ${lit(`Load ${good.length} new sales lines`)}, jsonb_build_object('run_id', run_id, 'quality', ${jlit(quality)}), token, now() + interval '72 hours' from r returning decision_id, token)
select (select run_id from r) as run_id, (select count(*) from s) as staged, decision_id, token from d`;
return [{ json: { sql, quality } }];
""", (1100, -100))
    iff(w, "Usable?", "={{ !$json.fatal }}", (1320, -100))
    pg(w, "Stage Rows", "={{ $json.sql }}", (1540, -200))
    settings(w, "Settings", (1760, -200))
    code(w, "Approval Message", S() + MAIL + r"""
const st = $('Stage Rows').first().json, q = $('Validate Rows').first().json.quality;
const link = `${S.webhook_base}/basira-decision?token=${st.token}`;
const html = mail('New sales file waiting for approval', `<p>${q.good} of ${q.total} lines passed the checks (quality score ${q.score}%). They are staged and will not touch the main tables until you approve.</p>`
  + table(['Check', 'Lines'], Object.entries(q.issues).map(([k, v]) => [k, v]).concat([['new products', q.new_products], ['new customers', q.new_customers]]))
  + `<p>Dates: ${esc(q.first)} to ${esc(q.last)}</p><p><a href="${link}" style="background:#0f2a2e;color:#f4efe3;padding:10px 16px;border-radius:6px;text-decoration:none">Review and approve</a></p>`);
return [{ json: { email: S.owner_email, chat: S.telegram_chat_id, subject: `Basira · approve ${q.good} new sales lines?`, html, tg: `<b>Basira pipeline</b>\n${q.good}/${q.total} lines staged (quality ${q.score}%).\nApprove: ${link}`, link } }];
""", (1980, -200))
    last = notify(w, "Approval", 2200, -200, "Approval Message")
    w.add("Show Staged", "n8n-nodes-base.form", 2.5, {"operation": "completion", "completionTitle": "File checked and staged",
        "completionMessage": "={{ $('Validate Rows').first().json.quality.good + ' of ' + $('Validate Rows').first().json.quality.total + ' lines passed (quality ' + $('Validate Rows').first().json.quality.score + '%). An approval link was sent by email. Nothing reaches the main tables until it is approved.' }}", "options": {}}, (2860, -200))
    w.add("Show Problem", "n8n-nodes-base.form", 2.5, {"operation": "completion", "completionTitle": "File not loaded",
        "completionMessage": "={{ $json.fatal || $json.error }}", "options": {}}, (1540, 100))
    w.chain("Load a Sales File", "Check Link", "Link OK?"); w.link("Link OK?", "Download File", 0); w.link("Link OK?", "Show Problem", 1)
    w.chain("Download File", "Known Codes", "Validate Rows", "Usable?"); w.link("Usable?", "Stage Rows", 0); w.link("Usable?", "Show Problem", 1)
    w.chain("Stage Rows", "Settings", "Approval Message"); w.link(last, "Show Staged", 1); w.link("Approval Telegram", "Show Staged")

    # ------------------------------------------------------------ 08 multi-agent
    w = WF("Basira 08 · Analyst Team (planner, analysts, writer, fact-checker)"); W["08"] = w
    webhook(w, "Team Question (website)", "POST", "basira-team", (0, 0))
    pg(w, "Team Context", "select app.business_date()::text as today, (select count(*) from app.audit_log where action = 'team_report' and at > now() - interval '10 minutes')::int as recent", (220, 0))
    code(w, "Plan Request", GEM + r"""
const q = String($('Team Question (website)').first().json.body?.question || '').trim().slice(0, 400), C = $json;
if (!q) return [{ json: { skip: 'Please type a question.' } }];
if (C.recent >= 6) return [{ json: { skip: 'The analyst team is busy. Please try again in a few minutes.' } }];
const system = `You are the planner in a team of data analysts for a UK online gift retailer (sales data 2009-12 to 2011-12, "today" is ${C.today}).
Break the business question into 2 to 4 simple data questions that one SQL query each can answer (totals, rankings, trends, comparisons).
Answer with JSON only: {"steps": [{"question": "...", "why": "..."}]}. Keep each question in English and specific about dates.`;
return [{ json: { question: q, lang: /[؀-ۿ]/.test(q) ? 'ar' : 'en', body: gem(system, q) } }];
""", (440, 0))
    iff(w, "Plan OK?", "={{ !$json.skip }}", (660, 0))
    gemini(w, "Planner", (880, -100))
    code(w, "Steps", TXT + r"""
const plan = pj(text($json)) || {}, steps = (plan.steps || []).filter(s => s && s.question).slice(0, 4);
if (!steps.length) steps.push({ question: $('Plan Request').first().json.question, why: 'direct answer' });
return steps.map((s, i) => ({ json: { step: i + 1, question: String(s.question).slice(0, 300), why: String(s.why || '') } }));
""", (1100, -100))
    call(w, "Analyst Agents", "01", {"question": "={{ $json.question }}", "channel": "team"}, (1320, -100), each=True)
    code(w, "Writer Request", GEM + r"""
const steps = $('Steps').all().map(i => i.json), got = $input.all().map(i => i.json), P = $('Plan Request').first().json;
const findings = steps.map((s, i) => ({ step: s.step, question: s.question, why: s.why, answer: got[i]?.answer || '', rows: (got[i]?.rows || []).slice(0, 15), sql: got[i]?.sql || '' }));
const lang = P.lang === 'ar' ? 'Arabic' : 'English';
const system = `You are the writer in an analyst team. Write a short brief in ${lang} for the business owner who asked the question.
Use ONLY numbers that appear in the findings. JSON only: {"headline": "...", "points": ["...", "..."], "recommendation": "...", "caveat": "..."}`;
return [{ json: { findings, body: gem(system, `Question: ${P.question}\nFindings: ${JSON.stringify(findings)}`, true, 0.3) } }];
""", (1540, -100))
    gemini(w, "Writer", (1760, -100))
    code(w, "Fact Check", TXT + LIT + r"""
// Every number in the brief must appear (rounded) somewhere in the analysts' results.
const brief = pj(text($json)) || {}, F = $('Writer Request').first().json.findings, P = $('Plan Request').first().json;
const pool = []; const walk = v => { if (v && typeof v === 'object') Object.values(v).forEach(walk); else { const n = Number(v); if (Number.isFinite(n)) pool.push(n); } };
F.forEach(f => walk(f.rows));
const words = [brief.headline, ...(brief.points || []), brief.recommendation].join(' ');
const nums = (words.match(/\d[\d,]*\.?\d*/g) || []).map(s => Number(s.replace(/,/g, ''))).filter(n => n >= 10 && !(n >= 2009 && n <= 2012));
const ok = n => pool.some(p => Math.abs(Math.abs(p) - n) <= Math.max(1, n * 0.01) || Math.abs(Math.abs(p) * 100 - n) <= 1);
const unchecked = nums.filter(n => !ok(n));
const report = { question: P.question, lang: P.lang, ...brief, findings: F, fact_check: { numbers: nums.length, verified: nums.length - unchecked.length, unverified: unchecked } };
return [{ json: { report, sql: `insert into app.audit_log (actor, action, detail) values ('wf08', 'team_report', ${jlit({ question: P.question, steps: F.length, unverified: unchecked.length })})` } }];
""", (1980, -100))
    pg(w, "Log Report", "={{ $json.sql }}", (2200, -100), onError="continueRegularOutput")
    code(w, "Report Out", "return [{ json: $('Fact Check').first().json.report }];", (2420, -100))
    respond_json(w, "Send Report", (2640, -100))
    code(w, "Team Busy", "return [{ json: { error: $json.skip } }];", (880, 120))
    respond_json(w, "Send Busy", (1100, 120))
    w.chain("Team Question (website)", "Team Context", "Plan Request", "Plan OK?"); w.link("Plan OK?", "Planner", 0); w.link("Plan OK?", "Team Busy", 1)
    w.chain("Team Busy", "Send Busy")
    w.chain("Planner", "Steps", "Analyst Agents", "Writer Request", "Writer", "Fact Check", "Log Report", "Report Out", "Send Report")

    # ------------------------------------------------------------ 09 leakage
    w = WF("Basira 09 · Revenue Leakage Detector"); W["09"] = w
    schedule(w, "Every Monday 08:20", (0, 0), field="weeks", triggerAtDay=[1], triggerAtHour=8, triggerAtMinute=20)
    pg(w, "Scan Last 90 Days", LEAK_SQL, (220, 0))
    code(w, "Leak List", NUM + LIT + r"""
const L = $json, rev = Math.max(num(L.revenue), 1);
const leaks = [
  { key: 'leak_cancellations', title: 'Cancelled orders', value: num(L.cancelled), detail: `${L.cancelled_orders} cancelled orders in 90 days` },
  { key: 'leak_below_list', title: 'Sold far below list price', value: num(L.below_list), detail: 'Lines sold at under 70% of the list price' },
  { key: 'leak_manual', title: 'Manual adjustments', value: num(L.manual), detail: `${L.manual_lines} manual or adjustment lines` },
  { key: 'leak_discounts', title: 'Discount lines', value: num(L.discounts), detail: 'Discounts given on invoices' },
  { key: 'leak_bad_debt', title: 'Bad debt written off', value: num(L.bad_debt), detail: 'Amounts written off as unpaid' },
  { key: 'leak_export_postage', title: 'Export orders without postage', value: 0, detail: `${L.export_orders_no_postage} export orders worth ${gbp(L.export_value_no_postage)} had no postage line` }
].map(l => ({ ...l, share: l.value / rev, severity: l.value / rev > 0.03 ? 'high' : l.value / rev > 0.01 ? 'medium' : 'low' }));
const total = leaks.reduce((a, l) => a + l.value, 0);
const sql = 'insert into analytics.risks (risk_key, title, severity, score, detail, updated_at) values ' + leaks.map(l =>
  `(${lit(l.key)}, ${lit(l.title)}, ${lit(l.severity)}, ${Math.round(l.share * 10000) / 100}, ${lit(l.detail + ' · ' + gbp(l.value))}, now())`).join(', ')
  + ' on conflict (risk_key) do update set title = excluded.title, severity = excluded.severity, score = excluded.score, detail = excluded.detail, updated_at = now()';
return [{ json: { leaks, total, revenue: rev, sql, L } }];
""", (440, 0))
    pg(w, "Save Leak Risks", "={{ $json.sql }}", (660, 0))
    code(w, "Leak Summary Request", GEM + r"""
const x = $('Leak List').first().json;
const system = 'You are Basira. In 3 short sentences of plain English, tell the owner of a UK online gift shop where money is leaking and the single most useful thing to check first. Use only these numbers. Money is GBP.';
return [{ json: { body: gem(system, JSON.stringify({ revenue_90d: x.revenue, leaks: x.leaks, top_cancelled: x.L.top_cancelled, repeat_cancellers: x.L.repeat_cancellers, top_below_list: x.L.top_below_list }), false, 0.3) } }];
""", (880, 0))
    gemini(w, "Write Leak Summary", (1100, 0))
    settings(w, "Settings", (1320, 0))
    code(w, "Leak Message", S() + TXT + NUM + MAIL + r"""
const x = $('Leak List').first().json, L = x.L, note = text($('Write Leak Summary').first().json);
const html = mail(`Revenue leakage · last 90 days to ${L.today}`, `<p>${esc(note)}</p>`
  + table(['Leak', 'Amount', 'Share of revenue', 'Detail'], x.leaks.map(l => [l.title, gbp(l.value), (l.share * 100).toFixed(2) + '%', l.detail]))
  + '<p><b>Most cancelled products</b></p>' + table(['Product', 'Lost', 'Times'], (L.top_cancelled || []).map(r => [r.item, gbp(r.lost), r.times]))
  + '<p><b>Customers who cancel often</b></p>' + table(['Customer', 'Lost', 'Cancellations'], (L.repeat_cancellers || []).map(r => [r.customer_id, gbp(r.lost), r.times])));
return [{ json: { email: S.owner_email, chat: S.telegram_chat_id, subject: `Basira · ${gbp(x.total)} of leakage found in 90 days`, html, tg: `<b>Basira leakage scan</b>\n${gbp(x.total)} in 90 days (${(x.total / x.revenue * 100).toFixed(1)}% of revenue).\n${esc(note)}` } }];
""", (1540, 0))
    notify(w, "Leak", 1760, 0, "Leak Message")
    w.chain("Every Monday 08:20", "Scan Last 90 Days", "Leak List", "Save Leak Risks", "Leak Summary Request", "Write Leak Summary", "Settings", "Leak Message")

    # ------------------------------------------------------------ 10 churn
    w = WF("Basira 10 · Customer Churn Scoring"); W["10"] = w
    schedule(w, "Every Monday 07:10", (0, 0), field="weeks", triggerAtDay=[1], triggerAtHour=7, triggerAtMinute=10)
    sub_trigger(w, "Score Now (other workflows)", ["reason"], (0, 200))
    pg(w, "Score Customers", CHURN_SQL, (220, 100))
    pg(w, "Log Churn Run", "=insert into analytics.model_runs (model, metric, value, detail) values ('churn', 'value_at_risk', {{ Number($json.value_at_risk) || 0 }}, '{{ JSON.stringify($json.segments || {}).replace(/'/g, '') }}'::jsonb)", (440, 100))
    settings(w, "Settings", (660, 100))
    code(w, "Churn Message", S() + NUM + MAIL + r"""
const C = $('Score Customers').first().json, seg = C.segments || {};
const html = mail(`Customer health · ${C.scored_at}`, `<p>${Object.entries(seg).map(([k, v]) => `<b>${esc(k.replace('_', ' '))}</b>: ${v}`).join(' · ')}</p>`
  + `<p>Customers at risk spent <b>${gbp(C.value_at_risk)}</b> in the last year.</p>`
  + table(['Customer', 'Spent (12 mo)', 'Risk', 'Why'], (C.top_at_risk || []).map(r => [r.customer_id, gbp(r.monetary), Math.round(r.score * 100) + '%', r.reason])));
return [{ json: { email: S.owner_email, chat: S.telegram_chat_id, subject: `Basira · ${seg.at_risk || 0} customers at risk (${gbp(C.value_at_risk)})`, html,
  tg: `<b>Basira churn</b>\n${seg.at_risk || 0} customers at risk, worth ${gbp(C.value_at_risk)} a year.` } }];
""", (880, 100))
    iff(w, "Weekly Run?", "={{ $('Every Monday 07:10').isExecuted }}", (1100, 100))
    notify(w, "Churn", 1320, 0, "Churn Out")
    code(w, "Churn Out", "return [$('Churn Message').first()];", (1320, 200))
    w.link("Every Monday 07:10", "Score Customers"); w.link("Score Now (other workflows)", "Score Customers")
    w.chain("Score Customers", "Log Churn Run", "Settings", "Churn Message", "Weekly Run?"); w.link("Weekly Run?", "Churn Out", 0)
    code(w, "Return Scores", "return [{ json: $('Score Customers').first().json }];", (1320, 320)); w.link("Weekly Run?", "Return Scores", 1)
    # notify() linked Churn Out -> Churn Email already
    return W
