"""Where the category list defined by the household is kept."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol

from sqlalchemy.orm import sessionmaker

from app.db.repositories import CategoryRuleSetRepository, DatasetRepository
from app.services.category_catalog import CategoryCatalog


@dataclass(frozen=True)
class SavedCategoryList:
    names: tuple[str, ...]
    # None for a list saved before the fallback was saved with it.
    fallback: str | None


class CategoryStoreBackend(Protocol):
    def load(self) -> SavedCategoryList | None:
        """Return the saved list, or ``None`` if none was ever saved."""
        ...

    def save(self, catalog: CategoryCatalog) -> None: ...

    def rename(self, catalog: CategoryCatalog, category: str, new_name: str) -> int:
        """Save ``catalog`` and move saved expenses from ``category`` to ``new_name``.

        Both happen or neither does. Returns the number of expenses moved.
        """
        ...


class ExpenseCategoryRenamer(Protocol):
    def rename_category(self, category: str, new_name: str) -> int: ...


class CategoryStore:
    """Non-persistent store for isolated tests and explicit injection.

    ``ledger`` holds the expenses whose category follows a rename.
    """

    def __init__(self, ledger: ExpenseCategoryRenamer) -> None:
        self._ledger = ledger
        self._saved: SavedCategoryList | None = None

    def load(self) -> SavedCategoryList | None:
        return self._saved

    def save(self, catalog: CategoryCatalog) -> None:
        self._saved = SavedCategoryList(catalog.names, catalog.fallback)

    def rename(self, catalog: CategoryCatalog, category: str, new_name: str) -> int:
        previous = self._saved
        self.save(catalog)
        try:
            return self._ledger.rename_category(category, new_name)
        except Exception:
            self._saved = previous
            raise


class DatabaseCategoryStore:
    """Persist each version of the category list in the application's database.

    The ledger must live in the same database, so that a rename can change the
    list and the expenses in one transaction.
    """

    def __init__(self, session_factory: sessionmaker) -> None:
        self._session_factory = session_factory

    def load(self) -> SavedCategoryList | None:
        with self._session_factory() as session:
            rule_set = CategoryRuleSetRepository(session).latest(owner_id=None)
            if rule_set is None:
                return None
            return SavedCategoryList(
                names=tuple(rule["name"] for rule in rule_set.rules),
                fallback=next(
                    (rule["name"] for rule in rule_set.rules if rule.get("fallback")),
                    None,
                ),
            )

    def save(self, catalog: CategoryCatalog) -> None:
        with self._session_factory.begin() as session:
            CategoryRuleSetRepository(session).add(_rules(catalog), owner_id=None)

    def rename(self, catalog: CategoryCatalog, category: str, new_name: str) -> int:
        with self._session_factory.begin() as session:
            renamed = DatasetRepository(session).rename_category(
                category, new_name, owner_id=None
            )
            CategoryRuleSetRepository(session).add(_rules(catalog), owner_id=None)
        return renamed


def _rules(catalog: CategoryCatalog) -> list[dict[str, Any]]:
    return [
        {"name": name, "fallback": True} if name == catalog.fallback else {"name": name}
        for name in catalog.names
    ]
