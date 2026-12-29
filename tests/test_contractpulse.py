"""Offline regression tests. Scripted model outputs are test doubles ONLY.
No API key or network is required; these tests do not prove live LLM behavior.
"""
import asyncio, tempfile, unittest
from pathlib import Path
from fastapi.testclient import TestClient
from app.config import Settings
from app.main import create_app
from app.engine import apply_adapter, validate_plan, verify, contract_diff, replay, digest
from app.fixtures import scenario,seeded_plan
from app.schemas import AdapterPlan,AnalysisResult
from app.model import ModelFormatError

def good_plan():
    x=seeded_plan().model_dump()
    x["summary"]="Test-only expected adapter"
    x["mappings"][2]["operation"]="SAR_TO_HALALAS"
    return AdapterPlan.model_validate(x)

class TestOnlyModel:
    async def call(self,role,typ,context,timeout):
        if role=="analyst":
            return AnalysisResult.model_validate({"status":"REPAIRABLE","affected_fields":[{"source":"amount_sar","target":"amount_halalas","change_type":"RENAME_AND_UNIT_CHANGE","evidence_ids":["E003"]}],"missing_requirements":[],"summary":"Test-only diagnosis"})
        return good_plan()

class EngineTests(unittest.IsolatedAsyncioTestCase):
    async def test_baseline_rejected(self):
        spec=scenario("standard_repair")
        r=await replay(spec["target_path"],spec["legacy_request"])
        self.assertEqual(r["status"],422)
    async def test_correct_candidate(self):
        r=await verify(good_plan(),scenario("standard_repair"))
        self.assertEqual(r["verdict"],"VERIFIED")
        self.assertEqual(len(r["replays"]),5)
        self.assertTrue(all(c["passed"] for c in r["checks"]))
    async def test_silent_semantic_failure(self):
        r=await verify(seeded_plan(),scenario("semantic_recovery"))
        self.assertEqual(r["verdict"],"REPAIR_REQUIRED")
        self.assertEqual(r["replays"][0]["result"]["status"],200)
        check=next(c for c in r["checks"] if c["test_case_id"]=="primary" and c["check_type"]=="monetary_invariant")
        self.assertEqual((check["expected"],check["actual"],check["passed"]),(10000,100,False))
    async def test_unsafe_required_consent(self):
        r=await verify(good_plan(),scenario("unsafe_requirement"))
        self.assertIn("customer_consent",str(r["checks"]))
        self.assertEqual(r["verdict"],"REJECTED")
    async def test_unknown_target(self):
        x=good_plan().model_dump(); x["mappings"][0]["target"]="unknown"
        self.assertTrue(validate_plan(AdapterPlan.model_validate(x),scenario("standard_repair")))
    async def test_duplicate_target(self):
        x=good_plan().model_dump(); x["mappings"].append(x["mappings"][0])
        self.assertTrue(any("Duplicate" in e for e in validate_plan(AdapterPlan.model_validate(x),scenario("standard_repair"))))
    async def test_unknown_evidence(self):
        x=good_plan().model_dump(); x["mappings"][0]["evidence_ids"]=["bogus"]
        self.assertTrue(validate_plan(AdapterPlan.model_validate(x),scenario("standard_repair")))
    async def test_decimal_and_zero(self):
        req=scenario("standard_repair")["legacy_request"]
        for n,expected in [("1.25",125),("0",0),("0.01",1)]:
            req["amount_sar"]=n; self.assertEqual(apply_adapter(good_plan(),req)["amount_halalas"],expected)
    async def test_reject_bad_amount(self):
        req=scenario("standard_repair")["legacy_request"]
        for n in ["-1","1.001","NaN"]:
            req["amount_sar"]=n
            with self.assertRaises(ValueError): apply_adapter(good_plan(),req)
    async def test_no_arbitrary_endpoint(self):
        with self.assertRaises(ValueError): await replay("https://example.com",{})
    async def test_no_arbitrary_operation(self):
        x=good_plan().model_dump(); x["mappings"][2]["operation"]="EXEC"
        with self.assertRaises(ValueError): AdapterPlan.model_validate(x)
    async def test_analyst_conflicting_decision_rejected(self):
        # Regression from live provider: a documented conversion is not missing data.
        with self.assertRaises(ValueError):
            AnalysisResult.model_validate({"status":"REPAIRABLE","affected_fields":[],"missing_requirements":["Convert SAR to halalas"],"summary":"Documented conversion"})
    async def test_analyst_true_missing_input_allowed(self):
        x=AnalysisResult.model_validate({"status":"NEEDS_INPUT","affected_fields":[],"missing_requirements":["Authorized consent"],"summary":"Missing source"})
        self.assertEqual(x.status,"NEEDS_INPUT")
    async def test_diff(self):
        s=scenario("standard_repair")
        self.assertIn("amount_halalas",contract_diff(s["old_schema"],s["new_schema"])["added"])
    async def test_exact_name(self):
        r=await verify(good_plan(),scenario("standard_repair"))
        self.assertEqual(r["replays"][0]["result"]["body"]["customer"],"Demo Customer")

class APITests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        cfg=Settings(database_url="sqlite:///"+str(Path(self.tmp.name)/"test.db"),llm_api_key="",llm_model="test-only",max_runs_hour=20,secure_cookie=False)
        self.app=create_app(cfg,TestOnlyModel())
        self.client=TestClient(self.app); self.client.__enter__()
    def tearDown(self):
        self.client.__exit__(None,None,None); self.tmp.cleanup()
    def await_state(self,rid):
        import time
        for _ in range(150):
            r=self.client.get("/api/runs/"+rid).json()
            if r["state"] in {"AWAITING_APPROVAL","BLOCKED","FAILED","COMPLETED","REJECTED"} and not r["execution_active"]: return r
            time.sleep(.015)
        self.fail("Run did not settle")
    def run_scenario(self,sid):
        r=self.client.post("/api/runs",json={"scenario_id":sid}); self.assertEqual(r.status_code,202)
        rid=r.json()["run_id"]; return rid,self.await_state(rid)
    def test_standard_and_promotion(self):
        rid,r=self.run_scenario("standard_repair"); self.assertEqual(r["state"],"AWAITING_APPROVAL")
        c=self.client.get(f"/api/runs/{rid}/candidates").json()[-1]
        response=self.client.post(f"/api/runs/{rid}/approve",json={"candidate_id":c["id"],"candidate_hash":c["plan_hash"]})
        self.assertEqual(response.json()["state"],"COMPLETED")
        self.assertEqual(self.client.post(f"/api/runs/{rid}/approve",json={"candidate_id":c["id"],"candidate_hash":c["plan_hash"]}).json()["state"],"COMPLETED")
        rr=self.client.get(f"/api/runs/{rid}/receipt").json();self.assertNotIn("owner",rr);self.assertIsNotNone(rr["active_adapter"])
    def test_recovery(self):
        rid,r=self.run_scenario("semantic_recovery");self.assertEqual(r["state"],"AWAITING_APPROVAL")
        c=self.client.get(f"/api/runs/{rid}/candidates").json()
        self.assertEqual([x["status"] for x in c],["REPAIR_REQUIRED","VERIFIED"])
        self.assertEqual(c[0]["origin"],"seeded_fault_fixture")
    def test_safety_block(self):
        rid,r=self.run_scenario("unsafe_requirement");self.assertEqual(r["state"],"BLOCKED");self.assertEqual(r["model_call_count"],0)
        self.assertEqual(self.client.post(f"/api/runs/{rid}/approve",json={"candidate_id":"x","candidate_hash":"a"*64}).status_code,409)
    def test_session_isolation(self):
        rid,_=self.run_scenario("standard_repair")
        other=TestClient(self.app)
        self.assertEqual(other.get(f"/api/runs/{rid}").status_code,404)
    def test_stale_hash(self):
        rid,r=self.run_scenario("standard_repair")
        self.assertEqual(self.client.post(f"/api/runs/{rid}/approve",json={"candidate_id":r["current_candidate_id"],"candidate_hash":"a"*64}).status_code,409)
    def test_reject(self):
        rid,r=self.run_scenario("standard_repair")
        self.assertEqual(self.client.post(f"/api/runs/{rid}/reject").json()["state"],"REJECTED")
    def test_missing_model_key_real_client(self):
        cfg=Settings(database_url="sqlite:///"+str(Path(self.tmp.name)/"nokey.db"),llm_api_key="",llm_model="")
        with TestClient(create_app(cfg)) as c:
            import time
            rid=c.post("/api/runs",json={"scenario_id":"standard_repair"}).json()["run_id"]
            for _ in range(100):
                r=c.get(f"/api/runs/{rid}").json()
                if r["state"]=="FAILED":break
                time.sleep(.02)
            self.assertEqual(r["state"],"FAILED");self.assertEqual(r["model_call_count"],0)
            self.assertIn("Configure",r["reason"])
    def test_origin_denied(self):
        self.assertEqual(self.client.post("/api/runs",headers={"Origin":"https://untrusted.example"},json={"scenario_id":"standard_repair"}).status_code,403)
    def test_budget(self):
        self.app.state.orch.settings.max_calls=1
        rid,r=self.run_scenario("standard_repair")
        self.assertEqual(r["state"],"BLOCKED");self.assertEqual(r["model_call_count"],1)
    def test_history_owned(self):
        rid,_=self.run_scenario("unsafe_requirement")
        self.assertEqual(self.client.get("/api/runs").json()[0]["run_id"],rid)
    def test_ui_served(self):
        self.assertIn("Evidence before approval",self.client.get("/").text)

if __name__=="__main__": unittest.main()
