"""Where the category list defined by the household is kept."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol

from sqlalchemy.orm import sessionmaker

from app.db.repositories import CategoryRuleSetRepository


class CategoryStoreBackend(Protocol):
    def load(self) -> tuple[str, ...] | None:
        """Return the saved names, or ``None`` if none were ever saved."""
        ...

    def save(self, names: Sequence[str]) -> None: ...


class CategoryStore:
    """Non-persistent store for isolated tests and explicit injection."""

    def __init__(self) -> None:
        self._names: tuple[str, ...] | None = None

    def load(self) -> tuple[str, ...] | None:
        return self._names

    def save(self, names: Sequence[str]) -> None:
        self._names = tuple(names)


class DatabaseCategoryStore:
    """Persist each version of the category list in the application's database."""

    def __init__(self, session_factory: sessionmaker) -> None:
        self._session_factory = session_factory

    def load(self) -> tuple[str, ...] | None:
        with self._session_factory() as session:
            rule_set = CategoryRuleSetRepository(session).latest(owner_id=None)
            if rule_set is None:
                return None
            return tuple(rule["name"] for rule in rule_set.rules)

    def save(self, names: Sequence[str]) -> None:
        with self._session_factory.begin() as session:
            CategoryRuleSetRepository(session).add(
                [{"name": name} for name in names], owner_id=None
            )
