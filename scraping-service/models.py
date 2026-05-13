from typing import Optional
from pydantic import BaseModel


class CompanyInfo(BaseModel):
    name: Optional[str] = None
    domain: Optional[str] = None
    location: Optional[str] = None
    founded_year: Optional[int] = None
    founded_year_source: Optional[str] = None
    headcount_range: Optional[str] = None
    niche: Optional[str] = None
    description: Optional[str] = None
    linkedin_url: Optional[str] = None
    funding_stage: Optional[str] = None
    hq_city: Optional[str] = None
    tech_stack_signals: list[str] = []
    recent_job_postings: list[str] = []


class ContactInfo(BaseModel):
    name: Optional[str] = None
    role: Optional[str] = None
    linkedin_url: Optional[str] = None
    email: Optional[str] = None


class RawRecord(BaseModel):
    run_id: str
    source: str
    scraped_at: str
    confidence_score: float
    warnings: list[str] = []
    company: CompanyInfo
    contact: ContactInfo
