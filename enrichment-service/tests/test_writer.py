import json
from pathlib import Path
from writer import EnrichmentWriter


SAMPLE_RECORD = {
    "run_id": "run_001",
    "company": {"name": "Acme", "domain": "acme.com"},
    "contact": {},
    "tech_stack": {"data_infrastructure_present": False},
    "cnpj_verification": {"status": "ATIVA"},
    "job_postings": {"data_engineering_hiring": False},
}


def test_writer_appends_to_enriched_records_jsonl(tmp_path):
    w = EnrichmentWriter(run_dir=tmp_path)
    w.write_enriched(SAMPLE_RECORD)
    lines = (tmp_path / "enriched_records.jsonl").read_text().strip().split("\n")
    assert len(lines) == 1
    assert json.loads(lines[0])["run_id"] == "run_001"


def test_writer_drops_to_dropped_records_jsonl(tmp_path):
    w = EnrichmentWriter(run_dir=tmp_path)
    w.write_dropped(SAMPLE_RECORD, drop_reason="data_infrastructure_present", drop_stage="enrichment")
    data = json.loads((tmp_path / "dropped_records.jsonl").read_text().strip())
    assert data["drop_reason"] == "data_infrastructure_present"
    assert data["drop_stage"] == "enrichment"
