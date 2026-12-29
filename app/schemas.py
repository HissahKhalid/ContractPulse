from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator

class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
class FieldChange(Strict):
    source: str = Field(max_length=60)
    target: str = Field(max_length=60)
    change_type: Literal["RENAME","TYPE_CHANGE","UNIT_CHANGE","RENAME_AND_UNIT_CHANGE","UNKNOWN"]
    evidence_ids: list[str] = Field(min_length=1,max_length=5)
class AnalysisResult(Strict):
    status: Literal["REPAIRABLE","NEEDS_INPUT","UNSUPPORTED"]
    affected_fields: list[FieldChange] = Field(max_length=20)
    missing_requirements: list[str] = Field(max_length=20,description="Only genuinely unavailable authorized input or evidence; MUST be empty for REPAIRABLE. Pending adapter operations are not missing requirements.")
    summary: str = Field(max_length=500)
    @model_validator(mode="after")
    def consistent_decision(self):
        if self.status=="REPAIRABLE" and self.missing_requirements:
            raise ValueError("REPAIRABLE requires empty missing_requirements; documented repair steps belong in summary.")
        return self
class Mapping(Strict):
    source: str = Field(pattern=r"^[a-zA-Z_][a-zA-Z0-9_]*$",max_length=60)
    target: str = Field(pattern=r"^[a-zA-Z_][a-zA-Z0-9_]*$",max_length=60)
    operation: Literal["COPY","TO_INTEGER","SAR_TO_HALALAS"]
    evidence_ids: list[str] = Field(min_length=1,max_length=5)
class AdapterPlan(Strict):
    status: Literal["CANDIDATE","BLOCK"]
    mappings: list[Mapping] = Field(max_length=20)
    summary: str = Field(max_length=500)
class StartRequest(Strict):
    scenario_id: Literal["standard_repair","semantic_recovery","unsafe_requirement"]
class ApprovalRequest(Strict):
    candidate_id: str = Field(max_length=100)
    candidate_hash: str = Field(pattern=r"^[a-f0-9]{64}$")
