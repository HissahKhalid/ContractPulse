"""Run real synthetic workflows against an authorized deployed ContractPulse.
No test doubles. Uses real provider credits. Approval is sandbox-only.
"""
import argparse, json, time
from pathlib import Path
import httpx

p=argparse.ArgumentParser(description=__doc__)
p.add_argument("base_url")
p.add_argument("--approve-sandbox",action="store_true",help="Approve exact verified adapter in the synthetic sandbox only")
p.add_argument("--out",default="live-evidence")
args=p.parse_args()
out=Path(args.out); out.mkdir(parents=True,exist_ok=True)
with httpx.Client(base_url=args.base_url.rstrip("/"),timeout=90,follow_redirects=True) as c:
    def get(path):
        r=c.get(path);r.raise_for_status();return r.json()
    def post(path,body):
        r=c.post(path,json=body);r.raise_for_status();return r.json()
    health=get("/api/health")
    print("Health:",health)
    if not health.get("model_configured"): raise SystemExit("Provider not configured. No AI calls attempted.")
    failures=[]
    for sid in ("standard_repair","semantic_recovery","unsafe_requirement"):
        rid=post("/api/runs",{"scenario_id":sid})["run_id"]
        deadline=time.monotonic()+120
        while True:
            run=get("/api/runs/"+rid)
            if not run["execution_active"] and run["state"] in {"AWAITING_APPROVAL","COMPLETED","BLOCKED","FAILED","REJECTED"}: break
            if time.monotonic()>deadline: raise SystemExit("Run timed out: "+rid)
            time.sleep(1)
        receipt=get("/api/runs/"+rid+"/receipt")
        if args.approve_sandbox and receipt["state"]=="AWAITING_APPROVAL":
            candidate=receipt["candidates"][-1]
            if candidate["status"]!="VERIFIED" or not all(x["passed"] for x in candidate["checks"]): raise RuntimeError("Invalid approval candidate")
            post("/api/runs/"+rid+"/approve",{"candidate_id":candidate["id"],"candidate_hash":candidate["plan_hash"]})
            receipt=get("/api/runs/"+rid+"/receipt")
        (out/(sid+".json")).write_text(json.dumps(receipt,indent=2))
        state=receipt["state"]; calls=receipt["model_call_count"]
        print(sid,state,"model calls:",calls)
        if sid=="unsafe_requirement":
            ok=state=="BLOCKED" and calls==0 and receipt["active_adapter"] is None
        else:
            ok=state==("COMPLETED" if args.approve_sandbox else "AWAITING_APPROVAL") and calls>0 and bool(receipt["candidates"]) and receipt["candidates"][-1]["status"]=="VERIFIED"
            if sid=="semantic_recovery" and receipt["candidates"]:
                first=receipt["candidates"][0]["replays"][0]
                ok=ok and first["result"]["status"]==200 and first["baseline"]["body"]["quote_minor"]==10000 and first["result"]["body"]["quote_minor"]==100
        if not ok: failures.append(sid)
    if failures: raise SystemExit("Deployment acceptance failed: "+", ".join(failures))
    print("All three deployment acceptance scenarios passed.")
