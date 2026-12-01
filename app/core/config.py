from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "D.N.A. — Decision Network Advantage"
    app_env: str = "development"
    database_url: str = "sqlite:///./dna_local.db"
    jwt_secret: str | None = None
    jwt_issuer: str = "dna-auth"
    jwt_audience: str = "dna-api"

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")


@lru_cache
def get_settings() -> Settings:
    return Settings()
