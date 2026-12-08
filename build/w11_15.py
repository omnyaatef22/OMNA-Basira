from wf import *

HW_JS = open("hw/hw.js").read()
EL_JS = open("hw/el.js").read()
PRICE_SQL = open("price.sql").read().strip()
RISK_SQL = open("risk.sql").read().strip()
RC_SQL = open("rc.sql").read().strip()

def build():
    W = {}
    # ------------------------------------------------------------ 11 forecast
    w = WF("Basira 11 · Revenue Forecast (Holt-Winters)"); W["11"] = w
    schedule(w, "Every Morning 06:40", (0, 0), field="days", triggerAtHour=6, triggerAtMinute=40)
    sub_trigger(w, "Forecast Now (other workflows)", ["mode"], (0, 200))
    pg(w, "Daily History", "select app.business_date()::text as today, json_agg(coalesce(k.revenue, 0) order by g) as y from generate_series(app.business_date() - 364, app.business_date() - 1, interval '1 day') g left join analytics.daily_kpis k on k.day = g::date", (220, 100))
    code(w, "Fit and Forecast", HW_JS + LIT + r"""
const H = $json, y = (H.y || []).map(Number), today = H.today;
// Backtest: fit without the last 28 days and score the 28-day forecast against what happened.
const tr = y.slice(0, -28), te = y.slice(-28), B = best(tr), bf = ahead(B, tr, 28);
const errs = [], cover = []; bf.forEach((p, i) => { if (te[i] > 0) { errs.push(Math.abs(p.yhat - te[i]) / te[i]); cover.push(te[i] >= p.lo && te[i] <= p.hi); } });
const mape = errs.length ? errs.reduce((a, b) => a + b, 0) / errs.length : null;
const M = best(y), f = ahead(M, y, 14);
const day = k => { const d = new Date(today + 'T00:00:00Z'); d.setUTCDate(d.getUTCDate() + k); return d.toISOString().slice(0, 10); };
const rows = f.map((p, k) => `(${lit(today)}::date, ${lit(day(k))}::date, ${k + 1}, ${p.yhat}, ${p.lo}, ${p.hi}, 'holt_winters_weekly')`);
const detail = { alpha: M.a, beta: M.b, gamma: M.g, rmse: Math.round(M.rmse), backtest_points: errs.length, coverage: cover.length ? cover.filter(Boolean).length / cover.length : null };
const sql = `with x as (delete from analytics.forecasts where as_of = ${lit(today)}::date returning 1),
i as (insert into analytics.forecasts (as_of, target_date, horizon, yhat, lo, hi, method) values ${rows.join(', ')} returning 1)
insert into analytics.model_runs (model, metric, value, detail) select 'forecast', 'backtest_mape_28d', ${mape === null ? 'null' : Math.round(mape * 10000) / 10000}, ${jlit({ ...detail, mode: $('Forecast Now (other workflows)').isExecuted ? 'on_demand' : 'daily' })} from (select count(*) from i) c returning run_id`;
return [{ json: { today, forecast: f.map((p, k) => ({ day: day(k), ...p })), mape, ...detail, sql } }];
""", (440, 100))
    pg(w, "Save Forecast", "={{ $json.sql }}", (660, 100))
    code(w, "Forecast Out", "const f = $('Fit and Forecast').first().json;\nreturn [{ json: { today: f.today, mape: f.mape, alpha: f.alpha, beta: f.beta, gamma: f.gamma, coverage: f.coverage, forecast: f.forecast, total_14d: Math.round(f.forecast.reduce((a, p) => a + p.yhat, 0)) } }];", (880, 100))
    w.link("Every Morning 06:40", "Daily History"); w.link("Forecast Now (other workflows)", "Daily History")
    w.chain("Daily History", "Fit and Forecast", "Save Forecast", "Forecast Out")

    # ------------------------------------------------------------ 12 what-if
    w = WF("Basira 12 · What-If Simulator"); W["12"] = w
    webhook(w, "Scenario (website)", "POST", "basira-whatif", (0, 0))
    code(w, "Read Scenario", r"""
const b = $json.body || {}, clamp = (v, lo, hi) => Math.min(hi, Math.max(lo, Number(v) || 0));
const s = { price_pct: clamp(b.price_pct, -30, 30), discount_pct: clamp(b.discount_pct, 0, 30), retention_pct: clamp(b.retention_pct, 0, 50),
  country: String(b.country || '').replace(/[^A-Za-z .'-]/g, '').slice(0, 40), lang: b.lang === 'ar' ? 'ar' : 'en' };
return [{ json: s }];
""", (220, 0))
    pg(w, "Baseline", "=with d as (select app.business_date() as today), l as (select l.* from core.invoice_lines l, d where l.invoice_date > d.today - 90 and l.invoice_date <= d.today and l.line_type = 'product' and l.invoice_type = 'sale'{{ $json.country ? \" and l.country = '\" + $json.country.replace(/'/g, \"''\") + \"'\" : '' }})\nselect round(sum(line_amount)) as revenue_90d, sum(quantity) as units_90d, count(distinct invoice) as orders_90d, count(distinct customer_id) as customers_90d,\n (select value from analytics.model_runs where model = 'pricing' and metric = 'median_elasticity' order by at desc limit 1) as elasticity,\n (select sum(monetary) from analytics.churn_scores where segment = 'at_risk' and scored_at = (select max(scored_at) from analytics.churn_scores){{ $json.country ? \" and customer_id in (select customer_id from core.customers where country = '\" + $json.country.replace(/'/g, \"''\") + \"')\" : '' }}) as at_risk_value from l", (440, 0))
    code(w, "Simulate", NUM + r"""
// Constant-elasticity demand: units change by (1 + price change) ^ elasticity. Discounts act as a price cut on the share of orders that use them.
const s = $('Read Scenario').first().json, B = $json;
const e = Math.min(-0.5, Math.max(-2.5, num(B.elasticity, -1.2)));
const R = num(B.revenue_90d), U = num(B.units_90d), p = s.price_pct / 100, dsc = s.discount_pct / 100, share = 0.35;
const priceEff = Math.pow(1 + p, 1 + e) - 1;                                  // revenue change from the list price move
const discEff = share * (Math.pow(1 - dsc, 1 + e) - 1);                         // revenue change on orders that take the discount
const retained = num(B.at_risk_value) * (s.retention_pct / 100) / 4;           // a quarter of a year of at-risk spend kept
const newRev = R * (1 + priceEff) * (1 + discEff) + retained;
const units = U * Math.pow(1 + p, e) * (1 + share * (Math.pow(1 - dsc, e) - 1));
return [{ json: { scenario: s, elasticity: Math.round(e * 100) / 100, baseline: { revenue_90d: R, units_90d: U, orders_90d: num(B.orders_90d), at_risk_value: num(B.at_risk_value) },
  result: { revenue_90d: Math.round(newRev), revenue_change: Math.round(newRev - R), revenue_change_pct: R ? Math.round((newRev - R) / R * 1000) / 10 : 0, units_90d: Math.round(units),
    from_price: Math.round(R * priceEff), from_discount: Math.round(R * (1 + priceEff) * discEff), from_retention: Math.round(retained) } } }];
""", (660, 0))
    code(w, "Explain Request", GEM + r"""
const x = $json, lang = x.scenario.lang === 'ar' ? 'Arabic' : 'English';
const system = `You are Basira. In ${lang}, explain this what-if result to a shop owner in 3 short sentences, without any greeting: what moves revenue most, and one risk of the assumption. Use only the numbers given. Money is GBP.`;
return [{ json: { body: gem(system, JSON.stringify(x), false, 0.3) } }];
""", (880, 0))
    gemini(w, "Explain Scenario", (1100, 0))
    code(w, "Scenario Answer", TXT + "const x = $('Simulate').first().json;\nreturn [{ json: { ...x, explanation: text($json) || '' } }];", (1320, 0))
    respond_json(w, "Send Scenario", (1540, 0))
    w.chain("Scenario (website)", "Read Scenario", "Baseline", "Simulate", "Explain Request", "Explain Scenario", "Scenario Answer", "Send Scenario")

    # ------------------------------------------------------------ 13 pricing
    w = WF("Basira 13 · Price Optimizer (needs approval)"); W["13"] = w
    schedule(w, "Every Sunday 08:30", (0, 0), field="weeks", triggerAtDay=[0], triggerAtHour=8, triggerAtMinute=30)
    pg(w, "Weekly Prices", PRICE_SQL, (220, 0))
    code(w, "Recommend Prices", EL_JS + NUM + LIT + r"""
// Wholesale buyers get volume prices, which makes demand look more price-sensitive than it is,
// so elasticities are clamped and every change is capped and sent for approval.
const items = $input.all().map(i => i.json).filter(p => p.stock_code);
const cap = 0.10, recs = [], est = [];
for (const p of items) { const r = elasticity(p.weeks || []); if (!r) continue;
  let e = r.e, why;
  if (r.r2 >= 0.2 && r.n >= 20) { est.push(e); why = `Weekly sales move ${Math.abs(e).toFixed(1)}% for each 1% price change (R² ${r.r2.toFixed(2)}, ${r.n} weeks)`; }
  else if (r.r2 < 0.1 && r.n >= 26 && r.spread >= 0.05) { e = -0.3; why = `Sales barely react to price changes (R² ${r.r2.toFixed(2)}, ${r.n} weeks)`; }
  else continue;
  const ec = Math.max(-2.5, Math.min(-0.3, e));
  const change = ec < -1.2 ? -0.05 : ec > -0.8 ? (ec > -0.5 ? cap : 0.05) : 0;
  if (!change) continue;
  const gain = num(p.weekly_revenue) * 13 * (Math.pow(1 + change, 1 + ec) - 1);
  if (gain > 50) recs.push({ stock_code: p.stock_code, item: p.description, list_price: num(p.list_price), new_price: Math.round(num(p.list_price) * (1 + change) * 100) / 100,
    change_pct: change * 100, elasticity: Math.round(ec * 100) / 100, quarterly_gain: Math.round(gain), why }); }
recs.sort((a, b) => b.quarterly_gain - a.quarterly_gain);
const top = recs.slice(0, 8), med = est.length ? est.sort((a, b) => a - b)[est.length >> 1] : null;
const total = top.reduce((a, r) => a + r.quarterly_gain, 0);
let sql = `insert into analytics.model_runs (model, metric, value, detail) values ('pricing', 'median_elasticity', ${med === null ? 'null' : Math.round(med * 1000) / 1000}, ${jlit({ products: items.length, estimates: est.length })})`;
if (top.length) sql = `with m as (${sql} returning 1)
insert into app.decisions (kind, title, payload, token, expires_at) select 'price_change', ${lit(`Change ${top.length} list prices (about ${gbp(total)} more per quarter)`)}, ${jlit({ items: top, quarterly_gain: total })},
  md5(random()::text || clock_timestamp()::text), now() + interval '72 hours' from (select count(*) from m) c returning decision_id, token`;
return [{ json: { recs: top, total, median: med, sql, has: top.length > 0 } }];
""", (440, 0))
    pg(w, "Save Proposal", "={{ $json.sql }}", (660, 0))
    iff(w, "Any Proposal?", "={{ $('Recommend Prices').first().json.has }}", (880, 0))
    settings(w, "Settings", (1100, -100))
    code(w, "Pricing Message", S() + NUM + MAIL + r"""
const x = $('Recommend Prices').first().json, d = $('Save Proposal').first().json, link = `${S.webhook_base}/basira-decision?token=${d.token}`;
const html = mail('Price changes waiting for approval', `<p>Basira estimated how weekly sales react to price for the 60 best sellers. These ${x.recs.length} changes could add about <b>${gbp(x.total)}</b> per quarter.</p>`
  + table(['Product', 'Now', 'Proposed', 'Change', 'Gain / quarter'], x.recs.map(r => [r.item, '£' + r.list_price.toFixed(2), '£' + r.new_price.toFixed(2), (r.change_pct > 0 ? '+' : '') + r.change_pct + '%', gbp(r.quarterly_gain)]))
  + `<p style="color:#8a8f98">Wholesale volume pricing makes demand look more sensitive than it is, so changes are capped at 10%.</p><p><a href="${link}" style="background:#0f2a2e;color:#f4efe3;padding:10px 16px;border-radius:6px;text-decoration:none">Review and decide</a></p>`);
return [{ json: { email: S.owner_email, chat: S.telegram_chat_id, subject: `Basira · approve ${x.recs.length} price changes?`, html, tg: `<b>Basira pricing</b>\n${x.recs.length} price changes, about ${gbp(x.total)} more per quarter.\nDecide: ${link}` } }];
""", (1320, -100))
    notify(w, "Pricing", 1540, -100, "Pricing Message")
    w.chain("Every Sunday 08:30", "Weekly Prices", "Recommend Prices", "Save Proposal", "Any Proposal?"); w.link("Any Proposal?", "Settings", 0); w.chain("Settings", "Pricing Message")

    # ------------------------------------------------------------ 14 risk radar
    w = WF("Basira 14 · Risk Radar"); W["14"] = w
    schedule(w, "Every Morning 08:40", (0, 0), field="days", triggerAtHour=8, triggerAtMinute=40)
    webhook(w, "Risks (website)", "GET", "basira-risks", (0, 200))
    pg(w, "Previous Risks", "select risk_key, severity from analytics.risks", (220, 0), executeOnce=True)
    pg(w, "Score Risks", RISK_SQL, (440, 0), executeOnce=True)
    code(w, "Compare Risks", LIT + NUM + r"""
const before = Object.fromEntries($('Previous Risks').all().map(i => [i.json.risk_key, i.json.severity]));
const rank = { low: 0, medium: 1, high: 2, critical: 3 };
const fmt = r => r.unit === 'count' ? String(num(r.value)) : (num(r.value) * 100).toFixed(1) + '% ' + r.unit;
const now = $input.all().map(i => i.json).filter(r => r.risk_key);
const up = now.filter(r => rank[r.severity] > rank[before[r.risk_key] ?? 'low'] && r.severity !== 'low');
const sql = 'insert into analytics.risks (risk_key, title, severity, score, detail, updated_at) values ' + now.map(r => `(${lit(r.risk_key)}, ${lit(r.title)}, ${lit(r.severity)}, ${num(r.score)}, ${lit(fmt(r))}, now())`).join(', ')
  + ' on conflict (risk_key) do update set title = excluded.title, severity = excluded.severity, score = excluded.score, detail = excluded.detail, updated_at = now()'
  + (up.length ? `; insert into app.incidents (kind, title, severity, detail) values ` + up.map(r => `('risk', ${lit(r.title + ' is now ' + r.severity)}, ${lit(r.severity)}, ${jlit(r)})`).join(', ') : '');
return [{ json: { sql, up, risks: now.map(r => ({ ...r, detail: fmt(r) })) } }];
""", (660, 0))
    pg(w, "Save Risks", "={{ $json.sql }}", (880, 0))
    iff(w, "Risk Escalated?", "={{ $('Compare Risks').first().json.up.length > 0 }}", (1100, 0))
    settings(w, "Settings", (1320, -100))
    code(w, "Risk Message", S() + MAIL + r"""
const x = $('Compare Risks').first().json;
const html = mail('Risk radar: something got worse', table(['Risk', 'Level', 'Reading'], x.up.map(r => [r.title, r.severity, r.detail || ''])) + '<p>Full radar:</p>' + table(['Risk', 'Level', 'Score'], x.risks.map(r => [r.title, r.severity, r.score])));
return [{ json: { email: S.owner_email, chat: S.telegram_chat_id, subject: `Basira · ${x.up.length} risk(s) escalated`, html, tg: '<b>Basira risk radar</b>\n' + x.up.map(r => `• ${r.title}: ${r.severity}`).join('\n') } }];
""", (1540, -100))
    notify(w, "Risk", 1760, -100, "Risk Message")
    pg(w, "Current Risks", "select risk_key, title, severity, score, detail, updated_at from analytics.risks order by score desc", (220, 200))
    code(w, "Risks Out", "return [{ json: { risks: $input.all().map(i => i.json) } }];", (440, 200))
    respond_json(w, "Send Risks", (660, 200))
    w.chain("Every Morning 08:40", "Previous Risks", "Score Risks", "Compare Risks", "Save Risks", "Risk Escalated?"); w.link("Risk Escalated?", "Settings", 0); w.chain("Settings", "Risk Message")
    w.chain("Risks (website)", "Current Risks", "Risks Out", "Send Risks")

    # ------------------------------------------------------------ 15 root cause
    w = WF("Basira 15 · Root Cause Analyst"); W["15"] = w
    sub_trigger(w, "Explain (other workflows)", ["metric", "day"], (0, 0))
    webhook(w, "Explain (website)", "GET", "basira-why", (0, 200))
    code(w, "Read Request", r"""
const src = $json.query || $json, metric = String(src.metric || 'revenue').replace(/[^a-z_]/g, '').slice(0, 30) || 'revenue';
const day = /^\d{4}-\d{2}-\d{2}$/.test(String(src.day || '')) ? String(src.day) : '';
return [{ json: { metric, day, web: !!$json.query } }];
""", (220, 100))
    pg(w, "Break Down the Day", "=" + RC_SQL.replace("DAYX::date", "{{ $json.day ? \"'\" + $json.day + \"'::date\" : \"(select max(day) from analytics.daily_kpis where day < app.business_date() and orders > 0)\" }}"), (440, 100))
    code(w, "Explain Request", GEM + r"""
const r = $('Read Request').first().json, D = $json;
const system = 'You are Basira, a root-cause analyst for a UK online gift retailer. Each list compares the day with the average of the same weekday over the previous 8 weeks. In 2 to 3 plain-English sentences, say which drivers explain the change in the named metric. Name countries, products or a single large order when they dominate. Use only these numbers; money is GBP.';
return [{ json: { body: gem(system, JSON.stringify({ metric: r.metric, ...D }), false, 0.2) } }];
""", (660, 100))
    gemini(w, "Find the Cause", (880, 100))
    code(w, "Cause", TXT + LIT + r"""
const r = $('Read Request').first().json, D = $('Break Down the Day').first().json, why = text($json) || 'No clear single driver was found.';
return [{ json: { metric: r.metric, day: D.day, explanation: why, drivers: D,
  sql: `update analytics.anomaly_alerts set explanation = ${lit(why)} where day = ${lit(D.day)}::date and metric = ${lit(r.metric)}` } }];
""", (1100, 100))
    pg(w, "Save Explanation", "={{ $json.sql }}", (1320, 100))
    code(w, "Cause Out", "const c = $('Cause').first().json;\nreturn [{ json: { metric: c.metric, day: c.day, explanation: c.explanation, drivers: c.drivers } }];", (1540, 100))
    iff(w, "From Website?", "={{ $('Read Request').first().json.web }}", (1760, 100))
    respond_json(w, "Send Cause", (1980, 0))
    w.link("Explain (other workflows)", "Read Request"); w.link("Explain (website)", "Read Request")
    w.chain("Read Request", "Break Down the Day", "Explain Request", "Find the Cause", "Cause", "Save Explanation", "Cause Out", "From Website?"); w.link("From Website?", "Send Cause", 0)
    code(w, "Return Cause", "return [$('Cause Out').first()];", (1980, 200)); w.link("From Website?", "Return Cause", 1)
    return W
