"""Application configuration loaded from environment variables."""

from functools import lru_cache
from typing import Dict, List, Set

from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url

from app.permissions import ALL_PERMISSIONS

DEFAULT_SECRET_KEY = "change-me-to-a-secure-random-secret"


class Settings(BaseSettings):
    DATABASE_URL: str = "postgresql+psycopg://user:pass@localhost:5432/eggbook"
    SECRET_KEY: str = DEFAULT_SECRET_KEY
    ACCESS_TOKEN_MINUTES: int = 30
    TIMEZONE: str = "Africa/Accra"
    CORS_ORIGINS: str = "http://localhost:5173,http://127.0.0.1:5173"

    # First accounts, created only when both a username and a password are provided
    SEED_ADMIN_USERNAME: str = ""
    SEED_ADMIN_PASSWORD: str = ""
    SEED_STAFF_USERNAME: str = ""
    SEED_STAFF_PASSWORD: str = ""

    # Role permissions (comma-separated, '*' = all)
    ADMIN_PERMISSIONS: str = "*"
    STAFF_PERMISSIONS: str = (
        "events:create,events:read_own,events:edit_own,events:void_own,"
        "expenses:create,expenses:undo_own,summary:read_own,feed:give"
    )

    STAFF_EXPENSE_UNDO_MINUTES: int = 10

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    def model_post_init(self, __context) -> None:
        # Automatically normalize Render / standard Postgres URLs to use psycopg v3 driver
        if self.DATABASE_URL.startswith("postgres://"):
            self.DATABASE_URL = self.DATABASE_URL.replace("postgres://", "postgresql+psycopg://", 1)
        elif self.DATABASE_URL.startswith("postgresql://"):
            self.DATABASE_URL = self.DATABASE_URL.replace("postgresql://", "postgresql+psycopg://", 1)

    @property
    def cors_origins_list(self) -> List[str]:
        return [origin.strip().rstrip("/") for origin in self.CORS_ORIGINS.split(",") if origin.strip()]

    @property
    def role_permissions(self) -> Dict[str, Set[str]]:
        def parse(value: str) -> Set[str]:
            return {p.strip() for p in value.split(",") if p.strip()}

        return {
            "admin": parse(self.ADMIN_PERMISSIONS),
            "staff": parse(self.STAFF_PERMISSIONS),
        }

    def validate_secret_key(self) -> None:
        """Anyone can forge logins when the published default key is used, so only allow it on this machine."""
        url = make_url(self.DATABASE_URL)
        is_local = url.drivername.startswith("sqlite") or url.host in ("localhost", "127.0.0.1", "::1", "db")
        if self.SECRET_KEY == DEFAULT_SECRET_KEY and not is_local:
            raise ValueError("Set SECRET_KEY to your own long random value before running outside local development")

    def validate_permissions(self) -> None:
        """Ensures all configured permissions exist in canonical permissions list or is '*'."""
        for role, perms in self.role_permissions.items():
            for perm in perms:
                if perm != "*" and perm not in ALL_PERMISSIONS:
                    raise ValueError(
                        f"Invalid permission '{perm}' configured for role '{role}'. "
                        f"Allowed permissions are: {sorted(list(ALL_PERMISSIONS))} or '*'"
                    )


@lru_cache()
def get_settings() -> Settings:
    settings = Settings()
    settings.validate_permissions()
    return settings


settings = get_settings()

