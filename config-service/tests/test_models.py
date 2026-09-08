import pytest
from pydantic import ValidationError
from models.config import RunConfig

VALID_PAYLOAD = {
    "run_id": "run_001",
    "meta": {
        "label": "Test run",
        "created_at": "2026-05-12T00:00:00Z",
        "owner": "test"
    },
    "icp": {
        "company_size": {"headcount_min": 40, "headcount_max": 100},
        "operation_years": {"min": 3, "max": 6},
        "geography": {"country": "Brazil", "regions": [], "cities": [], "exclude_regions": []},
        "niches": ["fintech", "healthtech"],
        "exclude_niches": ["crypto"],
        "languages": ["pt-BR"]
    },
    "llm_context": {
        "objective": "Find companies.",
        "persona": "You are a researcher.",
        "positive_signals": ["sig1", "sig2", "sig3"],
        "negative_signals": ["neg1", "neg2", "neg3"],
        "scoring_weights": {
            "niche_fit": 0.35,
            "absence_of_data_infrastructure": 0.30,
            "size_fit": 0.20,
            "seniority_of_contact": 0.15
        }
    },
    "scraping": {
        "sources": ["linkedin", "crunchbase"],
        "max_results_per_source": 50,
        "contact_roles": ["CTO", "VP of Engineering"],
        "required_fields": ["company_name", "domain"],
        "optional_fields": ["contact_email"]
    },
    "guardrails": {
        "min_confidence_score": 0.7,
        "require_verifiable_founding_date": True,
        "founding_date_accepted_sources": ["crunchbase"],
        "require_linkedin_presence": True,
        "reject_if_missing": ["company_name", "domain"],
        "flag_if_missing": ["contact_name"],
        "hard_filters": {"headcount_min": 40, "headcount_max": 100, "country": "Brazil"}
    }
}


def test_valid_payload_parses():
    config = RunConfig(**VALID_PAYLOAD)
    assert config.run_id == "run_001"
    assert config.icp.company_size.headcount_min == 40


def test_missing_run_id_raises():
    payload = {**VALID_PAYLOAD}
    del payload["run_id"]
    with pytest.raises(ValidationError) as exc:
        RunConfig(**payload)
    assert "run_id" in str(exc.value)


def test_confidence_score_out_of_range_raises():
    payload = {**VALID_PAYLOAD, "guardrails": {**VALID_PAYLOAD["guardrails"], "min_confidence_score": 1.5}}
    with pytest.raises(ValidationError):
        RunConfig(**payload)


def test_scoring_weights_values_are_floats():
    config = RunConfig(**VALID_PAYLOAD)
    assert isinstance(config.llm_context.scoring_weights.niche_fit, float)
