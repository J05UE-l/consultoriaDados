import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent.parent / "reporting-service"))

from sections.breakdowns import render_breakdowns

SUMMARY = {
    "breakdown_by_niche": {"fintech": 28, "healthtech": 18},
    "breakdown_by_city": {"São Paulo": 42, "Campinas": 12},
}


def test_breakdowns_contains_niche_counts():
    out = render_breakdowns(SUMMARY)
    assert "fintech" in out
    assert "28" in out


def test_breakdowns_contains_city_counts():
    out = render_breakdowns(SUMMARY)
    assert "São Paulo" in out
