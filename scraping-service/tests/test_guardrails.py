import pytest
from models import RawRecord, CompanyInfo, ContactInfo
from guardrails import apply_guardrails, GuardrailResult


def make_record(**kwargs) -> RawRecord:
    company_kwargs = {
        "name": "Acme", "domain": "acme.com",
        "founded_year": 2020, "founded_year_source": "crunchbase",
        "headcount_range": "51-100", "linkedin_url": "linkedin.com/company/acme",
    }
    company_kwargs.update(kwargs)
    return RawRecord(
        run_id="run_001",
        source="crunchbase",
        scraped_at="2026-05-12T10:00:00Z",
        confidence_score=0.8,
        company=CompanyInfo(**company_kwargs),
        contact=ContactInfo(),
    )


GUARDRAIL_CONFIG = {
    "min_confidence_score": 0.7,
    "require_verifiable_founding_date": True,
    "founding_date_accepted_sources": ["crunchbase", "linkedin_about"],
    "require_linkedin_presence": True,
    "reject_if_missing": ["name", "domain", "founded_year", "headcount_range", "linkedin_url"],
    "flag_if_missing": ["niche"],
}


def test_passing_record_is_accepted():
    record = make_record()
    result = apply_guardrails(record, GUARDRAIL_CONFIG)
    assert result.passed is True
    assert result.drop_reason is None


def test_missing_required_field_drops_record():
    record = make_record(domain=None)
    result = apply_guardrails(record, GUARDRAIL_CONFIG)
    assert result.passed is False
    assert "domain" in result.drop_reason


def test_low_confidence_score_drops_record():
    record = make_record()
    record = record.model_copy(update={"confidence_score": 0.5})
    result = apply_guardrails(record, GUARDRAIL_CONFIG)
    assert result.passed is False
    assert "confidence" in result.drop_reason


def test_unverified_founding_date_drops_record():
    record = make_record(founded_year_source="unknown_source")
    result = apply_guardrails(record, GUARDRAIL_CONFIG)
    assert result.passed is False


def test_missing_linkedin_drops_record():
    record = make_record(linkedin_url=None)
    result = apply_guardrails(record, GUARDRAIL_CONFIG)
    assert result.passed is False


def test_missing_flag_field_adds_warning():
    record = make_record(niche=None)
    result = apply_guardrails(record, GUARDRAIL_CONFIG)
    assert result.passed is True
    assert any("niche" in w for w in result.warnings)
