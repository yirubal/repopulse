from pathlib import Path

from repopulse.cache import DiskCache


class FakeClock:
    def __init__(self) -> None:
        self.now = 1_000.0

    def __call__(self) -> float:
        return self.now


def test_miss_then_hit(tmp_path: Path) -> None:
    cache = DiskCache(tmp_path, ttl_seconds=60, clock=FakeClock())
    assert cache.get("https://api.github.com/repos/a/b") is None
    cache.set("https://api.github.com/repos/a/b", {"stars": 5})
    assert cache.get("https://api.github.com/repos/a/b") == {"stars": 5}


def test_entries_expire(tmp_path: Path) -> None:
    clock = FakeClock()
    cache = DiskCache(tmp_path, ttl_seconds=60, clock=clock)
    cache.set("k", "v")
    clock.now += 60
    assert cache.get("k") == "v"  # exactly at the limit: still fresh
    clock.now += 1
    assert cache.get("k") is None


def test_file_names_are_safe_hashes(tmp_path: Path) -> None:
    cache = DiskCache(tmp_path, ttl_seconds=60)
    cache.set("https://api.github.com/repos/a/b?state=open&per_page=100", 1)
    [path] = tmp_path.glob("*.json")
    assert "/" not in path.stem and "?" not in path.stem


def test_corrupted_entry_is_a_miss(tmp_path: Path) -> None:
    cache = DiskCache(tmp_path, ttl_seconds=60)
    cache.set("k", "v")
    [path] = tmp_path.glob("*.json")
    path.write_text("{not json")
    assert cache.get("k") is None


def test_clear(tmp_path: Path) -> None:
    cache = DiskCache(tmp_path / "c", ttl_seconds=60)
    assert cache.clear() == 0  # folder doesn't exist yet
    cache.set("a", 1)
    cache.set("b", 2)
    assert cache.clear() == 2
    assert cache.get("a") is None
