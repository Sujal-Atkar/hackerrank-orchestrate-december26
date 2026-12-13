"""Initial Pydantic models for application foundation validation."""

from pydantic import BaseModel, Field


class CaseRequest(BaseModel):
    case_id: str = Field(min_length=1)
    campaign_id: str = Field(min_length=1)
    budget_usd: float = Field(ge=0)
