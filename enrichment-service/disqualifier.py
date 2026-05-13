from typing import Optional
from models import JobResults


def check_disqualifiers(jobs: JobResults) -> Optional[str]:
    if jobs.tech_stack.data_infrastructure_present:
        return "data_infrastructure_present"
    if jobs.job_postings.data_engineering_hiring:
        return "data_engineering_hiring"
    if jobs.cnpj_verification.verified and jobs.cnpj_verification.status != "ATIVA":
        return "cnpj_inactive"
    if jobs.cnpj_verification.founding_year_match is False:
        return "cnpj_founding_year_out_of_range"
    return None
