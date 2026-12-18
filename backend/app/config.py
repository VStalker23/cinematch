from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent


def _split(value: str) -> list[str]:
    return [item.strip().rstrip("/") for item in value.split(",") if item.strip()]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=BACKEND_DIR / ".env", extra="ignore")

    database_url: str = "postgresql+psycopg://cinematch:change-me@localhost:5432/cinematch"
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    session_ttl_hours: int = 168
    session_cookie_name: str = "cinematch_session"
    cookie_secure: bool = False
    cookie_samesite: str = "lax"
    media_root: str = "./media"
    trusted_video_origins: str = ""

    # Uploads. Limits are per media type, in bytes.
    max_poster_bytes: int = 5 * 1024 * 1024
    max_video_bytes: int = 1024 * 1024 * 1024
    max_subtitle_bytes: int = 1024 * 1024

    # Storage: "local" (MEDIA_ROOT) or "s3" (any S3-compatible service). Credentials stay on the backend.
    storage_backend: str = "local"
    s3_bucket: str = ""
    s3_region: str = ""
    s3_endpoint_url: str = ""
    s3_access_key_id: str = ""
    s3_secret_access_key: str = ""
    s3_key_prefix: str = ""
    # Optional public/CDN base URL. When empty, short-lived presigned GET URLs are generated instead.
    s3_public_base_url: str = ""
    s3_url_expiry_seconds: int = 6 * 3600

    @property
    def cors_origin_list(self) -> list[str]:
        return _split(self.cors_origins)

    @property
    def trusted_video_origin_list(self) -> list[str]:
        return _split(self.trusted_video_origins)

    @property
    def media_path(self) -> Path:
        path = Path(self.media_root)
        if not path.is_absolute():
            path = BACKEND_DIR / path
        return path.resolve()


@lru_cache
def get_settings() -> Settings:
    return Settings()
