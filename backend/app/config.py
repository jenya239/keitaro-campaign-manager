from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.domain.names import real_prefix_problem


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql+psycopg://app:app@localhost:5432/campaigns"
    keitaro_mode: str = "fake"
    keitaro_url: str = ""
    keitaro_api_key: str = ""
    cors_origins: str = "http://localhost:5173,http://localhost:8080"
    log_level: str = "INFO"
    keitaro_timeout_seconds: float = Field(default=10.0, gt=0, le=60)
    seed_demo: bool = False
    campaign_name_prefix: str = ""

    @property
    def cors_origin_list(self) -> list[str]:
        return [item.strip() for item in self.cors_origins.split(",") if item.strip()]

    @property
    def real_keitaro_configured(self) -> bool:
        return bool(self.keitaro_url.strip() and self.keitaro_api_key.strip())


def check_real_prefix(settings: Settings) -> None:
    if settings.keitaro_mode.strip().lower() != "real":
        return
    problem = real_prefix_problem(settings.campaign_name_prefix)
    if problem is not None:
        raise RuntimeError(problem)


def load_settings() -> Settings:
    settings = Settings()
    check_real_prefix(settings)
    return settings
