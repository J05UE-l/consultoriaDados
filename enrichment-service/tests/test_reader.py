import json
from pathlib import Path
from reader import read_raw_records


def test_reader_yields_dicts(tmp_path):
    records = [
        {"run_id": "run_001", "company": {"name": "Foo"}},
        {"run_id": "run_001", "company": {"name": "Bar"}},
    ]
    path = tmp_path / "raw_records.jsonl"
    path.write_text("\n".join(json.dumps(r) for r in records))

    result = list(read_raw_records(tmp_path))
    assert len(result) == 2
    assert result[0]["company"]["name"] == "Foo"


def test_reader_handles_empty_file(tmp_path):
    (tmp_path / "raw_records.jsonl").write_text("")
    result = list(read_raw_records(tmp_path))
    assert result == []
