"""Fixtures for tests that need a server with a lobby in it."""

import pytest

from athena.services.container import Services
from tests.services.helpers import EVERYONE, create_lobby, register


@pytest.fixture
async def ready(services: Services) -> Services:
    """Services for a server with four registered players and a lobby for four."""
    await register(services, EVERYONE)
    await create_lobby(services)

    return services
