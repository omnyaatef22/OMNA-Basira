"""Shared helpers for generating OMNA n8n workflows as JSON (used by every new project)."""
import json, uuid

CRED_ALL = {
    "sheets": {"googleSheetsOAuth2Api": {"id": "EZeWxYp8nE8a7Rdb", "name": "Google Sheets account"}},
    "gmail": {"gmailOAuth2": {"id": "q8A4kCzHjFm8gzaJ", "name": "Gmail account"}},
    "gemini": {"googlePalmApi": {"id": "7MrqXpZUO9ajMdYy", "name": "Google Gemini(PaLM) Api account"}},
    "telegram": {"telegramApi": {"id": "tJcBwsJRkbLG5HzE", "name": "Telegram account"}},
    "postgres": {"postgres": {"id": "YOUR_POSTGRES_CREDENTIAL_ID", "name": "Basira Postgres"}},
}
CFG = {"sid": "YOUR_SPREADSHEET_ID", "ids": {}, "origin": "https://omnyaatef22.github.io", "errors_key": "errors"}

def creds(kind, with_ids=False):
    c = json.loads(json.dumps(CRED_ALL[kind]))
    if not with_ids:
        for v in c.values(): v.pop("id", None)
    return c

def nid(): return str(uuid.uuid4())

class WF:
    def __init__(self, name, error_wf=True):
        self.name, self.nodes, self.conn, self.error_wf = name, [], {}, error_wf
    def add(self, name, typ, ver, params, pos, cred=None, **extra):
        n = {"parameters": params, "id": nid(), "name": name, "type": typ, "typeVersion": ver, "position": list(pos)}
        if cred: n["credentials"] = creds(cred)
        if typ.endswith(".webhook") or typ.endswith(".formTrigger"): n["webhookId"] = nid()
        n.update(extra); self.nodes.append(n); return name
    def link(self, a, b, out=0, inp=0):
        self.conn.setdefault(a, {"main": []}); m = self.conn[a]["main"]
        while len(m) <= out: m.append([])
        m[out].append({"node": b, "type": "main", "index": inp})
    def chain(self, *names):
        for a, b in zip(names, names[1:]): self.link(a, b)
    def json(self):
        st = {"executionOrder": "v1", "timezone": "Africa/Cairo", "callerPolicy": "workflowsFromSameOwner"}
        return {"name": self.name, "nodes": self.nodes, "connections": self.conn, "settings": st, "pinData": {}}

def sheet(tab): return {"__rl": True, "value": tab, "mode": "name"}
def doc(): return {"__rl": True, "value": CFG["sid"], "mode": "id"}
RETRY = {"retryOnFail": True, "maxTries": 5, "waitBetweenTries": 5000}   # rides out Google Sheets' per-minute quota
def read(w, name, tab, pos, once=False):
    extra = {"alwaysOutputData": True, **RETRY}
    if once: extra["executeOnce"] = True
    return w.add(name, "n8n-nodes-base.googleSheets", 4.7, {"documentId": doc(), "sheetName": sheet(tab), "options": {}}, pos, "sheets", **extra)
def append(w, name, tab, pos, **extra):
    return w.add(name, "n8n-nodes-base.googleSheets", 4.7, {"operation": "append", "documentId": doc(), "sheetName": sheet(tab),
        "columns": {"mappingMode": "autoMapInputData", "value": {}, "matchingColumns": [], "schema": [], "attemptToConvertTypes": False, "convertFieldsToString": True},
        "options": {"useAppend": True}}, pos, "sheets", **{**RETRY, **extra})
def upsert(w, name, tab, key, pos, **extra):
    return w.add(name, "n8n-nodes-base.googleSheets", 4.7, {"operation": "appendOrUpdate", "documentId": doc(), "sheetName": sheet(tab),
        "columns": {"mappingMode": "autoMapInputData", "value": {}, "matchingColumns": [key], "schema": [], "attemptToConvertTypes": False, "convertFieldsToString": True},
        "options": {}}, pos, "sheets", **{**RETRY, **extra})
def code(w, name, js, pos, **extra): return w.add(name, "n8n-nodes-base.code", 2, {"jsCode": js.strip()}, pos, **extra)
def iff(w, name, expr, pos):
    return w.add(name, "n8n-nodes-base.if", 2.3, {"conditions": {"options": {"caseSensitive": True, "leftValue": "", "typeValidation": "loose", "version": 3},
        "conditions": [{"id": nid(), "leftValue": expr, "rightValue": "", "operator": {"type": "boolean", "operation": "true", "singleValue": True}}], "combinator": "and"}, "options": {}}, pos)
def gmail(w, name, to, subject, html, pos, **extra):
    extra.setdefault("onError", "continueRegularOutput")
    return w.add(name, "n8n-nodes-base.gmail", 2.1, {"sendTo": to, "subject": subject, "emailType": "html", "message": html, "options": {"appendAttribution": False}}, pos, "gmail", **extra)
def telegram(w, name, chat, text, pos, buttons=None, **extra):
    extra.setdefault("onError", "continueRegularOutput")
    p = {"chatId": chat, "text": text, "additionalFields": {"appendAttribution": False, "parse_mode": "HTML"}}
    if buttons:
        p["replyMarkup"] = "inlineKeyboard"
        p["inlineKeyboard"] = {"rows": [{"row": {"buttons": [{"text": t, "additionalFields": {"url": u}} for t, u in buttons]}}]}
    return w.add(name, "n8n-nodes-base.telegram", 1.2, p, pos, "telegram", **extra)
def webhook(w, name, method, path, pos, cors=True):
    return w.add(name, "n8n-nodes-base.webhook", 2, {"httpMethod": method, "path": path, "responseMode": "responseNode",
        "options": {"allowedOrigins": CFG["origin"]} if cors else {}}, pos)
def respond_json(w, name, pos):
    return w.add(name, "n8n-nodes-base.respondToWebhook", 1.1, {"respondWith": "json", "responseBody": "={{ $json }}",
        "options": {"responseHeaders": {"entries": [{"name": "Cache-Control", "value": "no-store"}]}}}, pos)
def respond_html(w, name, pos):
    return w.add(name, "n8n-nodes-base.respondToWebhook", 1.1, {"respondWith": "text", "responseBody": "={{ $json.html }}",
        "options": {"responseHeaders": {"entries": [{"name": "Content-Type", "value": "text/html; charset=utf-8"}, {"name": "Cache-Control", "value": "no-store"}]}}}, pos)
def http_gemini(w, name, pos, body_expr="={{ JSON.stringify($json.body) }}", model="gemini-2.5-flash"):
    return w.add(name, "n8n-nodes-base.httpRequest", 4.2, {"method": "POST",
        "url": f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
        "authentication": "predefinedCredentialType", "nodeCredentialType": "googlePalmApi", "sendBody": True, "specifyBody": "json",
        "jsonBody": body_expr, "options": {"timeout": 120000}}, pos, "gemini", retryOnFail=True, maxTries=3, waitBetweenTries=4000, onError="continueRegularOutput")
def http_get(w, name, url, pos, headers=None, **extra):
    p = {"method": "GET", "url": url, "options": {"timeout": 20000}}
    if headers:
        p["sendHeaders"] = True; p["headerParameters"] = {"parameters": [{"name": k, "value": v} for k, v in headers.items()]}
    extra.setdefault("onError", "continueRegularOutput")
    return w.add(name, "n8n-nodes-base.httpRequest", 4.2, p, pos, **extra)
def call_wf(w, name, key, vals, pos):
    schema = [{"id": k, "displayName": k, "required": False, "defaultMatch": False, "display": True, "type": "string", "canBeUsedToMatch": True, "removed": False} for k in vals]
    return w.add(name, "n8n-nodes-base.executeWorkflow", 1.3, {
        "workflowId": {"__rl": True, "value": f"YOUR_{key.upper()}_WORKFLOW_ID", "mode": "id"},
        "workflowInputs": {"mappingMode": "defineBelow", "value": vals, "matchingColumns": [], "schema": schema, "attemptToConvertTypes": False, "convertFieldsToString": True},
        "mode": "once", "options": {"waitForSubWorkflow": True}}, pos)
def settings_js(node="Read Settings"):
    return f"const S = Object.fromEntries($('{node}').all().map(i => [String(i.json.key || '').trim(), String(i.json.value ?? '').trim()]).filter(r => r[0]));"
def setup_workflow(name, title, tabs, seed_js, extra_settings=()):
    """Manual workflow: reads the Gmail address, creates the spreadsheet with tabs and headers, then runs seed_js to add starting rows.
    seed_js must define `rows`, an object {tab: [[...], ...]} of values to append below the headers. `email` is available."""
    w = WF(name, error_wf=False)
    w.add("Run Setup", "n8n-nodes-base.manualTrigger", 1, {}, (0, 0))
    w.add("Get Gmail Address", "n8n-nodes-base.httpRequest", 4.2, {"method": "GET", "url": "https://gmail.googleapis.com/gmail/v1/users/me/profile",
        "authentication": "predefinedCredentialType", "nodeCredentialType": "gmailOAuth2", "options": {}}, (220, 0), "gmail", onError="continueRegularOutput")
    w.add("Create Spreadsheet", "n8n-nodes-base.httpRequest", 4.2, {"method": "POST", "url": "https://sheets.googleapis.com/v4/spreadsheets",
        "authentication": "predefinedCredentialType", "nodeCredentialType": "googleSheetsOAuth2Api", "sendBody": True, "specifyBody": "json",
        "jsonBody": json.dumps({"properties": {"title": title, "timeZone": "Africa/Cairo"},
                                "sheets": [{"properties": {"title": t, "gridProperties": {"frozenRowCount": 1}}} for t in tabs]}), "options": {}}, (440, 0), "sheets")
    code(w, "Build Starting Data", f"""
// Header rows for every tab plus the starting data.
const TABS = {json.dumps(tabs)};
const email = $('Get Gmail Address').first().json.emailAddress || 'omnya22@outlook.com';
const now = $now.setZone('Africa/Cairo');
const rnd = n => Array.from({{ length: n }}, () => 'ABCDEFGHJKLMNPQRSTUVWXYZ23456789'[Math.floor(Math.random() * 32)]).join('');
{seed_js}
const data = Object.entries(TABS).map(([t, cols]) => ({{ range: t + '!A1', values: [cols] }}));
for (const [t, vals] of Object.entries(rows)) if (vals.length) data.push({{ range: t + '!A2', values: vals }});
const sheet = $('Create Spreadsheet').first().json;
return [{{ json: {{ spreadsheetId: sheet.spreadsheetId, url: sheet.spreadsheetUrl, body: {{ valueInputOption: 'RAW', data }} }} }}];
""", (660, 0))
    w.add("Fill Tabs", "n8n-nodes-base.httpRequest", 4.2, {"method": "POST",
        "url": "={{ 'https://sheets.googleapis.com/v4/spreadsheets/' + $json.spreadsheetId + '/values:batchUpdate' }}",
        "authentication": "predefinedCredentialType", "nodeCredentialType": "googleSheetsOAuth2Api", "sendBody": True, "specifyBody": "json",
        "jsonBody": "={{ JSON.stringify($json.body) }}", "options": {}}, (880, 0), "sheets")
    code(w, "Spreadsheet Ready", "return [{ json: { spreadsheetId: $('Build Starting Data').first().json.spreadsheetId, url: $('Build Starting Data').first().json.url } }];", (1100, 0))
    w.chain("Run Setup", "Get Gmail Address", "Create Spreadsheet", "Build Starting Data", "Fill Tabs", "Spreadsheet Ready")
    return w
def error_branch(w, prefix, y, read_settings_name="Alert Settings", email_key="dispatcher_email"):
    w.add(f"When Any {prefix} Workflow Fails", "n8n-nodes-base.errorTrigger", 1, {}, (0, y))
    code(w, "Error Row", "const e = $json.execution || {}, wf = $json.workflow || {};\nreturn [{ json: { time: $now.setZone('Africa/Cairo').toFormat('yyyy-MM-dd HH:mm'), workflow: wf.name || '', node: e.lastNodeExecuted || '', message: String(e.error?.message || 'Unknown error').slice(0, 500) } }];", (220, y))
    append(w, "Log Error", "Errors", (440, y))
    read(w, read_settings_name, "Settings", (660, y), once=True)
    gmail(w, "Email Error", f"={{{{ $('{read_settings_name}').all().map(i => i.json).find(r => r.key === '{email_key}')?.value }}}}",
          f"={{{{ '⚠️ {prefix} error in ' + $('Error Row').first().json.workflow }}}}",
          "={{ '<p><b>Node:</b> ' + $('Error Row').first().json.node + '</p><p>' + $('Error Row').first().json.message.replace(/</g,'&lt;') + '</p>' }}", (880, y), executeOnce=True)
    w.chain(f"When Any {prefix} Workflow Fails", "Error Row", "Log Error", read_settings_name, "Email Error")
