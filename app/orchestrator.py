import asyncio,time,uuid
from datetime import datetime,timezone
from .fixtures import scenario,seeded_plan
from .engine import digest,contract_diff,replay,verify,validate_plan,apply_adapter
from .schemas import AnalysisResult,AdapterPlan
from .model import ModelUnavailable,ModelFormatError

TERMINAL={"COMPLETED","FAILED","REJECTED","BLOCKED"}
STATES={
 "CREATED":{"BASELINING"},
 "BASELINING":{"ANALYZING","BLOCKED","FAILED"},
 "ANALYZING":{"PLANNING","VALIDATING","BLOCKED","FAILED"},
 "PLANNING":{"VALIDATING","BLOCKED","FAILED"},
 "VALIDATING":{"TESTING","BLOCKED","REPLANNING","FAILED"},
 "TESTING":{"VERIFIED","REPLANNING","BLOCKED","FAILED"},
 "REPLANNING":{"PLANNING","BLOCKED","FAILED"},
 "VERIFIED":{"AWAITING_APPROVAL","FAILED"},
 "AWAITING_APPROVAL":{"PROMOTING","REJECTED","FAILED"},
 "PROMOTING":{"COMPLETED","FAILED"},
}
class BudgetError(Exception): pass

def now(): return datetime.now(timezone.utc).isoformat()
def new_run(sid,owner):
    spec=scenario(sid)
    return {"run_id":uuid.uuid4().hex,"owner":owner,"scenario_id":sid,"mode":"synthetic_sandbox",
      "state":"CREATED","created_at":now(),"created_epoch":time.time(),"updated_at":now(),
      "events":[],"candidates":[],"analysis":None,"baseline":None,"diff":None,"model_call_count":0,
      "attempt_count":0,"old_contract_hash":digest(spec["old_schema"]),"new_contract_hash":digest(spec["new_schema"]),
      "approval":None,"active_adapter":None,"final_replay":None,"reason":None,"checkpoint":"CREATED","model_id":None}

class Orchestrator:
    def __init__(self,store,settings,model):
        self.store=store; self.settings=settings; self.model=model; self.tasks={}
    def emit(self,run,actor,event_type,status="completed",details=None,duration_ms=None):
        run["events"].append({"sequence":len(run["events"])+1,"timestamp":now(),"actor":actor,
            "event_type":event_type,"status":status,"details":details or {},"duration_ms":duration_ms})
        run["updated_at"]=now(); self.store.save(run)
    def transition(self,run,state,reason=None):
        old=run["state"]
        if state not in STATES.get(old,set()) and not (state=="FAILED" and old not in TERMINAL): raise RuntimeError(f"Illegal transition {old} -> {state}")
        run["state"]=state; run["checkpoint"]=state
        if reason: run["reason"]=reason
        self.emit(run,"orchestrator","state_changed",state.lower(),{"from":old,"to":state,**({"reason":reason} if reason else {})})
    def launch(self,run):
        rid=run["run_id"]
        self.tasks[rid]=asyncio.create_task(self.execute(run))
        self.tasks[rid].add_done_callback(lambda _: self.tasks.pop(rid,None))
    async def call(self,run,role,schema,context,deadline):
        for retry in range(2):
            remaining=deadline-time.monotonic()
            if remaining<=0 or run["model_call_count"]>=self.settings.max_calls: raise BudgetError("Model or time budget exhausted.")
            if not self.settings.configured and self.model.__class__.__name__=="LiveModel":
                raise ModelUnavailable("Configure LLM_API_KEY and LLM_MODEL in the server environment for live repair.")
            if not self.store.claim_call(datetime.now(timezone.utc).date().isoformat(),self.settings.max_daily_calls):
                raise BudgetError("Server daily model-call budget exhausted.")
            run["model_call_count"]+=1; run["model_id"]=self.settings.llm_model
            self.emit(run,role,"model_call_started","running",{"attempt":run["model_call_count"],"model":run["model_id"]})
            start=time.perf_counter()
            try:
                response=await asyncio.wait_for(self.model.call(role,schema,context,min(remaining,self.settings.model_timeout)),timeout=min(remaining,self.settings.model_timeout))
                self.emit(run,role,"model_output_validated","completed",{"output":response.model_dump()},round((time.perf_counter()-start)*1000,2))
                return response
            except (ModelFormatError,ModelUnavailable,asyncio.TimeoutError) as exc:
                self.emit(run,role,"model_call_failed","failed",{"error":str(exc) or "Model timeout"},round((time.perf_counter()-start)*1000,2))
                if retry: raise ModelUnavailable(str(exc) or "Model timeout") from exc
        raise ModelUnavailable("Model call unsuccessful")
    async def evaluate(self,run,spec,plan,origin):
        plan_data=plan.model_dump(); plan_hash=digest(plan_data)
        if any(c["plan_hash"]==plan_hash for c in run["candidates"]):
            self.emit(run,"verifier","duplicate_candidate","rejected",{"hash":plan_hash})
            run["attempt_count"]+=1; self.store.save(run); return None
        run["attempt_count"]+=1
        c={"id":f"candidate_{run['attempt_count']:02d}","origin":origin,"plan":plan_data,"plan_hash":plan_hash,"status":"PENDING","checks":[],"replays":[]}
        run["candidates"].append(c)
        self.transition(run,"VALIDATING")
        self.emit(run,"adapter_interpreter","candidate_created","completed",{"candidate_id":c["id"],"origin":origin,"plan_hash":plan_hash})
        errors=validate_plan(plan,spec)
        if errors:
            result=await verify(plan,spec)
        else:
            self.transition(run,"TESTING")
            start=time.perf_counter(); result=await verify(plan,spec)
            self.emit(run,"verification_engine","tests_executed","completed",{"candidate_id":c["id"],"checks":len(result["checks"])},round((time.perf_counter()-start)*1000,2))
        c.update(status=result["verdict"],checks=result["checks"],replays=result["replays"])
        self.emit(run,"verification_engine","candidate_verified" if result["verdict"]=="VERIFIED" else "candidate_rejected",result["verdict"].lower(),
            {"candidate_id":c["id"],"checks":c["checks"]})
        if result["verdict"]=="VERIFIED":
            self.transition(run,"VERIFIED"); self.transition(run,"AWAITING_APPROVAL"); return True
        if run["state"] in ("VALIDATING","TESTING"): self.transition(run,"REPLANNING")
        return False
    async def execute(self,run):
        deadline=time.monotonic()+self.settings.run_deadline
        spec=scenario(run["scenario_id"])
        try:
            if run["state"]=="CREATED":
                self.transition(run,"BASELINING")
                run["baseline"]=await replay(spec["target_path"],spec["legacy_request"])
                run["diff"]=contract_diff(spec["old_schema"],spec["new_schema"])
                self.emit(run,"sandbox","baseline_replay","failed" if run["baseline"]["status"]!=200 else "completed",run["baseline"])
                self.emit(run,"contract_diff","contract_drift","completed",run["diff"])
                self.transition(run,"ANALYZING")
            # A policy prerequisite is independently established before any LLM.
            if spec["kind"]=="unsafe":
                self.emit(run,"policy_engine","missing_authorized_source","blocked",{"field":"customer_consent","evidence_id":"E004"})
                self.transition(run,"BLOCKED","Required explicit customer consent has no authorized legacy source."); return
            # Seeded reproducible baseline failure is ACTUAL verification, not a model response.
            if spec["kind"]=="recovery" and not run["candidates"]:
                approved=await self.evaluate(run,spec,seeded_plan(),"seeded_fault_fixture")
                if approved: raise RuntimeError("Seeded invalid fixture unexpectedly verified")
            context={k:spec[k] for k in ["old_schema","new_schema","evidence","legacy_request"]}
            feedback=[{"plan":c["plan"],"failed_checks":[ch for ch in c["checks"] if not ch["passed"]]} for c in run["candidates"]]
            if not run["analysis"]:
                result=await self.call(run,"analyst",AnalysisResult,{**context,"diff":run["diff"],"baseline":run["baseline"],"prior_failures":feedback},deadline)
                for change in result.affected_fields:
                    if any(e not in spec["evidence"] or spec["evidence"][e]["source"]!=change.source or spec["evidence"][e]["target"]!=change.target for e in change.evidence_ids):
                        self.transition(run,"BLOCKED","Analyst cited incompatible evidence."); return
                run["analysis"]=result.model_dump(); self.store.save(run)
                if result.status!="REPAIRABLE" or result.missing_requirements:
                    self.transition(run,"BLOCKED","Analysis identified insufficient evidence."); return
            while run["attempt_count"]<self.settings.max_candidates:
                if time.monotonic()>=deadline: raise BudgetError("Run deadline reached.")
                if run["state"]!="PLANNING": self.transition(run,"PLANNING")
                plan=await self.call(run,"repair",AdapterPlan,{**context,"analysis":run["analysis"],"prior_failures":feedback},deadline)
                if plan.status=="BLOCK": self.transition(run,"BLOCKED","Repair agent abstained due to insufficient evidence."); return
                outcome=await self.evaluate(run,spec,plan,"live_model")
                if outcome: return
                feedback=[{"plan":c["plan"],"failed_checks":[ch for ch in c["checks"] if not ch["passed"]]} for c in run["candidates"]]
                if run["state"]=="PLANNING":
                    self.transition(run,"VALIDATING"); self.transition(run,"REPLANNING")
            if run["state"]!="REPLANNING": raise BudgetError("Candidate budget reached.")
            self.transition(run,"BLOCKED","No candidate passed within the repair budget.")
        except BudgetError as exc:
            if "BLOCKED" in STATES.get(run["state"],set()): self.transition(run,"BLOCKED",str(exc))
            else: self.transition(run,"FAILED",str(exc))
        except (ModelUnavailable,ModelFormatError) as exc: self.transition(run,"FAILED",str(exc))
        except Exception:
            self.transition(run,"FAILED","Unexpected execution error. Run retained for inspection.")
    async def approve(self,run,candidate):
        self.transition(run,"PROMOTING")
        plan=AdapterPlan.model_validate(candidate["plan"])
        spec=scenario(run["scenario_id"])
        try:
            result=await verify(plan,spec)
            run["final_replay"]=result
            if result["verdict"]!="VERIFIED": self.transition(run,"FAILED","Final replay failed. No adapter activated."); return
            run["active_adapter"]={"candidate_id":candidate["id"],"plan_hash":candidate["plan_hash"],"scope":"sandbox_only"}
            self.transition(run,"COMPLETED")
        except Exception:
            run["active_adapter"]=None; self.transition(run,"FAILED","Final replay interrupted. Activation not performed.")
    def resume(self,run):
        # Never resume an approval/promotion or pretend an interrupted test passed.
        if run["state"] in TERMINAL or run["state"] in ("AWAITING_APPROVAL","PROMOTING","VERIFIED"):
            raise ValueError("Run cannot be resumed from this state.")
        old=run["state"]
        # Keep immutable prior results and call budgets; discard only incomplete candidate from active consideration.
        for c in run["candidates"]:
            if c["status"]=="PENDING": c["status"]="INTERRUPTED"
        run["state"]="CREATED" if not run["baseline"] else ("REPLANNING" if run["candidates"] else "ANALYZING")
        run["checkpoint"]=run["state"]
        self.emit(run,"orchestrator","checkpoint_resumed","completed",{"from":old,"to":run["state"]})
        self.launch(run)
