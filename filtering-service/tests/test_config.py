from config import Settings


def test_settings_defaults():
    s = Settings()
    assert s.min_final_score == 0.40
    assert s.headcount_overlap_strict is False
    assert s.dedup_service_url == "http://dedup-service:8004"
    assert s.ollama_model == "qwen2.5:14b"
