"""Application settings read from environment variables."""

from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Settings loaded from EHON_* environment variables."""

    model_config = SettingsConfigDict(env_prefix="EHON_")

    data_dir: Path = Path("./data")
    fake_models: bool = False
    keep_models_loaded: bool = False
