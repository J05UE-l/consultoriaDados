from config import Settings


def test_settings_defaults():
    s = Settings()
    assert s.scraping_service_url == "http://scraping-service:8001"
    assert s.output_base_path == "./outputs"
    assert s.trigger_retry_count == 3
    assert s.log_level == "INFO"
