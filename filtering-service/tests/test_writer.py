import json
import pytest
from pathlib import Path
from writer import ScoringWriter


@pytest.fixture
def tmp_run_dir(tmp_path):
    return tmp_path


def test_write_scored_appends_to_scored_records(tmp_run_dir):
    writer = ScoringWriter(tmp_run_dir)
    record = {"company": {"name": "Acme"}, "scoring": {"final_score": 0.85}}
    writer.write_scored(record)
    lines = (tmp_run_dir / "scored_records.jsonl").read_text().splitlines()
    assert len(lines) == 1
    data = json.loads(lines[0])
    assert "scored_at" in data
    assert data["scoring"]["final_score"] == 0.85


def test_write_dropped_appends_to_dropped_records(tmp_run_dir):
    writer = ScoringWriter(tmp_run_dir)
    record = {"company": {"name": "Acme"}}
    writer.write_dropped(record, drop_reason="headcount_out_of_range")
    lines = (tmp_run_dir / "dropped_records.jsonl").read_text().splitlines()
    assert len(lines) == 1
    data = json.loads(lines[0])
    assert data["drop_reason"] == "headcount_out_of_range"
    assert data["drop_stage"] == "filtering"


def test_write_scored_multiple_appends(tmp_run_dir):
    writer = ScoringWriter(tmp_run_dir)
    for i in range(3):
        writer.write_scored({"idx": i})
    lines = (tmp_run_dir / "scored_records.jsonl").read_text().splitlines()
    assert len(lines) == 3
