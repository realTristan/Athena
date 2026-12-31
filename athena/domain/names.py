"""Player, map and nickname text."""

from datetime import UTC, datetime

from athena.constants import MAX_MAP_NAME_LENGTH, MAX_NAME_LENGTH, MAX_NICKNAME_LENGTH
from athena.errors import AthenaError


def without_quotes(text: str) -> str:
    """Turn `"Big Bob"` into `Big Bob`. A single quote mark is part of the name."""
    is_quoted = len(text) > 1 and text.startswith('"') and text.endswith('"')

    if is_quoted:
        return text[1:-1]

    return text


def clean_text(text: str, *, what: str, max_length: int) -> str:
    """Drop extra spaces and any quotes around the text, then check the length."""
    cleaned = " ".join(without_quotes(text.strip()).split())

    if not cleaned:
        raise AthenaError(f"The {what} can't be empty.")

    if len(cleaned) > max_length:
        raise AthenaError(f"The {what} can't be longer than {max_length} characters.")

    return cleaned


def clean_player_name(name: str) -> str:
    return clean_text(name, what="name", max_length=MAX_NAME_LENGTH)


def default_player_name(display_name: str) -> str:
    """A name for someone who registered without picking one."""
    return " ".join(display_name.split())[:MAX_NAME_LENGTH].strip() or "Player"


def clean_map_name(name: str) -> str:
    return clean_text(name, what="map name", max_length=MAX_MAP_NAME_LENGTH)


def find_name(wanted: str, names: list[str]) -> str | None:
    """Find a name, ignoring upper and lower case."""
    folded = " ".join(wanted.split()).casefold()

    for name in names:
        if name.casefold() == folded:
            return name

    return None


def search_name(wanted: str, names: list[str]) -> str | None:
    """Find a name from all of it, or from a part that only fits one name."""
    exact = find_name(wanted, names)

    if exact is not None:
        return exact

    folded = " ".join(wanted.split()).casefold()
    matches = [name for name in names if folded in name.casefold()]

    if len(matches) != 1:
        return None

    return matches[0]


def mention(user_id: int) -> str:
    """Text that Discord shows as the user's name."""
    return f"<@{user_id}>"


def channel_mention(channel_id: int) -> str:
    return f"<#{channel_id}>"


def role_mention(role_id: int) -> str:
    return f"<@&{role_id}>"


def relative_time(moment: datetime) -> str:
    """Text that Discord shows as "in 3 hours". The time has to be UTC without a timezone."""
    return f"<t:{int(moment.replace(tzinfo=UTC).timestamp())}:R>"


def nickname_for(name: str, elo: int) -> str:
    """The `name [elo]` nickname, cut to fit Discord's limit."""
    suffix = f" [{elo}]"
    room_for_name = MAX_NICKNAME_LENGTH - len(suffix)

    return name[:room_for_name].rstrip() + suffix
