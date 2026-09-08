import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent.parent / "reporting-service"))

from sections.top_leads import render_top_leads

LEADS = [
    {"domain": "a.com", "company_name": "A Corp", "tier": "HOT", "final_score": "0.9",
     "niche": "fintech", "hq_city": "SP", "headcount_range": "51-100",
     "contact_name": "Ana Lima", "contact_role": "CTO", "contact_email": "ana@a.com",
     "cnpj_verified": "True", "linkedin_url": "linkedin.com/a"},
]


def test_top_leads_contains_company_name():
    out = render_top_leads(LEADS)
    assert "A Corp" in out


def test_top_leads_contains_contact_name():
    out = render_top_leads(LEADS)
    assert "Ana Lima" in out


def test_top_leads_is_markdown_table():
    out = render_top_leads(LEADS)
    assert "|" in out
    assert "---" in out
