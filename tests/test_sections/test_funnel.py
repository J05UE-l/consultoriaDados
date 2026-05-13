import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent.parent / "reporting-service"))

from sections.funnel import render_funnel

SUMMARY = {
    "pipeline_counts": {"scraped": 150, "enriched": 130, "scored": 110, "deduped": 95, "stored": 80},
    "drop_summary": {
        "scraping_stage": {"low_confidence": 10, "missing_required_fields": 10},
        "filtering_stage": {"score_below_threshold": 11},
    },
}


def test_funnel_contains_scraped_count():
    out = render_funnel(SUMMARY)
    assert "150" in out


def test_funnel_contains_drop_reasons():
    out = render_funnel(SUMMARY)
    assert "low_confidence" in out or "score_below_threshold" in out


def test_funnel_is_markdown():
    out = render_funnel(SUMMARY)
    assert "|" in out
