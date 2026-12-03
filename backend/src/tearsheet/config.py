"""Application settings, read from `TEARSHEET_*` environment variables."""

from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    """Runtime configuration.

    Values come from the process environment only. Nothing is read from a file here, so
    a strategy process can be started with a clean environment and see no secrets.
    """

    model_config = SettingsConfigDict(
        env_prefix="TEARSHEET_", env_ignore_empty=True, populate_by_name=True
    )

    storage_dir: Path = REPO_ROOT / "storage"
    strategies_dir: Path = REPO_ROOT / "strategies"
    holdout_start: date = date(2025, 1, 1)
    """Data from this day on is locked away for a final test. Moving it later after looking at
    results defeats the point."""
    scheduler: bool = True
    """Whether the server updates forward tests by itself after each close."""
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    sec_user_agent: str | None = None
    """Name and contact email sent to the SEC, which requires one from automated tools."""
    anthropic_api_key: SecretStr | None = Field(default=None, validation_alias="ANTHROPIC_API_KEY")
    """Lets Claude read the news for company reports. Without it they leave that part out."""
    ai_model: str = "claude-haiku-5-5"
    """The Claude model that reads the news. This is the cheapest one."""


@lru_cache
def get_settings() -> Settings:
    """Return the settings, read once per process."""
    return Settings()
