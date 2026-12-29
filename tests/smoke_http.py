"""Real server smoke test without credentials; no fake model responses."""
import os,subprocess,sys,time,tempfile,json,httpx
from pathlib import Path
with tempfile.TemporaryDirectory() as tmp:
    env={**os.environ,"DATABASE_URL":"sqlite:///"+tmp+"/smoke.db","LLM_API_KEY":"","LLM_MODEL":"","APP_ENV":"development"}
    p=subprocess.Popen([sys.executable,"-m","uvicorn","app.main:app","--host","127.0.0.1","--port","8766"],env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    try:
        c=httpx.Client(base_url="http://127.0.0.1:8766",timeout=3,trust_env=False)
        for _ in range(60):
            try:
                if c.get("/api/health").status_code==200: break
            except httpx.HTTPError: time.sleep(.1)
        else: raise RuntimeError("Server not ready")
        print("Health",c.get("/api/health").json())
        assert c.get("/").status_code==200
        assert c.get("/static/app.js").status_code==200
        out=Path("docs/evidence");out.mkdir(exist_ok=True,parents=True)
        for sid in ["standard_repair","semantic_recovery","unsafe_requirement"]:
            req=c.post("/api/runs",json={"scenario_id":sid});req.raise_for_status();rid=req.json()["run_id"]
            for _ in range(100):
                r=c.get("/api/runs/"+rid).json()
                if r["state"] in {"FAILED","BLOCKED","AWAITING_APPROVAL","COMPLETED"} and not r["execution_active"]:break
                time.sleep(.03)
            receipt=c.get("/api/runs/"+rid+"/receipt").json()
            (out/(sid+"-no-model.json")).write_text(json.dumps(receipt,indent=2))
            print(sid,r["state"],"actual model calls:",r["model_call_count"],"candidates:",r["attempt_count"])
            assert r["state"]==("BLOCKED" if sid=="unsafe_requirement" else "FAILED")
            assert r["model_call_count"]==0
            if sid=="semantic_recovery":
                primary=receipt["candidates"][0]["replays"][0]
                assert primary["result"]["status"]==200 and primary["result"]["body"]["quote_minor"]==100 and primary["baseline"]["body"]["quote_minor"]==10000
            assert receipt["active_adapter"] is None
        assert len(c.get("/api/runs").json())==3
        print("Real HTTP smoke checks passed.")
    finally:
        p.terminate();p.wait(timeout=5)
