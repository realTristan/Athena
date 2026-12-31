import logging
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from sqlalchemy.engine import make_url

from athena import __main__
from athena.__main__ import load_config, main
from athena.config import Config
from athena.constants import DEFAULT_PREFIX
from athena.database.connection import connect_options

TOKEN = "not-a-real-token"
DATABASE_URL = "mysql+asyncmy://user:hunter2@127.0.0.1/athena"


@pytest.fixture(autouse=True)
def clean_environment(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Keep the real environment and .env file out of these tests."""
    monkeypatch.chdir(tmp_path)

    for name in Config.model_fields:
        monkeypatch.delenv(f"ATHENA_{name.upper()}", raising=False)


def set_required(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ATHENA_DISCORD_TOKEN", TOKEN)
    monkeypatch.setenv("ATHENA_DATABASE_URL", DATABASE_URL)


def test_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    set_required(monkeypatch)
    config = load_config()

    assert config.discord_token.get_secret_value() == TOKEN
    assert config.database_url.get_secret_value() == DATABASE_URL
    assert config.command_prefix == DEFAULT_PREFIX
    assert config.log_level == "INFO"


def test_reads_env_file_and_ignores_unknown_settings(tmp_path: Path) -> None:
    lines = [
        f"ATHENA_DISCORD_TOKEN={TOKEN}",
        f"ATHENA_DATABASE_URL={DATABASE_URL}",
        "ATHENA_COMMAND_PREFIX=!",
        "SOMETHING_ELSE=1",
    ]
    (tmp_path / ".env").write_text("\n".join(lines))

    assert load_config().command_prefix == "!"


def test_secrets_are_not_printed(monkeypatch: pytest.MonkeyPatch) -> None:
    set_required(monkeypatch)
    printed = repr(load_config())

    assert TOKEN not in printed
    assert "hunter2" not in printed


def test_missing_settings_are_named() -> None:
    with pytest.raises(SystemExit) as stopped:
        load_config()

    message = str(stopped.value)

    assert "ATHENA_DISCORD_TOKEN" in message
    assert "ATHENA_DATABASE_URL" in message


def test_bad_settings_are_named_without_their_values(monkeypatch: pytest.MonkeyPatch) -> None:
    set_required(monkeypatch)
    monkeypatch.setenv("ATHENA_COMMAND_PREFIX", "")

    with pytest.raises(SystemExit) as stopped:
        load_config()

    message = str(stopped.value)

    assert "ATHENA_COMMAND_PREFIX" in message
    assert "ATHENA_DISCORD_TOKEN" not in message
    assert TOKEN not in message


@pytest.mark.parametrize(
    ("typed", "expected"),
    [("debug", logging.DEBUG), ("WARNING", logging.WARNING), ("loud", logging.INFO)],
)
def test_main_runs_the_bot(monkeypatch: pytest.MonkeyPatch, typed: str, expected: int) -> None:
    set_required(monkeypatch)
    monkeypatch.setenv("ATHENA_LOG_LEVEL", typed)
    bot_class = MagicMock()
    monkeypatch.setattr(__main__, "AthenaBot", bot_class)

    main()

    bot_class.return_value.run.assert_called_once_with(TOKEN, log_level=expected, root_logger=True)


@pytest.mark.parametrize(
    ("host", "allowed"), [("localhost", True), ("127.0.0.1", True), ("db.example.com", False)]
)
def test_login_without_tls_is_local_only(host: str, allowed: bool) -> None:
    url = make_url(f"mysql+asyncmy://user:password@{host}:3306/athena")

    assert connect_options(url) == {"allow_public_key_retrieval": allowed}


@pytest.mark.parametrize("url", ["nonsense", "postgresql://user:hunter2@localhost/athena"])
def test_wrong_database_url_is_named_but_not_shown(
    monkeypatch: pytest.MonkeyPatch, url: str
) -> None:
    monkeypatch.setenv("ATHENA_DISCORD_TOKEN", TOKEN)
    monkeypatch.setenv("ATHENA_DATABASE_URL", url)

    with pytest.raises(SystemExit) as stopped:
        load_config()

    assert "ATHENA_DATABASE_URL" in str(stopped.value)
    assert url not in str(stopped.value)
