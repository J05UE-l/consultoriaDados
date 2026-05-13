import json
from pathlib import Path
from models import RawRecord, CompanyInfo, ContactInfo
from writer import RecordWriter


def make_record(domain="acme.com") -> RawRecord:
    return RawRecord(
        run_id="run_001",
        source="crunchbase",
        scraped_at="2026-05-12T10:00:00Z",
        confidence_score=0.8,
        company=CompanyInfo(name="Acme", domain=domain),
        contact=ContactInfo(),
    )


def test_writer_appends_to_raw_records_jsonl(tmp_path):
    writer = RecordWriter(run_dir=tmp_path)
    writer.write_passed(make_record())
    writer.write_passed(make_record(domain="beta.com"))
    lines = (tmp_path / "raw_records.jsonl").read_text().strip().split("\n")
    assert len(lines) == 2
    assert json.loads(lines[0])["company"]["domain"] == "acme.com"


def test_writer_appends_drop_to_dropped_records_jsonl(tmp_path):
    writer = RecordWriter(run_dir=tmp_path)
    writer.write_dropped(make_record(), drop_reason="missing domain")
    data = json.loads((tmp_path / "dropped_records.jsonl").read_text().strip())
    assert data["drop_reason"] == "missing domain"
    assert data["drop_stage"] == "scraping"


def test_writer_creates_files_if_not_exist(tmp_path):
    writer = RecordWriter(run_dir=tmp_path)
    writer.write_passed(make_record())
    assert (tmp_path / "raw_records.jsonl").exists()
