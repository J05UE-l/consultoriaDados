import json
from pathlib import Path
from writer import DedupWriter

SAMPLE = {"run_id": "run_001", "company": {"domain": "acme.com"}, "scoring": {"final_score": 0.85}}

def test_write_passed_appends_dedup_block(tmp_path):
    w = DedupWriter(run_dir=tmp_path)
    w.write_passed(SAMPLE, dedup_block={"status": "new", "revisit": False})
    data = json.loads((tmp_path / "deduped_records.jsonl").read_text().strip())
    assert data["dedup"]["status"] == "new"

def test_write_dropped_appends_to_dropped(tmp_path):
    w = DedupWriter(run_dir=tmp_path)
    w.write_dropped(SAMPLE, drop_reason="duplicate_recent")
    data = json.loads((tmp_path / "dropped_records.jsonl").read_text().strip())
    assert data["drop_reason"] == "duplicate_recent"
    assert data["drop_stage"] == "deduplication"
