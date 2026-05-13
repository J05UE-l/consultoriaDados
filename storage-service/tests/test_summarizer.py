import json
from pathlib import Path
from summarizer import build_summary

RUN_CONFIG = {
    "run_id": "run_001",
    "meta": {"label": "Test run", "owner": "test"},
}

RECORDS = [
    {"scoring": {"final_score": 0.85, "tier": "HOT"}, "dedup": {"status": "new", "score_direction": None},
     "contact": {"email": "a@a.com"}, "cnpj_verification": {"verified": True},
     "company": {"niche": "fintech", "hq_city": "São Paulo"}, "tech_stack": {"detected": ["AWS"]}},
    {"scoring": {"final_score": 0.72, "tier": "WARM"}, "dedup": {"status": "revisit", "score_direction": "score_improved"},
     "contact": {"email": None}, "cnpj_verification": {"verified": False},
     "company": {"niche": "healthtech", "hq_city": "Campinas"}, "tech_stack": {"detected": []}},
]

DROPPED = [
    {"drop_stage": "scraping", "drop_reason": "low_confidence"},
    {"drop_stage": "filtering", "drop_reason": "score_below_threshold"},
]

PIPELINE_COUNTS = {"scraped": 10, "enriched": 8, "scored": 6, "deduped": 4, "stored": 2}


def test_summary_has_required_top_level_keys():
    summary = build_summary(run_config=RUN_CONFIG, records=RECORDS, dropped=DROPPED,
                            pipeline_counts=PIPELINE_COUNTS, top_leads_count=5)
    for key in ["run_id", "pipeline_counts", "tier_distribution", "score_distribution",
                "dedup_summary", "top_leads", "breakdown_by_niche", "breakdown_by_city"]:
        assert key in summary, f"Missing key: {key}"


def test_tier_distribution_counts_correctly():
    summary = build_summary(run_config=RUN_CONFIG, records=RECORDS, dropped=DROPPED,
                            pipeline_counts=PIPELINE_COUNTS, top_leads_count=5)
    assert summary["tier_distribution"]["HOT"]["count"] == 1
    assert summary["tier_distribution"]["WARM"]["count"] == 1


def test_drop_summary_groups_by_stage():
    summary = build_summary(run_config=RUN_CONFIG, records=RECORDS, dropped=DROPPED,
                            pipeline_counts=PIPELINE_COUNTS, top_leads_count=5)
    assert summary["drop_summary"]["scraping_stage"]["low_confidence"] == 1


def test_top_leads_sorted_by_score():
    summary = build_summary(run_config=RUN_CONFIG, records=RECORDS, dropped=DROPPED,
                            pipeline_counts=PIPELINE_COUNTS, top_leads_count=5)
    scores = [l["final_score"] for l in summary["top_leads"]]
    assert scores == sorted(scores, reverse=True)
