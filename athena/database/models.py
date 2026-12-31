"""The tables, as SQLAlchemy models."""

from datetime import datetime
from typing import Any

from sqlalchemy import BigInteger, DateTime, Enum, ForeignKey, Index, String, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

from athena.constants import (
    DEFAULT_LOSS_ELO,
    DEFAULT_PARTY_SIZE,
    DEFAULT_QUEUE_SIZE,
    DEFAULT_WIN_ELO,
    MAX_BAN_REASON_LENGTH,
    MAX_MAP_NAME_LENGTH,
    MAX_NAME_LENGTH,
)
from athena.domain.enums import MatchStatus, TeamColour

TABLE_OPTIONS = {"mysql_engine": "InnoDB", "mysql_charset": "utf8mb4"}

# The default collation says "Cafe" equals "Café", and that every emoji is the same.
EXACT_COLLATION = "utf8mb4_bin"


def enum_column(enum_class: type) -> Enum:
    """Store an enum's value as plain text."""
    return Enum(
        enum_class,
        native_enum=False,
        length=20,
        values_callable=lambda members: [member.value for member in members],
    )


class Base(DeclarativeBase):
    """Every table uses InnoDB, because the bot depends on row locks and foreign keys."""

    __table_args__: Any = TABLE_OPTIONS


class GuildSettings(Base):
    __tablename__ = "guild_settings"

    guild_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    register_role_id: Mapped[int | None] = mapped_column(BigInteger)
    register_channel_id: Mapped[int | None] = mapped_column(BigInteger)
    match_log_channel_id: Mapped[int | None] = mapped_column(BigInteger)
    mod_role_id: Mapped[int | None] = mapped_column(BigInteger)
    admin_role_id: Mapped[int | None] = mapped_column(BigInteger)
    self_rename: Mapped[bool] = mapped_column(default=True)
    match_channels: Mapped[bool] = mapped_column(default=False)


class EloRole(Base):
    __tablename__ = "elo_roles"

    guild_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    role_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    elo_level: Mapped[int]


class Lobby(Base):
    """A channel people can queue in."""

    __tablename__ = "lobbies"

    channel_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    guild_id: Mapped[int] = mapped_column(BigInteger, index=True)
    queue_size: Mapped[int] = mapped_column(default=DEFAULT_QUEUE_SIZE)
    party_size: Mapped[int] = mapped_column(default=DEFAULT_PARTY_SIZE)
    win_elo: Mapped[int] = mapped_column(default=DEFAULT_WIN_ELO)
    loss_elo: Mapped[int] = mapped_column(default=DEFAULT_LOSS_ELO)
    negative_elo: Mapped[bool] = mapped_column(default=True)
    pick_teams: Mapped[bool] = mapped_column(default=True)
    pick_map: Mapped[bool] = mapped_column(default=False)

    maps: Mapped[list["LobbyMap"]] = relationship(
        cascade="all, delete-orphan",
        lazy="selectin",
        order_by="LobbyMap.name",
    )

    @property
    def map_names(self) -> list[str]:
        return [lobby_map.name for lobby_map in self.maps]


class LobbyMap(Base):
    __tablename__ = "lobby_maps"

    lobby_id: Mapped[int] = mapped_column(
        ForeignKey("lobbies.channel_id", ondelete="CASCADE"),
        primary_key=True,
    )
    name: Mapped[str] = mapped_column(
        String(MAX_MAP_NAME_LENGTH, collation=EXACT_COLLATION),
        primary_key=True,
    )


class Player(Base):
    __tablename__ = "players"
    __table_args__ = (Index("ix_players_leaderboard", "guild_id", "elo"), TABLE_OPTIONS)

    guild_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    user_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    name: Mapped[str] = mapped_column(String(MAX_NAME_LENGTH))
    elo: Mapped[int] = mapped_column(default=0)
    wins: Mapped[int] = mapped_column(default=0)
    losses: Mapped[int] = mapped_column(default=0)

    @property
    def matches_played(self) -> int:
        return self.wins + self.losses


class Ban(Base):
    __tablename__ = "bans"

    guild_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    user_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime)
    reason: Mapped[str] = mapped_column(String(MAX_BAN_REASON_LENGTH))
    banned_by: Mapped[int] = mapped_column(BigInteger)


class Match(Base):
    """A match keeps its own copy of the elo settings, so later changes don't touch it."""

    __tablename__ = "matches"
    __table_args__ = (UniqueConstraint("guild_id", "number"), TABLE_OPTIONS)

    id: Mapped[int] = mapped_column(primary_key=True)
    guild_id: Mapped[int] = mapped_column(BigInteger)
    number: Mapped[int]
    map_name: Mapped[str | None] = mapped_column(String(MAX_MAP_NAME_LENGTH))
    win_elo: Mapped[int]
    loss_elo: Mapped[int]
    negative_elo: Mapped[bool]
    status: Mapped[MatchStatus] = mapped_column(
        enum_column(MatchStatus),
        default=MatchStatus.ONGOING,
    )
    winner: Mapped[TeamColour | None] = mapped_column(enum_column(TeamColour))
    category_id: Mapped[int | None] = mapped_column(BigInteger)

    players: Mapped[list["MatchPlayer"]] = relationship(
        cascade="all, delete-orphan",
        lazy="selectin",
        order_by="MatchPlayer.position",
    )

    def team(self, colour: TeamColour) -> list[int]:
        """The ids of a team's players, captain first."""
        return [player.user_id for player in self.players if player.team is colour]

    @property
    def winning_team(self) -> list[int]:
        """The ids of the winners, or nobody if there's no result yet."""
        if self.winner is None:
            return []

        return self.team(self.winner)


class MatchPlayer(Base):
    """Someone's spot in a match. Position 0 is the captain."""

    __tablename__ = "match_players"
    __table_args__ = (UniqueConstraint("match_id", "team", "position"), TABLE_OPTIONS)

    match_id: Mapped[int] = mapped_column(
        ForeignKey("matches.id", ondelete="CASCADE"),
        primary_key=True,
    )
    user_id: Mapped[int] = mapped_column(
        BigInteger,
        primary_key=True,
        autoincrement=False,
        index=True,
    )
    team: Mapped[TeamColour] = mapped_column(enum_column(TeamColour))
    position: Mapped[int]
    elo_change: Mapped[int] = mapped_column(default=0)
