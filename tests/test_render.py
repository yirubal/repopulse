from datetime import UTC, datetime, timedelta

import pytest

from repopulse.render import short_age, time_ago

NOW = datetime(2026, 12, 10, 12, 0, tzinfo=UTC)


@pytest.mark.parametrize(
    ("delta", "expected"),
    [
        (timedelta(seconds=5), "just now"),
        (timedelta(minutes=1), "1 minute ago"),
        (timedelta(hours=3), "3 hours ago"),
        (timedelta(days=2), "2 days ago"),
        (timedelta(days=65), "2 months ago"),
        (timedelta(days=800), "2 years ago"),
    ],
)
def test_time_ago(delta: timedelta, expected: str) -> None:
    assert time_ago(NOW - delta, NOW) == expected


def test_time_ago_none() -> None:
    assert time_ago(None, NOW) == "never"


@pytest.mark.parametrize(
    ("delta", "expected"),
    [
        (timedelta(minutes=5), "now"),
        (timedelta(hours=9), "9h"),
        (timedelta(days=3), "3d"),
        (timedelta(days=70), "2mo"),
        (timedelta(days=400), "1y"),
    ],
)
def test_short_age(delta: timedelta, expected: str) -> None:
    assert short_age(NOW - delta, NOW) == expected
    assert short_age(None, NOW) == "–"
