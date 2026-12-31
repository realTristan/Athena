"""Start the bot with `python -m athena`."""

import logging
import sys

from pydantic import ValidationError

from athena.bot import AthenaBot
from athena.config import Config

MISSING_CONFIG = "Athena can't start. Check these settings in your .env file:"


def load_config() -> Config:
    """Read the config, or exit saying which settings are wrong without printing their values."""
    try:
        return Config()
    except ValidationError as error:
        names = [f"ATHENA_{problem['loc'][0]}".upper() for problem in error.errors()]
        sys.exit(f"{MISSING_CONFIG} {', '.join(names)}")


def main() -> None:
    config = load_config()
    bot = AthenaBot(config)

    bot.run(
        config.discord_token.get_secret_value(),
        log_level=logging.getLevelNamesMapping().get(config.log_level.upper(), logging.INFO),
        root_logger=True,
    )


if __name__ == "__main__":
    main()
