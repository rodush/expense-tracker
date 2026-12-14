from __future__ import annotations

import logging
import threading
from collections.abc import Callable

from app.services.category_catalog import CategoryCatalog
from app.services.category_store import CategoryStoreBackend

logger = logging.getLogger("expense_tracker")


class CategoryService:
    """Read and change the categories expenses can be assigned to.

    The configured categories and fallback apply until the list is first
    changed; the saved list and its fallback replace them from then on.
    """

    def __init__(
        self,
        store: CategoryStoreBackend,
        configured_names: tuple[str, ...],
        fallback: str,
    ) -> None:
        self.store = store
        self._configured_names = configured_names
        self._fallback = fallback
        # Changes read and then write the whole list, so they run one at a time.
        self._lock = threading.Lock()

    def catalog(self) -> CategoryCatalog:
        saved = self.store.load()
        if saved is None:
            return CategoryCatalog(self._configured_names, self._fallback)
        return CategoryCatalog(saved.names, saved.fallback or self._fallback)

    def add(self, name: str) -> CategoryCatalog:
        return self._change(lambda catalog: catalog.add(name), "category.added")

    def remove(self, name: str) -> CategoryCatalog:
        """Stop offering a category. Saved expenses keep it."""
        return self._change(lambda catalog: catalog.remove(name), "category.removed")

    def rename(self, name: str, new_name: str) -> CategoryCatalog:
        """Rename a listed category, on saved expenses too."""
        with self._lock:
            current = self.catalog()
            renamed = current.rename(name, new_name)
            if renamed == current:
                return current
            new_name = renamed.names[current.names.index(name)]
            expense_count = self.store.rename(renamed, name, new_name)
        logger.info(
            "category.renamed",
            extra={"operation": "categories", "record_count": expense_count},
        )
        return renamed

    def _change(
        self, change: Callable[[CategoryCatalog], CategoryCatalog], event: str
    ) -> CategoryCatalog:
        with self._lock:
            catalog = change(self.catalog())
            self.store.save(catalog)
        logger.info(event, extra={"operation": "categories"})
        return catalog
