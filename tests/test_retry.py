import pytest

from repopulse.errors import NetworkError, RepoNotFoundError, ServerError
from repopulse.retry import retry


class Flaky:
    """Fails `failures` times with `error`, then succeeds."""

    def __init__(self, failures: int, error: Exception) -> None:
        self.failures = failures
        self.error = error
        self.calls = 0

    async def __call__(self) -> str:
        self.calls += 1
        if self.calls <= self.failures:
            raise self.error
        return "ok"


async def test_succeeds_after_temporary_failures(no_retry_wait: list[float]) -> None:
    flaky = Flaky(2, NetworkError("blip"))
    assert await retry(attempts=3, base_delay=0.5)(flaky)() == "ok"
    assert flaky.calls == 3
    assert no_retry_wait == [0.5, 1.0]  # exponential backoff: 0.5, then doubled


async def test_gives_up_after_last_attempt(no_retry_wait: list[float]) -> None:
    flaky = Flaky(10, ServerError("500"))
    with pytest.raises(ServerError):
        await retry(attempts=3)(flaky)()
    assert flaky.calls == 3
    assert len(no_retry_wait) == 2  # no wait after the final failure


async def test_permanent_errors_are_not_retried(no_retry_wait: list[float]) -> None:
    flaky = Flaky(1, RepoNotFoundError("404"))
    with pytest.raises(RepoNotFoundError):
        await retry(attempts=3)(flaky)()
    assert flaky.calls == 1
    assert no_retry_wait == []


def test_wraps_keeps_function_name() -> None:
    @retry()
    async def fetch_something() -> None:
        """Docs."""

    assert fetch_something.__name__ == "fetch_something"
    assert fetch_something.__doc__ == "Docs."


def test_attempts_must_be_positive() -> None:
    with pytest.raises(ValueError):
        retry(attempts=0)
