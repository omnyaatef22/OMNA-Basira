"""Generate the Basira n8n workflows. usage: build.py <out_dir> <repo_sha>"""
import json, sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from n8nlib import *

OUT, SHA = sys.argv[1], sys.argv[2]; os.makedirs(OUT, exist_ok=True)
RAW = f"https://raw.githubusercontent.com/omnyaatef22/OMNA-Basira/{SHA}/"
W = {}
def pg(w, name, sql, pos, **extra):
    """Postgres 'execute query' node."""
    n = w.add(name, "n8n-nodes-base.postgres", 2.6, {"operation": "executeQuery", "query": sql, "options": {}}, pos, **{**RETRY, **extra})
    w.nodes[-1]["credentials"] = {"postgres": {"id": "YOUR_POSTGRES_CREDENTIAL_ID", "name": "Basira Postgres"}}
    return n

# ---------------------------------------------------------------- 0 · setup & data load
w = WF("Basira 0 · Setup & Data Load"); W["setup"] = w
w.add("Run Setup", "n8n-nodes-base.manualTrigger", 1, {}, (0, 0))
http_get(w, "Get Schema", f"={RAW}sql/schema.sql", (220, 0), onError="stopWorkflow")
w.nodes[-1]["parameters"]["options"] = {"response": {"response": {"responseFormat": "text"}}}
pg(w, "Create Schema", "={{ $json.data }}", (440, 0))
http_get(w, "Get KPI Builder", f"={RAW}sql/kpis.sql", (660, 0), executeOnce=True, onError="stopWorkflow")
w.nodes[-1]["parameters"]["options"] = {"response": {"response": {"responseFormat": "text"}}}
pg(w, "Create KPI Builder", "={{ $json.data }}", (880, 0))
pg(w, "Empty Tables", "truncate core.invoice_lines, core.products, core.customers restart identity; select 'ok' as status;", (1100, 0), executeOnce=True)
code(w, "Files To Load", f"""
// One item per CSV chunk in the repo: products, customers, then 52 chunks of 20,000 invoice lines.
const files = [['products.csv', 'products'], ['customers.csv', 'customers']];
for (let i = 0; i < 52; i++) files.push(['lines_' + String(i).padStart(3, '0') + '.csv', 'lines']);
return files.map(([file, kind]) => ({{ json: {{ url: '{RAW}data/' + file, file, kind }} }}));
""", (1320, 0), executeOnce=True)
w.add("One File At A Time", "n8n-nodes-base.splitInBatches", 3, {"batchSize": 1, "options": {}}, (1540, 0))
w.add("Download Chunk", "n8n-nodes-base.httpRequest", 4.2, {"url": "={{ $json.url }}", "options": {"response": {"response": {"responseFormat": "text"}}}}, (1760, 100), **RETRY)
code(w, "Build Insert", r"""
// Turns the CSV text into one INSERT. Rows travel as JSON inside a dollar-quoted literal, so no value is ever spliced into SQL.
const kind = $('One File At A Time').first().json.kind, text = String($json.data || '');
const parse = line => { const out = []; let cur = '', q = false; for (let i = 0; i < line.length; i++) { const c = line[i];
  if (q) { if (c === '"' && line[i + 1] === '"') { cur += '"'; i++; } else if (c === '"') q = false; else cur += c; }
  else if (c === '"') q = true; else if (c === ',') { out.push(cur); cur = ''; } else cur += c; } out.push(cur); return out; };
const rows = text.split('\n').filter(l => l.trim()).map(parse);
const n = v => v === '' ? null : Number(v);
let json, sql;
if (kind === 'products') { json = rows.map(r => ({ s: r[0], d: r[1], p: n(r[2]) }));
  sql = `insert into core.products (stock_code, description, list_price) select s, d, p from json_to_recordset($J$${JSON.stringify(json)}$J$::json) as x(s text, d text, p numeric)`; }
else if (kind === 'customers') { json = rows.map(r => ({ c: n(r[0]), k: r[1], f: r[2] }));
  sql = `insert into core.customers (customer_id, country, first_seen) select c, k, f from json_to_recordset($J$${JSON.stringify(json)}$J$::json) as x(c int, k text, f date)`; }
else { json = rows.map(r => ({ i: r[0], s: r[1], q: n(r[2]), u: n(r[3]), a: n(r[4]), t: r[5], c: n(r[6]), k: r[7], l: r[8], v: r[9] }));
  sql = `insert into core.invoice_lines (invoice, stock_code, quantity, unit_price, line_amount, invoice_ts, customer_id, country, line_type, invoice_type)
    select i, s, q, u, a, t, c, k, l, v from json_to_recordset($J$${JSON.stringify(json)}$J$::json) as x(i text, s text, q int, u numeric, a numeric, t timestamp, c int, k text, l text, v text)`; }
if (JSON.stringify(json).includes('$J$')) throw new Error('Unexpected $J$ in the data');
return [{ json: { sql: sql + '; select ' + rows.length + ' as rows', rows: rows.length } }];
""", (1980, 100))
pg(w, "Insert Rows", "={{ $json.sql }}", (2200, 100))
pg(w, "Build Daily KPIs", "select analytics.refresh_daily_kpis() as days; analyze core.invoice_lines; select count(*) as lines, min(invoice_date) as first_day, max(invoice_date) as last_day, pg_size_pretty(pg_database_size(current_database())) as db_size from core.invoice_lines;", (1760, -120), executeOnce=True)
w.chain("Run Setup", "Get Schema", "Create Schema", "Get KPI Builder", "Create KPI Builder", "Empty Tables", "Files To Load", "One File At A Time")
w.link("One File At A Time", "Build Daily KPIs", 0); w.link("One File At A Time", "Download Chunk", 1)
w.chain("Download Chunk", "Build Insert", "Insert Rows", "One File At A Time")
http_get(w, "Get Settings & Tests", f"={RAW}sql/seed.sql", (1980, -120), executeOnce=True, onError="stopWorkflow")
w.nodes[-1]["parameters"]["options"]["response"] = {"response": {"responseFormat": "text"}}
pg(w, "Add Settings & Tests", "={{ $json.data }}", (2200, -120), executeOnce=True)
w.chain("Build Daily KPIs", "Get Settings & Tests", "Add Settings & Tests")

FILES = {"setup": "basira-00-setup-data-load.json"}
for k, wf in W.items():
    j = wf.json()
    if k == "setup": j["settings"].update({"saveDataSuccessExecution": "none", "saveManualExecutions": False})
    json.dump(j, open(os.path.join(OUT, FILES[k]), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print({k: len(v.nodes) for k, v in W.items()})
