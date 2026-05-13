from models import JobResults, ContactResult, TechStackResult, CNPJResult, JobPostingsResult
from scorer_update import update_confidence_score


def test_score_increases_for_cto_with_email():
    record = {"confidence_score": 0.75}
    jobs = JobResults(
        contact=ContactResult(name="Ana", role="CTO", email="ana@acme.com", email_confidence=0.91),
        tech_stack=TechStackResult(positive_signals_found=["AWS"], data_infrastructure_present=False),
        cnpj_verification=CNPJResult(verified=True, status="ATIVA", founding_year_match=True),
        job_postings=JobPostingsResult(data_engineering_hiring=False, data_adjacent_roles=1),
    )
    updated = update_confidence_score(record, jobs)
    assert updated > 0.75
    assert updated <= 1.0


def test_score_does_not_exceed_one():
    record = {"confidence_score": 0.98}
    jobs = JobResults(
        contact=ContactResult(name="Ana", role="CTO", email="ana@acme.com", email_confidence=0.95),
        tech_stack=TechStackResult(positive_signals_found=["AWS"], data_infrastructure_present=False),
        cnpj_verification=CNPJResult(verified=True, status="ATIVA", founding_year_match=True),
        job_postings=JobPostingsResult(data_engineering_hiring=False, data_adjacent_roles=1),
    )
    updated = update_confidence_score(record, jobs)
    assert updated == 1.0
