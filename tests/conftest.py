"""Shared fixtures. Database tests need a local MySQL or MariaDB they can wipe."""

import os
from collections.abc import AsyncIterator

import pytest
from sqlalchemy.engine import make_url

from athena.bot import AthenaBot
from athena.database.connection import Database
from athena.services.container import Services, build_services
from tests.bot_runner import offline_bot

DEFAULT_TEST_DATABASE_URL = (
    "mysql+asyncmy://athena:athena@127.0.0.1:3306/athena_test?charset=utf8mb4"
)
TEST_DATABASE_URL = os.environ.get("ATHENA_TEST_DATABASE_URL", DEFAULT_TEST_DATABASE_URL)

LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}
TEST_DATABASE_PREFIX = "athena_test"


def check_safe_to_wipe(url: str) -> None:
    """The tests drop every table, so only let them near a local test database."""
    parsed = make_url(url)

    if parsed.host not in LOCAL_HOSTS:
        pytest.exit("Tests only run against a local database.", returncode=1)

    if not (parsed.database or "").startswith(TEST_DATABASE_PREFIX):
        pytest.exit(f"The test database has to start with {TEST_DATABASE_PREFIX}.", returncode=1)


@pytest.fixture
async def database() -> AsyncIterator[Database]:
    """An empty database for each test."""
    check_safe_to_wipe(TEST_DATABASE_URL)

    test_database = Database(TEST_DATABASE_URL)
    await test_database.drop_tables()
    await test_database.create_tables()

    yield test_database

    await test_database.drop_tables()
    await test_database.close()


@pytest.fixture
def services(database: Database) -> Services:
    return build_services(database)


@pytest.fixture
async def bot(database: Database) -> AsyncIterator[AthenaBot]:
    """A bot with every command loaded that never connects to Discord."""
    async with offline_bot(TEST_DATABASE_URL) as test_bot:
        yield test_bot
