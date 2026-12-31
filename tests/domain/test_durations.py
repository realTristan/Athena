from datetime import timedelta

import pytest

from athena.constants import MAX_BAN_DAYS
from athena.domain.durations import (
    DURATION_TOO_LONG,
    DURATION_TOO_SHORT,
    INVALID_DURATION,
    parse_duration,
)
from athena.errors import AthenaError


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("1s", timedelta(seconds=1)),
        ("30m", timedelta(minutes=30)),
        ("1:30", timedelta(seconds=90)),
        ("1.5h", timedelta(minutes=90)),
        ("1d12h", timedelta(days=1, hours=12)),
        ("1 day, 2 hours", timedelta(days=1, hours=2)),
        ("  5M  ", timedelta(minutes=5)),
        (f"{MAX_BAN_DAYS}d", timedelta(days=MAX_BAN_DAYS)),
    ],
)
def test_readable_lengths(text: str, expected: timedelta) -> None:
    assert parse_duration(text) == expected


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("", INVALID_DURATION),
        ("   ", INVALID_DURATION),
        ("forever", INVALID_DURATION),
        ("5m please", INVALID_DURATION),
        ("1e5", INVALID_DURATION),
        ("nan", INVALID_DURATION),
        ("0", INVALID_DURATION),
        ("10", INVALID_DURATION),
        ("0s", DURATION_TOO_SHORT),
        ("0.5s", DURATION_TOO_SHORT),
        ("-5m", DURATION_TOO_SHORT),
        (f"{MAX_BAN_DAYS}d1s", DURATION_TOO_LONG),
        ("9" * 300 + "d", DURATION_TOO_LONG),
    ],
)
def test_unusable_lengths(text: str, message: str) -> None:
    with pytest.raises(AthenaError) as error:
        parse_duration(text)

    assert error.value.message == message
