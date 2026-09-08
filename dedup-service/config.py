from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env")

    output_base_path: str = "./outputs"
    freshness_window_days: int = 90
    score_delta_threshold: float = 0.15
    storage_service_url: str = "http://storage-service:8005"
    log_level: str = "INFO"

settings = Settings()
