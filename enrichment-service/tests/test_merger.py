from models import JobResults, ContactResult, TechStackResult, CNPJResult, JobPostingsResult
from merger import merge_results


def test_merger_fills_null_contact_fields():
    record = {"contact": {"name": None, "role": None, "email": None}}
    jobs = JobResults(contact=ContactResult(name="Ana Lima", role="CTO", email="ana@acme.com"))
    merged = merge_results(record, jobs)
    assert merged["contact"]["name"] == "Ana Lima"


def test_merger_does_not_overwrite_existing_contact_name():
    record = {"contact": {"name": "Existing Name", "role": None}}
    jobs = JobResults(contact=ContactResult(name="New Name", role="CTO"))
    merged = merge_results(record, jobs)
    assert merged["contact"]["name"] == "Existing Name"


def test_merger_adds_tech_stack_block():
    record = {"contact": {}}
    jobs = JobResults(tech_stack=TechStackResult(detected=["AWS"], data_infrastructure_present=False))
    merged = merge_results(record, jobs)
    assert merged["tech_stack"]["detected"] == ["AWS"]
