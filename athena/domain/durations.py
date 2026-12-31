"""Ban lengths, such as `30m` or `1d12h`."""

from datetime import timedelta

from pytimeparse.timeparse import timeparse

from athena.constants import MAX_BAN_DAYS
from athena.errors import AthenaError

MAX_DURATION = timedelta(days=MAX_BAN_DAYS)

INVALID_DURATION = "I can't read that length. Try something like `30m`, `12h` or `1d12h`."
DURATION_TOO_SHORT = "The length has to be at least a second."
DURATION_TOO_LONG = f"The longest ban is {MAX_BAN_DAYS:,} days."


def parse_duration(text: str) -> timedelta:
    """Turn `1d12h` into a timedelta, or explain what's wrong with it."""
    seconds = timeparse(text.strip())

    if seconds is None:
        raise AthenaError(INVALID_DURATION)

    if seconds < 1:
        raise AthenaError(DURATION_TOO_SHORT)

    if seconds > MAX_DURATION.total_seconds():
        raise AthenaError(DURATION_TOO_LONG)

    return timedelta(seconds=seconds)
