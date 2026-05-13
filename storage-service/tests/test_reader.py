import json
from pathlib import Path
from reader import read_deduped_records, read_dropped_records


def test_reads_all_deduped_records(tmp_path):
    records = [{"run_id": "run_001", "company": {"domain": f"co{i}.com"}} for i in range(3)]
    (tmp_path / "deduped_records.jsonl").write_text("\n".join(json.dumps(r) for r in records))
    result = list(read_deduped_records(tmp_path))
    assert len(result) == 3


def test_reads_dropped_records_with_reasons(tmp_path):
    dropped = [{"run_id": "run_001", "drop_reason": "low_score", "drop_stage": "filtering"}]
    (tmp_path / "dropped_records.jsonl").write_text(json.dumps(dropped[0]))
    result = list(read_dropped_records(tmp_path))
    assert result[0]["drop_reason"] == "low_score"


def test_returns_empty_list_when_file_missing(tmp_path):
    assert list(read_deduped_records(tmp_path)) == []
    assert list(read_dropped_records(tmp_path)) == []
