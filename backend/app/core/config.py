"""Application settings loaded from environment variables / .env."""

from functools import lru_cache
from pathlib import Path

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]
ENV_FILE = BACKEND_DIR / ".env"


class Settings(BaseSettings):
    """Runtime configuration; every secret must come from the environment."""

    model_config = SettingsConfigDict(
        env_file=str(ENV_FILE),
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
        hide_input_in_errors=True,
    )

    app_name: str = "Muse Hub"
    app_version: str = "1.1.17"
    environment: str = "development"
    debug: bool = False
    log_level: str = "INFO"

    jwt_secret: str = Field(min_length=16, repr=False)
    data_encryption_secret: str = Field(default="", repr=False)
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = Field(default=720, ge=1, le=10080)

    admin_username: str = Field(default="admin", min_length=1, max_length=64)
    admin_password: str = Field(min_length=8, max_length=128, repr=False)

    db_path: str = "./data/muse.db"

    wb2api_base_url: str = "http://127.0.0.1:7863/v1"
    wb2api_api_key: str = ""
    wb2api_timeout_seconds: float = Field(default=60.0, ge=1, le=600)

    public_base_url: str = "http://127.0.0.1:8910"
    cors_origins: str = "http://localhost:8910,http://127.0.0.1:8910"
    enable_secret_dispatch: bool = False
    enable_yolo: bool = False
    enable_external_mcp: bool = False
    enable_webhook: bool = False

    context_window_messages: int = Field(default=20, ge=2, le=100)
    quota_refresh_interval_seconds: float = Field(default=300.0, ge=30.0, le=3600.0)
    quota_stale_seconds: float = Field(default=900.0, ge=60.0, le=86400.0)
    enable_quota_refresh: bool = True
    dispatch_pool_fanout: int = Field(default=3, ge=1, le=10)
    enable_hosted_runner: bool = True
    hosted_runner_interval_seconds: float = Field(default=2.0, ge=0.2, le=300)
    approval_pin: str = ""
    enable_muse_direct_runner: bool = True
    enable_scheduler: bool = True
    scheduler_interval_seconds: float = Field(default=2.0, ge=0.2, le=300)
    muse_direct_runner_interval_seconds: float = Field(default=0.5, ge=0.2, le=300)
    muse_direct_approval_interval_seconds: float = Field(default=8.0, ge=0.5, le=300)
    muse_default_proxy: str = ""
    static_dir: str = "../frontend/dist"
    novnc_dir: str = "/usr/share/novnc"

    def features(self) -> dict[str, bool]:
        return {
            "secret_dispatch": self.enable_secret_dispatch,
            "yolo": self.enable_yolo,
            "external_mcp": self.enable_external_mcp,
            "webhook": self.enable_webhook,
        }

    @model_validator(mode="after")
    def validate_production(self):
        if self.environment.lower() != "production":
            return self
        for name, value in (("JWT_SECRET", self.jwt_secret), ("DATA_ENCRYPTION_SECRET", self.data_encryption_secret)):
            if len(value.strip()) < 32 or len(set(value)) < 8 or value.lower().startswith(("change", "replace")):
                raise ValueError(f"{name} 必须为至少 32 位的独立随机密钥")
        if len({self.jwt_secret, self.data_encryption_secret, self.admin_password}) != 3:
            raise ValueError("管理员密码、JWT 签名密钥和数据密钥不能复用")
        if not strong_password(self.admin_password):
            raise ValueError("ADMIN_PASSWORD 请使用至少 12 位的独立强密码，不可使用模板值")
        if not self.cors_origins.strip() or "*" in self.cors_origins:
            raise ValueError("生产环境请指定 CORS_ORIGINS，不能使用通配符")
        return self


def strong_password(value: str) -> bool:
    return (len(value.strip()) >= 12 and len(set(value)) >= 6
            and not value.lower().startswith(("change-this", "replace-with"))
            and len(value.encode("utf-8")) <= 72)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Build and cache the process-wide settings instance."""
    return Settings()


settings = get_settings()
