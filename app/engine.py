"""Deterministic diff, allowlisted interpreter and independent verifier."""
import hashlib,json,time
from decimal import Decimal, InvalidOperation
import httpx
from jsonschema import Draft202012Validator
from .fixtures import sandbox, independent_cases, LegacyRequest
from .schemas import AdapterPlan

def digest(obj):
    return hashlib.sha256(json.dumps(obj,sort_keys=True,separators=(",",":"),ensure_ascii=False).encode()).hexdigest()

def contract_diff(old,new):
    a,b=old["properties"],new["properties"]
    return {"removed":sorted(set(a)-set(b)), "added":sorted(set(b)-set(a)),
        "changed":[{"field":k,"old":a[k],"new":b[k]} for k in sorted(set(a)&set(b)) if a[k]!=b[k]],
        "required_added":sorted(set(new.get("required",[]))-set(old.get("required",[])))}

def validate_plan(plan, spec):
    errors=[]
    if plan.status!="CANDIDATE": return ["Agent abstained."]
    targets=[]
    for mapping in plan.mappings:
        s,t=mapping.source,mapping.target
        if s not in spec["old_schema"]["properties"]: errors.append(f"Unknown source: {s}")
        if t not in spec["new_schema"]["properties"]: errors.append(f"Unknown target: {t}")
        if t in targets: errors.append(f"Duplicate target: {t}")
        targets.append(t)
        evidence=[spec["evidence"].get(e) for e in mapping.evidence_ids]
        if not evidence or any(x is None or x["source"]!=s or x["target"]!=t for x in evidence):
            errors.append(f"Evidence does not authorize {s} to {t}")
        if t=="customer_consent": errors.append("Explicit consent cannot be synthesized.")
    missing=set(spec["new_schema"]["required"])-set(targets)
    if missing: errors.append("Missing required targets: "+", ".join(sorted(missing)))
    return errors

def apply_adapter(plan, request):
    LegacyRequest.model_validate(request)
    transformed={}
    for m in plan.mappings:
        if m.target in transformed: raise ValueError("Duplicate target")
        val=request[m.source]
        if m.operation=="COPY": out=val
        else:
            try: number=Decimal(str(val))
            except InvalidOperation as exc: raise ValueError("Invalid numeric value") from exc
            if not number.is_finite() or number<0: raise ValueError("Invalid amount")
            if m.operation=="SAR_TO_HALALAS":
                if number.as_tuple().exponent < -2: raise ValueError("Fractional halalas")
                number*=100
            if number!=number.to_integral_value() or number>9_999_999_999: raise ValueError("Non-integral or out-of-range conversion")
            out=int(number)
        transformed[m.target]=out
    return transformed

async def replay(path, request):
    if path not in {"/v1/quote","/v2/quote","/v2/consent-quote"}: raise ValueError("Endpoint denied")
    start=time.perf_counter()
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=sandbox),base_url="http://synthetic-provider") as client:
        response=await client.post(path,json=request)
    return {"status":response.status_code,"body":response.json(),"duration_ms":round((time.perf_counter()-start)*1000,2)}

def check(case, kind, expected, actual, passed=None):
    return {"test_case_id":case,"check_type":kind,"expected":expected,"actual":actual,
            "passed":expected==actual if passed is None else passed}

async def verify(plan, spec):
    errors=validate_plan(plan,spec)
    checks=[check("plan","policy",[],errors)]
    replays=[]
    if errors: return {"verdict":"REJECTED","checks":checks,"replays":replays}
    for cid,req in independent_cases():
        try: mapped=apply_adapter(plan,req)
        except (ValueError,KeyError) as exc:
            checks.append(check(cid,"transform","valid transformation",str(exc),False))
            continue
        problems=[e.message for e in Draft202012Validator(spec["new_schema"]).iter_errors(mapped)]
        checks.append(check(cid,"schema",[],problems))
        if problems: continue
        before=await replay("/v1/quote",req)
        after=await replay(spec["target_path"],mapped)
        replays.append({"case":cid,"request":mapped,"baseline":before,"result":after})
        checks.append(check(cid,"http",200,after["status"]))
        if before["status"]!=200 or after["status"]!=200: continue
        for key,kind in [("quote_minor","monetary_invariant"),("currency","currency"),("customer","identity"),("scheduled_at","date")]:
            checks.append(check(cid,kind,before["body"][key],after["body"].get(key)))
    return {"verdict":"VERIFIED" if all(c["passed"] for c in checks) else "REPAIR_REQUIRED","checks":checks,"replays":replays}
