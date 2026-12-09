from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    app_name: str = "Fraud Guard Live API"
    debug: bool = False
    database_url: str
    secret_key: str

    # Load variables from the .env file (case-insensitive by default)
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

@lru_cache
def get_settings() -> Settings:
    return Settings()
