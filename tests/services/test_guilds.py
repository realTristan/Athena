import pytest

from athena.constants import MAX_ELO, MAX_ELO_ROLES_PER_GUILD
from athena.database.models import GuildSettings
from athena.errors import AthenaError
from athena.services.container import Services
from tests.services.helpers import GUILD, OTHER_GUILD, run_together

ROLE = 50
CHANNEL = 60


def values(settings: GuildSettings) -> dict[str, object]:
    return {column.name: getattr(settings, column.name) for column in GuildSettings.__table__.c}


async def test_unsaved_defaults_match_a_stored_row(services: Services) -> None:
    unsaved = await services.guilds.settings(GUILD)
    await services.guilds.update(GUILD)
    stored = await services.guilds.settings(GUILD)

    assert values(unsaved) == values(stored)
    assert stored.self_rename is True
    assert stored.match_channels is False


async def test_update_only_changes_what_it_is_given(services: Services) -> None:
    await services.guilds.update(GUILD, mod_role_id=ROLE, self_rename=False)
    await services.guilds.update(GUILD, admin_role_id=ROLE + 1)

    settings = await services.guilds.settings(GUILD)
    other_settings = await services.guilds.settings(OTHER_GUILD)

    assert (settings.mod_role_id, settings.admin_role_id) == (ROLE, ROLE + 1)
    assert settings.self_rename is False
    assert other_settings.mod_role_id is None


async def test_parallel_updates_all_land(services: Services) -> None:
    """The first ones also race to create the row."""
    for _ in range(3):
        await run_together(
            services.guilds.update(GUILD, mod_role_id=ROLE),
            services.guilds.update(GUILD, admin_role_id=ROLE),
            services.guilds.update(GUILD, register_role_id=ROLE),
            services.guilds.update(GUILD, self_rename=False),
            services.guilds.update(GUILD, match_channels=True),
        )

    settings = await services.guilds.settings(GUILD)

    assert settings.mod_role_id == settings.admin_role_id == settings.register_role_id == ROLE
    assert settings.self_rename is False
    assert settings.match_channels is True


async def test_elo_roles_are_sorted_and_per_guild(services: Services) -> None:
    await services.guilds.add_elo_role(GUILD, 1, 100)
    await services.guilds.add_elo_role(GUILD, 2, -MAX_ELO)
    await services.guilds.add_elo_role(GUILD, 3, MAX_ELO)
    await services.guilds.add_elo_role(OTHER_GUILD, 4, 0)

    elo_roles = await services.guilds.elo_roles(GUILD)

    assert [elo_role.role_id for elo_role in elo_roles] == [2, 1, 3]


async def test_refused_elo_roles(services: Services) -> None:
    await services.guilds.add_elo_role(GUILD, ROLE, 100)

    with pytest.raises(AthenaError, match="already an elo role"):
        await services.guilds.add_elo_role(GUILD, ROLE, 200)

    for elo_level in (MAX_ELO + 1, -MAX_ELO - 1):
        with pytest.raises(AthenaError, match="Elo has to be between"):
            await services.guilds.add_elo_role(GUILD, ROLE + 1, elo_level)


async def test_elo_role_limit_holds_in_parallel(services: Services) -> None:
    attempts = MAX_ELO_ROLES_PER_GUILD + 3
    _, refused = await run_together(
        *(services.guilds.add_elo_role(GUILD, role_id, 0) for role_id in range(1, attempts + 1))
    )

    assert len(refused) == 3
    assert "can't have more than" in refused[0].message
    assert len(await services.guilds.elo_roles(GUILD)) == MAX_ELO_ROLES_PER_GUILD


async def test_remove_elo_role(services: Services) -> None:
    await services.guilds.add_elo_role(GUILD, ROLE, 100)

    with pytest.raises(AthenaError, match="not an elo role"):
        await services.guilds.remove_elo_role(OTHER_GUILD, ROLE)

    await services.guilds.remove_elo_role(GUILD, ROLE)

    assert await services.guilds.elo_roles(GUILD) == []


async def test_forget_role(services: Services) -> None:
    await services.guilds.update(
        GUILD, mod_role_id=ROLE, register_role_id=ROLE, admin_role_id=ROLE + 1
    )
    await services.guilds.add_elo_role(GUILD, ROLE, 100)
    await services.guilds.add_elo_role(GUILD, ROLE + 1, 200)
    await services.guilds.forget_role(GUILD, ROLE)

    settings = await services.guilds.settings(GUILD)
    elo_roles = await services.guilds.elo_roles(GUILD)

    assert settings.mod_role_id is None
    assert settings.register_role_id is None
    assert settings.admin_role_id == ROLE + 1
    assert [elo_role.role_id for elo_role in elo_roles] == [ROLE + 1]


async def test_forget_channel(services: Services) -> None:
    await services.guilds.update(
        GUILD, register_channel_id=CHANNEL, match_log_channel_id=CHANNEL + 1
    )
    await services.guilds.forget_channel(GUILD, CHANNEL)

    settings = await services.guilds.settings(GUILD)

    assert settings.register_channel_id is None
    assert settings.match_log_channel_id == CHANNEL + 1
