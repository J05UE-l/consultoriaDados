import pytest
from scoring.engine import compute_final_score, DimensionScores

WEIGHTS = {
    "niche_fit": 0.35,
    "absence_of_data_infrastructure": 0.30,
    "size_fit": 0.20,
    "seniority_of_contact": 0.15,
}

SAMPLE_RECORD = {
    "company": {
        "niche": "fintech",
        "headcount_range": "51-100",
    },
    "contact": {"role": "CTO", "email": "x@y.com", "email_confidence": 0.91},
    "tech_stack": {"negative_signals_found": [], "positive_signals_found": ["AWS"]},
    "job_postings": {"data_engineering_hiring": False, "data_adjacent_roles": 1},
}

ICP = {"niches": ["fintech"], "company_size": {"headcount_min": 40, "headcount_max": 100}}
OLLAMA_URL = "http://ollama:11434"


@pytest.mark.asyncio
async def test_final_score_between_0_and_1():
    result = await compute_final_score(SAMPLE_RECORD, ICP, WEIGHTS, OLLAMA_URL, "qwen2.5:14b")
    assert 0.0 <= result.final_score <= 1.0


@pytest.mark.asyncio
async def test_dot_product_calculation():
    result = await compute_final_score(SAMPLE_RECORD, ICP, WEIGHTS, OLLAMA_URL, "qwen2.5:14b")
    expected = (
        result.dimensions.niche_fit * WEIGHTS["niche_fit"]
        + result.dimensions.data_infrastructure * WEIGHTS["absence_of_data_infrastructure"]
        + result.dimensions.size_fit * WEIGHTS["size_fit"]
        + result.dimensions.seniority * WEIGHTS["seniority_of_contact"]
    )
    assert abs(result.final_score - expected) < 1e-4
