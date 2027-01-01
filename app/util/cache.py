import time
from typing import overload

from sqlmodel import Session, select

from app.internal.models import Config

MAX_CACHE_ENTRIES = 1000


def bounded_set[K, V](cache: dict[K, V], key: K, value: V) -> None:
    """Insert into an in-memory cache, evicting the oldest entries past the cap."""
    _ = cache.pop(key, None)
    while len(cache) >= MAX_CACHE_ENTRIES:
        _ = cache.pop(next(iter(cache)), None)
    cache[key] = value


class SimpleCache[VT, *KTs]:
    def __init__(self) -> None:
        # per instance, otherwise every cache in the app shares one dict
        self._cache: dict[tuple[*KTs], tuple[int, VT]] = {}

    def get(self, source_ttl: int, *query: *KTs) -> VT | None:
        hit = self._cache.get(query)
        if not hit:
            return None
        cached_at, sources = hit
        if cached_at + source_ttl < time.time():
            return None
        return sources

    def get_all(self, source_ttl: int) -> dict[tuple[*KTs], VT]:
        now = int(time.time())

        return {
            query: sources
            for query, (cached_at, sources) in self._cache.items()
            if cached_at + source_ttl > now
        }

    def set(self, sources: VT, *query: *KTs):
        bounded_set(self._cache, query, (int(time.time()), sources))

    def flush(self):
        self._cache = {}


class StringConfigCache[L: str]:
    # always read from the database: other workers may have changed the value
    @overload
    def get(self, session: Session, key: L) -> str | None: ...

    @overload
    def get(self, session: Session, key: L, default: str) -> str: ...

    def get(self, session: Session, key: L, default: str | None = None) -> str | None:
        return (
            session.exec(select(Config.value).where(Config.key == key)).one_or_none()
            or default
        )

    def set(self, session: Session, key: L, value: str):
        old = session.exec(select(Config).where(Config.key == key)).one_or_none()
        if old:
            old.value = value
        else:
            old = Config(key=key, value=value)
        session.add(old)
        session.commit()

    def delete(self, session: Session, key: L):
        old = session.exec(select(Config).where(Config.key == key)).one_or_none()
        if old:
            session.delete(old)
            session.commit()

    @overload
    def get_int(self, session: Session, key: L) -> int | None: ...

    @overload
    def get_int(self, session: Session, key: L, default: int) -> int: ...

    def get_int(
        self, session: Session, key: L, default: int | None = None
    ) -> int | None:
        val = self.get(session, key)
        if val:
            return int(val)
        return default

    def set_int(self, session: Session, key: L, value: int):
        self.set(session, key, str(value))

    def get_bool(self, session: Session, key: L) -> bool | None:
        try:
            val = self.get_int(session, key)
        except ValueError:  # incase if the db has an old bool string instead of an int
            return False
        if val is not None:
            return val != 0
        return None

    def set_bool(self, session: Session, key: L, value: bool):
        self.set_int(session, key, int(value))
