from normalizer import normalize_record
from models import RawRecord


RAW_CRUNCHBASE = {
    "name": "Converta AI",
    "domain": "converta.ai",
    "location": "São Paulo, Brazil",
    "founded": 2019,
    "employees": "11-50",
    "category": "fintech",
    "description": "AI sales.",
    "linkedin": "linkedin.com/company/converta-ai",
    "funding": "Seed",
    "city": "São Paulo",
}


def test_normalizer_maps_crunchbase_fields():
    record = normalize_record(
        raw=RAW_CRUNCHBASE,
        source="crunchbase",
        run_id="run_001",
        scraped_at="2026-05-12T10:00:00Z",
        confidence_score=0.8,
    )
    assert isinstance(record, RawRecord)
    assert record.company.name == "Converta AI"
    assert record.company.founded_year == 2019
    assert record.company.headcount_range == "11-50"
    assert record.source == "crunchbase"


def test_normalizer_sets_missing_fields_to_none():
    record = normalize_record(
        raw={"name": "Foo"},
        source="google",
        run_id="run_001",
        scraped_at="2026-05-12T10:00:00Z",
        confidence_score=0.5,
    )
    assert record.company.domain is None
    assert record.company.founded_year is None
    assert record.contact.name is None


def test_normalizer_includes_warnings_list():
    record = normalize_record(
        raw={"name": "Bar"},
        source="linkedin",
        run_id="run_001",
        scraped_at="2026-05-12T10:00:00Z",
        confidence_score=0.6,
    )
    assert isinstance(record.warnings, list)
