# tests/test_config.py
from config import Settings

def test_settings_defaults():
    s = Settings()
    assert s.job_timeout_seconds == 15
    assert s.filtering_service_url == "http://filtering-service:8003"
    assert s.apollo_api_key == ""
    assert s.hunter_api_key == ""
    assert s.builtwith_api_key == ""
