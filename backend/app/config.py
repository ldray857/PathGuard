"""应用配置加载模块。"""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[2]
ENV_FILE = PROJECT_ROOT / ".env"


class Settings(BaseSettings):
    """系统运行配置。

    Attributes:
        data_mode: 数据存储模式，支持 mock 或 postgres。
        database_url: PostgreSQL 连接串。
        simulation_default_speed: 模拟回放默认倍速。
        cors_origins: 允许的跨域来源列表，逗号分隔。
        tile_api_key: 可选的底图密钥。
    """

    model_config = SettingsConfigDict(
        env_file=str(ENV_FILE) if ENV_FILE.exists() else None,
        env_file_encoding="utf-8",
        extra="ignore",
    )

    user_credentials: dict[int, SecretStr] = Field(default_factory=dict)
    device_credentials: dict[int, SecretStr] = Field(default_factory=dict)
    demo_replay: bool = False
    data_mode: Literal["mock", "postgres"] = "mock"
    database_url: str = "postgresql://sw_backend@127.0.0.1:5432/PathGuard"
    simulation_default_speed: float = 30.0
    cors_origins: str = "http://localhost:3000,http://127.0.0.1:3000,http://localhost:5173,http://127.0.0.1:5173"
    tile_api_key: str = ""

    @property
    def cors_origin_list(self) -> list[str]:
        """解析逗号分隔的 CORS 来源为列表。"""
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """获取单例配置对象。"""
    return Settings()
