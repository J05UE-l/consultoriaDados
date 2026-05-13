from flattener import flatten_record

SAMPLE = {
    "run_id": "run_001",
    "source": "crunchbase",
    "scraped_at": "2026-05-12T10:00:00Z",
    "company": {
        "name": "Acme", "domain": "acme.com", "niche": "fintech",
        "hq_city": "São Paulo", "founded_year": 2020,
        "headcount_range": "51-100", "linkedin_url": "linkedin.com/company/acme",
        "description": "AI company.", "funding_stage": "Seed",
        "location": "São Paulo, Brazil", "founded_year_source": "crunchbase",
    },
    "contact": {
        "name": "Ana Lima", "role": "CTO", "email": "ana@acme.com",
        "email_confidence": 0.91, "linkedin_url": None, "source": "apollo",
    },
    "tech_stack": {
        "detected": ["AWS", "Metabase"], "data_infrastructure_present": False,
        "positive_signals_found": ["AWS"], "negative_signals_found": [],
    },
    "cnpj_verification": {"cnpj": "12345678000199", "status": "ATIVA", "verified": True},
    "job_postings": {
        "data_engineering_hiring": False, "data_adjacent_roles": 1,
        "total_open_roles": 5,
    },
    "scoring": {
        "final_score": 0.874, "tier": "HOT",
        "dimensions": {
            "niche_fit": {"score": 1.0},
            "absence_of_data_infrastructure": {"score": 0.8},
            "size_fit": {"score": 0.67},
            "seniority_of_contact": {"score": 1.0},
        },
    },
    "dedup": {
        "revisit": False, "score_direction": None, "times_seen": 1,
    },
    "warnings": [],
}


def test_flatten_produces_flat_dict():
    row = flatten_record(SAMPLE)
    assert isinstance(row, dict)
    assert all(not isinstance(v, dict) for v in row.values())


def test_flatten_includes_company_name():
    row = flatten_record(SAMPLE)
    assert row["company_name"] == "Acme"


def test_flatten_includes_final_score():
    row = flatten_record(SAMPLE)
    assert row["final_score"] == 0.874


def test_flatten_serializes_list_as_semicolon_string():
    row = flatten_record(SAMPLE)
    assert row["tech_stack_detected"] == "AWS;Metabase"


def test_flatten_missing_field_is_empty_string():
    minimal = {"company": {}, "contact": {}, "tech_stack": {}, "cnpj_verification": {},
               "job_postings": {}, "scoring": {"dimensions": {}}, "dedup": {}, "warnings": []}
    row = flatten_record(minimal)
    assert row.get("company_name", "") == ""
