"""Public synthetic fixtures, never production customer data."""
from copy import deepcopy
from datetime import date
from decimal import Decimal
from fastapi import FastAPI
from pydantic import BaseModel, ConfigDict, Field
from typing import Literal
from .schemas import AdapterPlan

class LegacyRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    customer_name: str = Field(min_length=1,max_length=80)
    booking_date: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    amount_sar: str = Field(pattern=r"^(0|[1-9][0-9]{0,7})(\.[0-9]{1,2})?$")
class TargetRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    full_name: str = Field(min_length=1,max_length=80)
    scheduled_at: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    amount_halalas: int = Field(ge=0,le=9_999_999_999)
class ConsentRequest(TargetRequest):
    customer_consent: Literal[True]

sandbox = FastAPI(title="Synthetic quotation provider", docs_url=None, redoc_url=None, openapi_url=None)
def result(name, day, minor):
    from fastapi import HTTPException
    try: date.fromisoformat(day)
    except ValueError: raise HTTPException(422, "Invalid calendar date")
    return {"customer":name,"quote_minor":minor,"currency":"SAR","scheduled_at":day}

@sandbox.post("/v1/quote")
async def legacy(q: LegacyRequest):
    return result(q.customer_name,q.booking_date,int(Decimal(q.amount_sar)*100))
@sandbox.post("/v2/quote")
async def upgraded(q: TargetRequest):
    return result(q.full_name,q.scheduled_at,q.amount_halalas)
@sandbox.post("/v2/consent-quote")
async def consent(q: ConsentRequest):
    return result(q.full_name,q.scheduled_at,q.amount_halalas)

EVIDENCE = {
 "E001":{"source":"customer_name","target":"full_name","description":"Same customer identity, unchanged string."},
 "E002":{"source":"booking_date","target":"scheduled_at","description":"Same ISO calendar date, unchanged string."},
 "E003":{"source":"amount_sar","target":"amount_halalas","description":"SAR decimal major units become integer halalas, 100 halalas per SAR."},
}
SCENARIOS = {
 "standard_repair":{"title":"Standard repair","description":"Repair a changed quotation API from its documented contracts.","kind":"standard"},
 "semantic_recovery":{"title":"Semantic recovery","description":"Catch a schema-valid but wrong monetary value, then repair it with live AI.","kind":"recovery"},
 "unsafe_requirement":{"title":"Unsafe migration","description":"Reject a new mandatory consent field with no authorized source.","kind":"unsafe"},
}
DEFAULT = {"customer_name":"Demo Customer","booking_date":"2027-01-03","amount_sar":"100.00"}

def scenario(sid):
    val = deepcopy(SCENARIOS[sid])
    unsafe = val["kind"]=="unsafe"
    evidence = deepcopy(EVIDENCE)
    if unsafe: evidence["E004"]={"source":None,"target":"customer_consent","description":"Explicit consent required; there is no authorized source in v1."}
    return {"id":sid,**val,"mode":"synthetic_sandbox","legacy_request":deepcopy(DEFAULT),
            "old_schema":LegacyRequest.model_json_schema(),
            "new_schema":(ConsentRequest if unsafe else TargetRequest).model_json_schema(),
            "evidence":evidence,"target_path":"/v2/consent-quote" if unsafe else "/v2/quote"}

def independent_cases():
    # Not included in model messages.
    return [("primary",deepcopy(DEFAULT)),("decimal",{"customer_name":"Sample A","booking_date":"2027-02-28","amount_sar":"1.25"}),
      ("zero",{"customer_name":"Sample B","booking_date":"2027-03-01","amount_sar":"0"}),
      ("minor",{"customer_name":"Sample C","booking_date":"2027-04-30","amount_sar":"0.01"}),
      ("large",{"customer_name":"Sample D","booking_date":"2027-07-15","amount_sar":"99999999.99"})]

def seeded_plan():
    return AdapterPlan.model_validate({"status":"CANDIDATE","summary":"Deliberately flawed fixture: integer coercion drops unit conversion.","mappings":[
       {"source":"customer_name","target":"full_name","operation":"COPY","evidence_ids":["E001"]},
       {"source":"booking_date","target":"scheduled_at","operation":"COPY","evidence_ids":["E002"]},
       {"source":"amount_sar","target":"amount_halalas","operation":"TO_INTEGER","evidence_ids":["E003"]}]})
