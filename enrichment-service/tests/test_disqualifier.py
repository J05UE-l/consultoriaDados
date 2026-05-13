from models import JobResults, TechStackResult, CNPJResult, JobPostingsResult
from disqualifier import check_disqualifiers


def test_data_infrastructure_present_disqualifies():
    jobs = JobResults(tech_stack=TechStackResult(data_infrastructure_present=True))
    reason = check_disqualifiers(jobs)
    assert reason == "data_infrastructure_present"


def test_data_engineering_hiring_disqualifies():
    jobs = JobResults(job_postings=JobPostingsResult(data_engineering_hiring=True))
    reason = check_disqualifiers(jobs)
    assert reason == "data_engineering_hiring"


def test_inactive_cnpj_disqualifies():
    jobs = JobResults(cnpj_verification=CNPJResult(verified=True, status="BAIXADA"))
    reason = check_disqualifiers(jobs)
    assert reason == "cnpj_inactive"


def test_clean_record_passes():
    jobs = JobResults(
        tech_stack=TechStackResult(data_infrastructure_present=False),
        cnpj_verification=CNPJResult(verified=True, status="ATIVA"),
        job_postings=JobPostingsResult(data_engineering_hiring=False),
    )
    reason = check_disqualifiers(jobs)
    assert reason is None
