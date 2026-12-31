"""Player, map and nickname text."""

from athena.constants import MAX_MAP_NAME_LENGTH, MAX_NAME_LENGTH, MAX_NICKNAME_LENGTH
from athena.errors import AthenaError


def clean_text(text: str, *, what: str, max_length: int) -> str:
    """Collapse whitespace and check the length."""
    cleaned = " ".join(text.split())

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


def mention(user_id: int) -> str:
    """Text that Discord shows as the user's name."""
    return f"<@{user_id}>"


def nickname_for(name: str, elo: int) -> str:
    """The `name [elo]` nickname, cut to fit Discord's limit."""
    suffix = f" [{elo}]"
    room_for_name = MAX_NICKNAME_LENGTH - len(suffix)

    return name[:room_for_name].rstrip() + suffix
