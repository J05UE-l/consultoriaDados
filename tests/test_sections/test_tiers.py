import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent.parent / "reporting-service"))

from sections.tiers import render_tiers

SUMMARY = {
    "tier_distribution": {
        "HOT": {"count": 22, "pct": 27.5},
        "WARM": {"count": 38, "pct": 47.5},
        "COLD": {"count": 20, "pct": 25.0},
    },
    "score_distribution": {"min": 0.41, "max": 0.94, "mean": 0.68, "median": 0.71},
}


def test_tiers_contains_hot_count():
    out = render_tiers(SUMMARY)
    assert "22" in out


def test_tiers_contains_mean_score():
    out = render_tiers(SUMMARY)
    assert "0.68" in out
