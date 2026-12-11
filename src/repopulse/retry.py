"""A decorator that re-runs an async function when it fails for a temporary reason.

Usage:
    @retry(attempts=3, base_delay=0.5)
    async def fetch(): ...

If `fetch()` raises one of the `retry_on` errors, we wait and try again, doubling the
wait each time (0.5 s, 1 s, 2 s, ...). This is called *exponential backoff*: it gives a
struggling server or a shaky network time to recover instead of hammering it.
Any other error (e.g. "repo not found") is raised immediately: retrying won't fix it.
"""

import asyncio
import functools
from collections.abc import Awaitable, Callable

from repopulse.errors import NetworkError, ServerError

# Tests replace this with a no-op so they don't actually wait.
_sleep = asyncio.sleep

TEMPORARY_ERRORS: tuple[type[Exception], ...] = (NetworkError, ServerError)


def retry[**P, R](
    *,
    attempts: int = 3,
    base_delay: float = 0.5,
    retry_on: tuple[type[Exception], ...] = TEMPORARY_ERRORS,
) -> Callable[[Callable[P, Awaitable[R]]], Callable[P, Awaitable[R]]]:
    """Build the decorator. (`retry(...)` returns a decorator, which returns a wrapper.)"""
    if attempts < 1:
        raise ValueError("attempts must be at least 1")

    def decorator(func: Callable[P, Awaitable[R]]) -> Callable[P, Awaitable[R]]:
        @functools.wraps(func)  # keep the original name/docstring on the wrapper
        async def wrapper(*args: P.args, **kwargs: P.kwargs) -> R:
            for attempt in range(1, attempts + 1):
                try:
                    return await func(*args, **kwargs)
                except retry_on:
                    if attempt == attempts:
                        raise  # out of attempts: let the caller see the last error
                    await _sleep(base_delay * 2 ** (attempt - 1))
            raise AssertionError("unreachable")  # the loop always returns or raises

        return wrapper

    return decorator
