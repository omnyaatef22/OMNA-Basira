"""Build all 20 Basira workflows. usage: build_all.py <out_dir>"""
import json, sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.abspath(sys.argv[1]); os.makedirs(OUT, exist_ok=True)
os.chdir(os.path.dirname(os.path.abspath(__file__)))
import w01_05, w06_10, w11_15, w16_20
W = {}
for m in (w01_05, w06_10, w11_15, w16_20): W.update(m.build())
names = {}
for k in sorted(W):
    j = W[k].json()
    if k == "19": j["settings"]["errorWorkflow"] = ""
    else: j["settings"]["errorWorkflow"] = "YOUR_19_WORKFLOW_ID"
    nn = [n["name"] for n in j["nodes"]]
    assert len(nn) == len(set(nn)), (k, [x for x in nn if nn.count(x) > 1])
    for a, c in j["connections"].items():
        assert a in nn, (k, a)
        for outs in c["main"]:
            for t in outs: assert t["node"] in nn, (k, a, t["node"])
    slug = j["name"].split("·")[1].strip().split("(")[0].strip().lower().replace("&", "and").replace(" ", "-").replace(",", "")
    fn = f"basira-{k}-{slug}.json".replace("--", "-")
    json.dump(j, open(os.path.join(OUT, fn), "w"), ensure_ascii=False, indent=1)
    names[k] = fn
    print(k, len(j["nodes"]), fn)
json.dump(names, open(os.path.join(OUT, "index.json"), "w"), indent=1)
