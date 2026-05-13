import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent.parent / "reporting-service"))

from sections.quality import render_quality

SUMMARY = {
    "pipeline_counts": {"stored": 80},
    "leads_with_verified_email": 54,
    "leads_with_cnpj_verified": 61,
}

LEADS = [
    {"contact_name": "Ana", "linkedin_url": "linkedin.com/a", "tech_stack_detected": "AWS"},
    {"contact_name": None, "linkedin_url": None, "tech_stack_detected": ""},
]


def test_quality_shows_email_percentage():
    out = render_quality(SUMMARY, LEADS)
    assert "54" in out


def test_quality_shows_cnpj_percentage():
    out = render_quality(SUMMARY, LEADS)
    assert "61" in out
