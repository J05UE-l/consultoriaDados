from typing import Optional
from pydantic import BaseModel


class ContactResult(BaseModel):
    name: Optional[str] = None
    role: Optional[str] = None
    linkedin_url: Optional[str] = None
    email: Optional[str] = None
    email_confidence: Optional[float] = None
    source: Optional[str] = None


class TechStackResult(BaseModel):
    detected: list[str] = []
    negative_signals_found: list[str] = []
    positive_signals_found: list[str] = []
    data_infrastructure_present: bool = False
    source: Optional[str] = None


class CNPJResult(BaseModel):
    cnpj: Optional[str] = None
    registered_name: Optional[str] = None
    opening_date: Optional[str] = None
    opening_year: Optional[int] = None
    status: Optional[str] = None
    porte: Optional[str] = None
    verified: bool = False
    founding_year_match: Optional[bool] = None
    source: Optional[str] = None


class JobPostingsResult(BaseModel):
    total_open_roles: int = 0
    data_engineering_roles: int = 0
    data_adjacent_roles: int = 0
    engineering_roles: int = 0
    data_engineering_hiring: bool = False
    sample_postings: list[str] = []
    source: Optional[str] = None


class JobResults(BaseModel):
    contact: ContactResult = ContactResult()
    tech_stack: TechStackResult = TechStackResult()
    cnpj_verification: CNPJResult = CNPJResult()
    job_postings: JobPostingsResult = JobPostingsResult()
