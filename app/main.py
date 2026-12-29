import asyncio,hashlib,secrets
from pathlib import Path
from fastapi import FastAPI,Request,HTTPException
from fastapi.responses import FileResponse,JSONResponse
from fastapi.staticfiles import StaticFiles
from .config import Settings
from .store import Store
from .model import LiveModel
from .orchestrator import Orchestrator,new_run,TERMINAL,now
from .fixtures import scenario,SCENARIOS
from .engine import digest
from .schemas import StartRequest,ApprovalRequest

def create_app(settings=None,model=None):
    cfg=settings or Settings(); store=Store(cfg.database_url); orch=Orchestrator(store,cfg,model or LiveModel(cfg))
    app=FastAPI(title="ContractPulse",version="1.0",docs_url="/docs")
    app.state.store=store; app.state.orch=orch
    static=Path(__file__).parent/"static"
    @app.middleware("http")
    async def session(request:Request,call_next):
        cookie=request.cookies.get("cp_session","")
        valid=len(cookie)==64 and all(c in "0123456789abcdef" for c in cookie)
        if not valid: cookie=secrets.token_hex(32)
        request.state.owner=hashlib.sha256(cookie.encode()).hexdigest()
        origin=request.headers.get("origin")
        if request.method not in ("GET","HEAD","OPTIONS") and origin and origin.rstrip("/") not in {str(request.base_url).rstrip("/"), "https://"+request.headers.get("host","")}:
            return JSONResponse({"detail":"Origin denied"},403)
        response=await call_next(request)
        if not valid: response.set_cookie("cp_session",cookie,httponly=True,secure=cfg.secure_cookie,samesite="strict",max_age=3600)
        response.headers["X-Content-Type-Options"]="nosniff"
        response.headers["Referrer-Policy"]="no-referrer"
        response.headers["X-Frame-Options"]="DENY"
        if request.url.path in ("/","/workspace","/runs"): response.headers["Content-Security-Policy"]="default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self'; connect-src 'self'; frame-ancestors 'none'"
        if request.url.path.startswith("/api/"): response.headers["Cache-Control"]="no-store"
        return response
    def owned(request,rid):
        run=store.get(rid,request.state.owner)
        if not run: raise HTTPException(404,"Run not found")
        return run
    def safe(run):
        return {k:v for k,v in run.items() if k not in {"owner","created_epoch","events","candidates"}} | {"current_candidate_id":run["candidates"][-1]["id"] if run["candidates"] else None,"execution_active":run["run_id"] in orch.tasks}
    @app.get("/api/health")
    def health(): return {"status":"ok","model_configured":cfg.configured,"mode":"synthetic_sandbox","persistence":"postgresql" if store.pg else "sqlite"}
    @app.get("/api/scenarios")
    def scenarios(): return [{"id":sid,**s} for sid,s in SCENARIOS.items()]
    @app.get("/api/scenarios/{sid}")
    def get_scenario(sid):
        if sid not in SCENARIOS: raise HTTPException(404)
        return scenario(sid)
    @app.post("/api/runs",status_code=202)
    async def start(req:StartRequest,request:Request):
        if len(orch.tasks)>=cfg.max_concurrent: raise HTTPException(429,"Concurrent run limit reached.")
        if store.recent_count(request.state.owner)>=cfg.max_runs_hour: raise HTTPException(429,"Session run limit reached.")
        run=new_run(req.scenario_id,request.state.owner); store.save(run); orch.launch(run)
        return safe(run)
    @app.get("/api/runs")
    def history(request:Request): return [safe(r) for r in store.list(request.state.owner)]
    @app.get("/api/runs/{rid}")
    def read_run(rid,request:Request): return safe(owned(request,rid))
    @app.get("/api/runs/{rid}/events")
    def events(rid,request:Request): return owned(request,rid)["events"]
    @app.get("/api/runs/{rid}/candidates")
    def candidates(rid,request:Request): return owned(request,rid)["candidates"]
    @app.post("/api/runs/{rid}/approve")
    async def approve(rid,body:ApprovalRequest,request:Request):
        run=owned(request,rid)
        if run["state"]=="COMPLETED" and run["approval"] and run["approval"]["candidate_hash"]==body.candidate_hash and run["approval"]["candidate_id"]==body.candidate_id: return safe(run)
        if run["state"]!="AWAITING_APPROVAL" or rid in orch.tasks: raise HTTPException(409,"Not awaiting approval")
        candidate=next((c for c in run["candidates"] if c["id"]==body.candidate_id),None)
        spec=scenario(run["scenario_id"])
        if not candidate or candidate["status"]!="VERIFIED" or candidate["plan_hash"]!=body.candidate_hash or digest(candidate["plan"])!=body.candidate_hash or not candidate["checks"] or not all(c["passed"] for c in candidate["checks"]) or run["new_contract_hash"]!=digest(spec["new_schema"]) or run["old_contract_hash"]!=digest(spec["old_schema"]):
            raise HTTPException(409,"Candidate is not the exact verified artifact.")
        run["approval"]={"candidate_id":candidate["id"],"candidate_hash":candidate["plan_hash"],"decision":"approved","consumed_at":now()}
        store.save(run); await orch.approve(run,candidate); return safe(run)
    @app.post("/api/runs/{rid}/reject")
    async def reject(rid,request:Request):
        run=owned(request,rid)
        if run["state"]!="AWAITING_APPROVAL": raise HTTPException(409,"Not awaiting approval")
        run["approval"]={"decision":"rejected","consumed_at":now()}; orch.transition(run,"REJECTED"); return safe(run)
    @app.post("/api/runs/{rid}/resume",status_code=202)
    async def resume(rid,request:Request):
        run=owned(request,rid)
        if rid in orch.tasks or len(orch.tasks)>=cfg.max_concurrent: raise HTTPException(409,"Run active or capacity reached")
        try: orch.resume(run)
        except ValueError as e: raise HTTPException(409,str(e))
        return safe(run)
    @app.get("/api/runs/{rid}/receipt")
    def receipt(rid,request:Request):
        run=owned(request,rid)
        content={k:v for k,v in run.items() if k not in {"owner","created_epoch"}}
        content["receipt_version"]="1.0"; content["limitations"]=["Synthetic provider","Flat request schema subset","Finite test suite","No production activation"]
        return JSONResponse(content,headers={"Content-Disposition":f'attachment; filename="contractpulse-{rid}.json"'})
    @app.get("/")
    @app.get("/workspace")
    @app.get("/runs")
    def index(): return FileResponse(static/"index.html")
    app.mount("/static",StaticFiles(directory=static),name="static")
    return app

app=create_app()
