from models import RawRecord, ContactInfo, CompanyInfo


def test_raw_record_requires_run_id_and_source():
    record = RawRecord(
        run_id="run_001",
        source="crunchbase",
        scraped_at="2026-05-12T10:00:00Z",
        confidence_score=0.8,
        company=CompanyInfo(name="Acme", domain="acme.com"),
        contact=ContactInfo(),
    )
    assert record.run_id == "run_001"
    assert record.source == "crunchbase"
    assert record.contact.name is None


def test_company_info_null_fields_allowed():
    c = CompanyInfo(name=None, domain=None)
    assert c.name is None
    assert c.founded_year is None
