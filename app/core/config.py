"""Validated application settings. Secrets are never given insecure defaults."""
from functools import lru_cache
from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


def secret_value(value: SecretStr | None) -> str | None:
    """Unwrap a configured secret only at the boundary that must use it."""
    if value is None:
        return None
    raw = value.get_secret_value()
    return raw if raw else None


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "D.N.A. Decision Network Advantage"
    app_env: str = "development"
    database_url: str = "sqlite:///./dna.db"
    dna_operations_key: SecretStr | None = None
    sportsdataio_api_key: SecretStr | None = None
    yahoo_client_id: SecretStr | None = None
    yahoo_client_secret: SecretStr | None = None
    yahoo_redirect_uri: str | None = None
    jwt_secret: SecretStr | None = None
    oauth_encryption_key: SecretStr | None = None


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
