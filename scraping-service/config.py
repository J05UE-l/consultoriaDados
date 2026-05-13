from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    output_base_path: str = "./outputs"
    obscura_host: str = "obscura"
    obscura_port: int = 9222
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
