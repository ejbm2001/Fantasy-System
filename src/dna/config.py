from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "D.N.A. Decision Network Advantage"
    environment: str = "development"
    database_url: str = "sqlite:///./dna_dev.db"
    log_level: str = "INFO"

    model_config = SettingsConfigDict(
        env_prefix="DNA_",
        env_file=".env",
        extra="ignore",
    )


settings = Settings()
