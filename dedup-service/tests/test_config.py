from config import Settings

def test_settings_defaults():
    s = Settings()
    assert s.freshness_window_days == 90
    assert s.score_delta_threshold == 0.15
    assert s.storage_service_url == "http://storage-service:8005"
