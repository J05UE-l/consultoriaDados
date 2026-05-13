from evidence import generate_evidence
from scoring.engine import DimensionScores

DIMS = DimensionScores(niche_fit=1.0, data_infrastructure=0.8, size_fit=0.67, seniority=1.0)
RECORD = {
    "company": {"niche": "fintech", "headcount_range": "51-100"},
    "contact": {"role": "CTO", "email": "x@y.com", "email_confidence": 0.91},
    "tech_stack": {"positive_signals_found": ["AWS", "Metabase"], "negative_signals_found": []},
    "job_postings": {"data_engineering_hiring": False},
}


def test_evidence_returns_dict_with_four_keys():
    ev = generate_evidence(DIMS, RECORD, target_niches=["fintech"])
    assert set(ev.keys()) == {"niche_fit", "data_infrastructure", "size_fit", "seniority"}


def test_niche_exact_match_evidence_mentions_niche():
    ev = generate_evidence(DIMS, RECORD, target_niches=["fintech"])
    assert "fintech" in ev["niche_fit"].lower()


def test_seniority_evidence_mentions_role():
    ev = generate_evidence(DIMS, RECORD, target_niches=["fintech"])
    assert "CTO" in ev["seniority"]
