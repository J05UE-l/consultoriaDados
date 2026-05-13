from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    output_base_path: str = "./outputs"
    ollama_host: str = "ollama"
    ollama_port: int = 11434
    ollama_model: str = "qwen2.5:14b"
    min_final_score: float = 0.40
    headcount_overlap_strict: bool = False
    dedup_service_url: str = "http://dedup-service:8004"
    log_level: str = "INFO"

    model_config = {"env_file": ".env"}


settings = Settings()
