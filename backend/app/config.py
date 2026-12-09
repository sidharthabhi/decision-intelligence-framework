from functools import cached_property
from typing import List

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

DEFAULT_SECRET = "change-this-to-a-random-64-char-string-in-production"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # "development" | "production" | "test"
    ENVIRONMENT: str = "development"

    DATABASE_URL: str
    SECRET_KEY: str = DEFAULT_SECRET
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 43200      # 30 days
    REFRESH_TOKEN_EXPIRE_DAYS: int = 30

    # comma-separated list of allowed frontend origins
    CORS_ORIGINS: str = "http://localhost:5173,http://127.0.0.1:5173,http://localhost:3000"

    MAX_UPLOAD_MB: int = 5
    LOG_LEVEL: str = "INFO"

    @model_validator(mode="after")
    def _check_production_secrets(self) -> "Settings":
        self.ENVIRONMENT = self.ENVIRONMENT.strip().lower()
        if self.is_production:
            if self.SECRET_KEY == DEFAULT_SECRET or len(self.SECRET_KEY) < 32:
                raise ValueError(
                    "SECRET_KEY must be set to a random string of at least 32 "
                    "characters when ENVIRONMENT=production"
                )
        return self

    @property
    def is_production(self) -> bool:
        return self.ENVIRONMENT == "production"

    @cached_property
    def cors_origins(self) -> List[str]:
        return [o.strip().rstrip("/") for o in self.CORS_ORIGINS.split(",") if o.strip()]

    @cached_property
    def sqlalchemy_url(self) -> str:
        """Normalise Render/Heroku-style URLs to the psycopg 3 driver."""
        url = self.DATABASE_URL
        for prefix in ("postgres://", "postgresql://", "postgresql+psycopg2://"):
            if url.startswith(prefix):
                return "postgresql+psycopg://" + url[len(prefix):]
        return url


settings = Settings()
