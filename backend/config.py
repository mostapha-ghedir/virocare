"""Application settings loaded from environment variables (never hardcoded secrets)."""
from functools import lru_cache

from pydantic import field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    environment: str = "development"
    database_url: str = "sqlite:///./virocare.db"
    jwt_secret_key: str = ""
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 30
    bcrypt_rounds: int = 12
    rate_limit_enabled: bool = True     # may be disabled ONLY outside production (e.g. automated browser tests)
    cors_origins: str = "http://localhost:5500,http://127.0.0.1:5500"

    @field_validator("jwt_secret_key")
    @classmethod
    def _secret_not_placeholder(cls, v: str) -> str:
        if v == "CHANGE_ME":
            raise ValueError("JWT_SECRET_KEY must be changed from the placeholder value")
        if v and len(v) < 32:
            raise ValueError("JWT_SECRET_KEY must be at least 32 characters")
        return v

    @model_validator(mode="after")
    def _production_guards(self):
        if self.environment.lower() == "production":
            if not self.rate_limit_enabled:
                raise ValueError("RATE_LIMIT_ENABLED cannot be false in production")
            if not self.jwt_secret_key:
                raise ValueError("JWT_SECRET_KEY is required in production")
        return self

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def is_production(self) -> bool:
        return self.environment.lower() == "production"


@lru_cache
def get_settings() -> Settings:
    return Settings()
