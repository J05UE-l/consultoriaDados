from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    output_base_path: str = "./outputs"
    top_leads_count: int = 10
    reporting_service_url: str = "http://reporting-service:8006"
    log_level: str = "INFO"

    model_config = {"env_file": ".env"}


settings = Settings()
