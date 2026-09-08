from config import Settings


def test_settings_defaults():
    s = Settings()
    assert s.obscura_host == "obscura"
    assert s.obscura_port == 9222
    assert s.ollama_host == "ollama"
    assert s.ollama_port == 11434
    assert s.ollama_model == "qwen2.5:14b"
    assert s.enrichment_service_url == "http://enrichment-service:8002"
    assert s.max_concurrency == 5
    assert s.request_delay_ms == 1500
