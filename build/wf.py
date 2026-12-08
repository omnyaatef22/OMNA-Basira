"""Basira workflow helpers on top of the shared OMNA generator."""
import json, sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from n8nlib import WF, code, iff, gmail, telegram, webhook, respond_json, respond_html, http_gemini, nid, RETRY

PG = {"postgres": {"id": "YOUR_POSTGRES_CREDENTIAL_ID", "name": "Basira Postgres"}}
TZ = "Africa/Cairo"

def pg(w, name, sql, pos, **extra):
    """Postgres query node. sql may be an n8n expression (starting with '=')."""
    extra.setdefault("alwaysOutputData", True)
    n = w.add(name, "n8n-nodes-base.postgres", 2.6, {"operation": "executeQuery", "query": sql, "options": {}}, pos, **{**RETRY, **extra})
    w.nodes[-1]["credentials"] = PG
    return n

def settings(w, name, pos):
    return pg(w, name, "select key, value from app.settings", pos, executeOnce=True)

def S(node="Settings"):
    return f"const S = Object.fromEntries($('{node}').all().map(i => [i.json.key, i.json.value]));\n"

# JS helpers shared by Code nodes.
# lit(): a value as a dollar-quoted SQL literal. Dollar signs are swapped for a look-alike so no value can close the quote.
LIT = r"""const lit = v => v === null || v === undefined ? 'null' : '$T$' + String(v).replace(/\$/g, '＄') + '$T$';
const jlit = v => lit(JSON.stringify(v ?? null)) + '::jsonb';
"""
# gem(): a Gemini request body. text(): the text of a Gemini reply. pj(): parse JSON out of a reply.
GEM = r"""const gem = (system, user, json = true, temperature = 0.2) => ({ systemInstruction: { parts: [{ text: system }] },
  contents: [{ role: 'user', parts: [{ text: user }] }], generationConfig: { temperature, ...(json ? { responseMimeType: 'application/json' } : {}) } });
"""
TXT = r"""const text = r => (r?.candidates?.[0]?.content?.parts || []).map(p => p.text || '').join('').trim();
const pj = s => { try { return JSON.parse(String(s).replace(/^```(json)?|```$/g, '').trim()); } catch (e) { return null; } };
"""
NUM = "const num = (v, d = 0) => { const n = Number(v); return Number.isFinite(n) ? n : d; };\nconst gbp = v => '£' + Math.round(num(v)).toLocaleString('en-GB');\n"

def gemini(w, name, pos, model="gemini-2.5-flash"):
    return http_gemini(w, name, pos, model=model)

def schedule(w, name, pos, **rule):
    return w.add(name, "n8n-nodes-base.scheduleTrigger", 1.3, {"rule": {"interval": [rule]}}, pos)

def sub_trigger(w, name, inputs, pos):
    return w.add(name, "n8n-nodes-base.executeWorkflowTrigger", 1.1, {"workflowInputs": {"values": [{"name": i} for i in inputs]}}, pos)

def call(w, name, key, vals, pos, each=False):
    schema = [{"id": k, "displayName": k, "required": False, "defaultMatch": False, "display": True, "type": "string", "canBeUsedToMatch": True, "removed": False} for k in vals]
    return w.add(name, "n8n-nodes-base.executeWorkflow", 1.3, {
        "workflowId": {"__rl": True, "value": f"YOUR_{key.upper()}_WORKFLOW_ID", "mode": "id"},
        "workflowInputs": {"mappingMode": "defineBelow", "value": vals, "matchingColumns": [], "schema": schema, "attemptToConvertTypes": False, "convertFieldsToString": True},
        "mode": "each" if each else "once", "options": {"waitForSubWorkflow": True}}, pos, onError="continueRegularOutput")

def notify(w, prefix, x, y, src):
    """Email to owner_email and, when telegram_chat_id is set, a Telegram message. src is a Code node producing {subject, html, tg, chat, email}."""
    gmail(w, f"{prefix} Email", f"={{{{ $('{src}').first().json.email }}}}", f"={{{{ $('{src}').first().json.subject }}}}", f"={{{{ $('{src}').first().json.html }}}}", (x, y), executeOnce=True)
    iff(w, f"{prefix} Telegram Set?", f"={{{{ !!$('{src}').first().json.chat && !!$('{src}').first().json.tg }}}}", (x + 220, y))
    telegram(w, f"{prefix} Telegram", f"={{{{ $('{src}').first().json.chat }}}}", f"={{{{ $('{src}').first().json.tg }}}}", (x + 440, y - 20))
    w.link(src, f"{prefix} Email"); w.link(f"{prefix} Email", f"{prefix} Telegram Set?"); w.link(f"{prefix} Telegram Set?", f"{prefix} Telegram", 0)
    return f"{prefix} Telegram Set?"

# Email page shell used by every report.
MAIL = r"""const esc = s => String(s ?? '').replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
const mail = (title, body) => `<div style="font-family:Segoe UI,Arial,sans-serif;max-width:640px;margin:auto;color:#1d2433">
<div style="background:#0f2a2e;color:#f4efe3;padding:18px 22px;border-radius:10px 10px 0 0"><div style="font-size:12px;letter-spacing:2px;color:#e7b65b">BASIRA · بصيرة</div>
<div style="font-size:20px;font-weight:600;margin-top:4px">${esc(title)}</div></div>
<div style="border:1px solid #e4dfd2;border-top:0;padding:18px 22px;border-radius:0 0 10px 10px;line-height:1.55">${body}</div>
<div style="font-size:11px;color:#8a8f98;margin-top:10px;text-align:center">Basira replays the UCI Online Retail II dataset (CC BY 4.0, Chen 2012) on a business clock. OMNA Automation Studio portfolio project.</div></div>`;
const table = (cols, rows) => `<table style="border-collapse:collapse;width:100%;font-size:13px"><tr>${cols.map(c => `<th style="text-align:left;border-bottom:2px solid #0f2a2e;padding:5px">${esc(c)}</th>`).join('')}</tr>${rows.map(r => `<tr>${r.map(v => `<td style="border-bottom:1px solid #eee;padding:5px">${esc(v)}</td>`).join('')}</tr>`).join('')}</table>`;
"""
