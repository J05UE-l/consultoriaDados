import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent.parent / "reporting-service"))

from sections.improved import render_improved

SUMMARY = {
    "dedup_summary": {"score_improved": 2},
}

LEADS = [
    {"domain": "a.com", "company_name": "A Corp", "final_score": "0.87",
     "score_direction": "score_improved", "tier": "HOT",
     "contact_name": "Ana", "contact_role": "CTO"},
    {"domain": "b.com", "company_name": "B Corp", "final_score": "0.75",
     "score_direction": "score_stable", "tier": "WARM",
     "contact_name": None, "contact_role": None},
]


def test_improved_section_only_shows_improved_leads():
    out = render_improved(SUMMARY, LEADS)
    assert "A Corp" in out
    assert "B Corp" not in out


def test_improved_section_omitted_when_none():
    summary = {"dedup_summary": {"score_improved": 0}}
    out = render_improved(summary, LEADS)
    assert out == ""
