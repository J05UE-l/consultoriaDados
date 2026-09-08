from datetime import datetime
from typing import Optional
from pydantic import BaseModel, Field


class CompanySize(BaseModel):
    headcount_min: int = Field(ge=1)
    headcount_max: int = Field(ge=1)


class OperationYears(BaseModel):
    min: int = Field(ge=0)
    max: int = Field(ge=1)


class Geography(BaseModel):
    country: str
    regions: list[str] = []
    cities: list[str] = []
    exclude_regions: list[str] = []


class ICP(BaseModel):
    company_size: CompanySize
    operation_years: OperationYears
    geography: Geography
    niches: list[str] = Field(min_length=1)
    exclude_niches: list[str] = []
    languages: list[str] = []


class ScoringWeights(BaseModel):
    niche_fit: float = Field(ge=0.0, le=1.0)
    absence_of_data_infrastructure: float = Field(ge=0.0, le=1.0)
    size_fit: float = Field(ge=0.0, le=1.0)
    seniority_of_contact: float = Field(ge=0.0, le=1.0)


class LLMContext(BaseModel):
    objective: str
    persona: str
    positive_signals: list[str] = Field(min_length=3)
    negative_signals: list[str] = Field(min_length=3)
    scoring_weights: ScoringWeights


class Scraping(BaseModel):
    sources: list[str] = Field(min_length=1)
    max_results_per_source: int = Field(default=50, ge=1)
    contact_roles: list[str] = Field(min_length=1)
    required_fields: list[str] = Field(min_length=1)
    optional_fields: list[str] = []


class HardFilters(BaseModel):
    headcount_min: int
    headcount_max: int
    country: str
    founded_year_min: Optional[int] = None
    founded_year_max: Optional[int] = None


class Guardrails(BaseModel):
    min_confidence_score: float = Field(ge=0.0, le=1.0)
    require_verifiable_founding_date: bool
    founding_date_accepted_sources: list[str] = Field(min_length=1)
    require_linkedin_presence: bool
    reject_if_missing: list[str] = Field(min_length=1)
    flag_if_missing: list[str] = []
    hard_filters: HardFilters


class Meta(BaseModel):
    label: Optional[str] = None
    created_at: datetime
    owner: Optional[str] = None


class RunConfig(BaseModel):
    run_id: str
    meta: Meta
    icp: ICP
    llm_context: LLMContext
    scraping: Scraping
    guardrails: Guardrails
