from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    output_base_path: str = "./outputs"
    apollo_api_key: str = ""
    hunter_api_key: str = ""
    builtwith_api_key: str = ""
    obscura_host: str = "obscura"
    obscura_port: int = 9222
    ollama_host: str = "ollama"
    ollama_model: str = "qwen2.5:14b"
    job_timeout_seconds: int = 15
    filtering_service_url: str = "http://filtering-service:8003"
    log_level: str = "INFO"

    class Config:
        env_file = ".env"

settings = Settings()
