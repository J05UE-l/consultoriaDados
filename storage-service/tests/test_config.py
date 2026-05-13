from config import Settings


def test_settings_defaults():
    s = Settings()
    assert s.top_leads_count == 10
    assert s.reporting_service_url == "http://reporting-service:8006"
