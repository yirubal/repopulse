"""A tiny on-disk cache: remembers GitHub's answers for a while (the "memory").

Why: running `repopulse status` twice in a row shouldn't download everything again.
That saves time, bandwidth and rate-limit allowance.

Each answer is one JSON file named after a hash of the request URL:
    ~/.cache/repopulse/3f2a9c....json  ->  {"stored_at": 1765400000.0, "value": {...}}
"""

import hashlib
import json
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any


class DiskCache:
    def __init__(
        self,
        directory: Path,
        ttl_seconds: float,
        *,
        clock: Callable[[], float] = time.time,  # tests pass a fake clock
    ) -> None:
        self.directory = directory
        self.ttl_seconds = ttl_seconds
        self._clock = clock

    def _path_for(self, key: str) -> Path:
        # Hash the key: URLs contain characters (/, ?, &) that aren't safe in file names.
        digest = hashlib.sha256(key.encode()).hexdigest()[:32]
        return self.directory / f"{digest}.json"

    def get(self, key: str) -> Any | None:
        """The saved value, or None if missing, expired or unreadable."""
        path = self._path_for(key)
        try:
            entry = json.loads(path.read_text())
        except (OSError, ValueError):  # missing file or corrupted JSON -> treat as a miss
            return None
        if self._clock() - entry["stored_at"] > self.ttl_seconds:
            return None
        return entry["value"]

    def set(self, key: str, value: Any) -> None:
        self.directory.mkdir(parents=True, exist_ok=True)
        path = self._path_for(key)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"stored_at": self._clock(), "value": value}))
        tmp.replace(path)  # atomic swap: readers never see a half-written file

    def clear(self) -> int:
        """Delete every cached answer. Returns how many were removed."""
        if not self.directory.exists():
            return 0
        removed = 0
        for path in self.directory.glob("*.json"):
            path.unlink(missing_ok=True)
            removed += 1
        return removed
