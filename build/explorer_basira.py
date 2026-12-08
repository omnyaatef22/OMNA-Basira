"""Generic builder for the OMNA workflow-explorer JSON: explorer.py <repo> <prefix> <project label> <desc.json> <out.json>"""
import json, glob, re, os, sys
root, prefix, label, descf, outname = sys.argv[1:6]
DESC = json.load(open(descf))
out = {"base": "https://zesty-charting-overflow.ngrok-free.dev/", "projects": {label: []}}
for f in sorted(glob.glob(os.path.join(root, prefix + "-[0-9][0-9]-*.json"))):
    w = json.load(open(f)); nodes = []
    for n in w["nodes"]:
        t = n["type"].split(".")[-1]; p = n["parameters"]; d = ""
        if t == "code":
            m = re.match(r"\s*//\s*(.+)", p.get("jsCode", "")); d = m.group(1).strip() if m else ""
        elif t == "googleSheets":
            d = (p.get("operation") or "read") + " " + str(p.get("sheetName", {}).get("value", ""))
        elif t == "httpRequest":
            u = p.get("url", ""); d = ("Gemini 2.5 Flash" if "generativelanguage" in u else "OpenStreetMap geocoding" if "nominatim" in u else
                                     "Google Sheets API" if "sheets.googleapis" in u else "Downloads a file" if u.startswith("={{") else "Downloads " + u.split("/")[-1] if "raw.githubusercontent" in u else "Gmail profile" if "gmail" in u else u)
        elif t == "if":
            d = "Checks " + p["conditions"]["conditions"][0]["leftValue"].replace("={{", "").replace("}}", "").strip()
        elif t == "gmail":
            d = "Email · " + str(p.get("subject", "")).replace("={{", "").replace("}}", "").strip()[:90]
        elif t == "telegram":
            d = "Telegram message"
        elif t == "scheduleTrigger":
            iv = p["rule"]["interval"][0]; d = ("weekly" if iv.get("field") == "weeks" else "daily") + f" at {iv.get('triggerAtHour', 0):02d}:{iv.get('triggerAtMinute', 0):02d}"
        elif t == "postgres":
            q = p.get("query", "").lstrip("=").strip()
            d = "SQL on Supabase Postgres" + ("" if q.startswith("{{") else ": " + " ".join(q.split())[:110])
        elif t == "executeWorkflow":
            d = "Calls another Basira workflow and waits for its answer"
        elif t == "chatTrigger":
            d = "Public chat page hosted by n8n (English and Arabic)"
        elif t == "respondToWebhook":
            d = "Responds with " + p.get("respondWith", "json")
        d = DESC.get(w["name"].split(" · ")[0] + "|" + n["name"], DESC.get(n["name"], d))
        node = {"n": n["name"], "t": t, "x": n["position"][0], "y": n["position"][1]}
        if d: node["d"] = d
        if t == "formTrigger":
            node["form"] = {"title": p.get("formTitle", ""), "path": p.get("options", {}).get("path", ""),
                            "fields": [{"l": x["fieldLabel"], "ty": x.get("fieldType", "text"), "req": bool(x.get("requiredField"))} for x in p["formFields"]["values"]]}
        if t == "webhook":
            node["hook"] = {"method": p.get("httpMethod", "GET"), "path": p.get("path", "")}
        nodes.append(node)
    edges = [[s, c["node"], 0, oi] for s, v in w["connections"].items() for oi, outs in enumerate(v.get("main", [])) for c in (outs or [])]
    out["projects"][label].append({"name": w["name"], "active": not re.search(r" 00? · ", w["name"]), "nodes": nodes, "edges": edges, "file": os.path.basename(f)})
json.dump(out, open(os.path.join(root, outname), "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
missing = [w["name"].split(" · ")[0] + "|" + n["n"] for w in out["projects"][label] for n in w["nodes"] if "d" not in n]
print({w["name"]: len(w["nodes"]) for w in out["projects"][label]}, os.path.getsize(os.path.join(root, outname)) // 1024, "KB", "no-desc:", missing)
