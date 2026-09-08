from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    output_base_path: str = "./outputs"

    # LLM configuration — supports local Ollama or external OpenAI-compatible APIs
    llm_provider: str = "ollama"  # "ollama" or "openai"
    llm_api_key: str = ""         # required when provider="openai"
    llm_base_url: str = ""        # optional: custom endpoint (e.g. Groq, Together)
    llm_model: str = "qwen2.5:14b"

    # Legacy Ollama settings (used as fallback when provider=ollama)
    ollama_host: str = "ollama"
    ollama_port: int = 11434
    ollama_model: str = "qwen2.5:14b"

    min_final_score: float = 0.40
    headcount_overlap_strict: bool = False
    dedup_service_url: str = "http://dedup-service:8004"
    log_level: str = "INFO"

    model_config = {"env_file": ".env"}


settings = Settings()
