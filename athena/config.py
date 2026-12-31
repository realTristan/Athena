"""Configuration, read from environment variables or a `.env` file."""

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError

from athena.constants import DEFAULT_PREFIX

DATABASE_DRIVER = "mysql+asyncmy"
INVALID_DATABASE_URL = f"The database URL has to start with {DATABASE_DRIVER}://"


class Config(BaseSettings):
    """What Athena needs to start. Every variable is prefixed with `ATHENA_`."""

    model_config = SettingsConfigDict(env_file=".env", env_prefix="ATHENA_", extra="ignore")

    discord_token: SecretStr = Field(min_length=1)
    database_url: SecretStr = Field(min_length=1)
    command_prefix: str = Field(default=DEFAULT_PREFIX, min_length=1)
    log_level: str = "INFO"

    @field_validator("database_url")
    @classmethod
    def check_database_url(cls, value: SecretStr) -> SecretStr:
        try:
            driver = make_url(value.get_secret_value()).drivername
        except ArgumentError:
            raise ValueError(INVALID_DATABASE_URL) from None

        if driver != DATABASE_DRIVER:
            raise ValueError(INVALID_DATABASE_URL)

        return value
