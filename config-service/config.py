from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    scraping_service_url: str = "http://scraping-service:8001"
    output_base_path: str = "./outputs"
    trigger_retry_count: int = 3
    log_level: str = "INFO"

    model_config = {"env_file": ".env"}


settings = Settings()
