"""Configuration, read from environment variables or a `.env` file."""

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

from athena.constants import DEFAULT_PREFIX


class Config(BaseSettings):
    """What Athena needs to start. Every variable is prefixed with `ATHENA_`."""

    model_config = SettingsConfigDict(env_file=".env", env_prefix="ATHENA_", extra="ignore")

    discord_token: SecretStr = Field(min_length=1)
    database_url: SecretStr = Field(min_length=1)
    command_prefix: str = Field(default=DEFAULT_PREFIX, min_length=1)
    log_level: str = "INFO"
