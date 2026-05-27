from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    output_base_path: str = "./outputs"
    obscura_host: str = "obscura"
    obscura_port: int = 9222

    # LLM configuration — supports local Ollama or external OpenAI-compatible APIs
    llm_provider: str = "ollama"  # "ollama" or "openai"
    llm_api_key: str = ""         # required when provider="openai"
    llm_base_url: str = ""        # optional: custom endpoint (e.g. Groq, Together)
    llm_model: str = "qwen2.5:14b"

    # Legacy Ollama settings (used as fallback when provider=ollama)
    ollama_host: str = "ollama"
    ollama_port: int = 11434
    ollama_model: str = "qwen2.5:14b"

    enrichment_service_url: str = "http://enrichment-service:8002"
    max_concurrency: int = 5
    request_delay_ms: int = 1500
    log_level: str = "INFO"

    class Config:
        env_file = ".env"


settings = Settings()
