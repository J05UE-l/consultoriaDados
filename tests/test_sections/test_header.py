import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent.parent / "reporting-service"))

from sections.header import render_header

SUMMARY = {
    "run_id": "run_001",
    "label": "Test run",
    "completed_at": "2026-05-12T10:30:00Z",
}


def test_header_contains_run_id():
    out = render_header(SUMMARY, run_dir="/app/outputs/run_001")
    assert "run_001" in out


def test_header_contains_label():
    out = render_header(SUMMARY, run_dir="/app/outputs/run_001")
    assert "Test run" in out


def test_header_contains_leads_path():
    out = render_header(SUMMARY, run_dir="/app/outputs/run_001")
    assert "leads.csv" in out
