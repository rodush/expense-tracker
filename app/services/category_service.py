from __future__ import annotations

import logging
import threading
from collections.abc import Callable

from app.services.category_catalog import CategoryCatalog
from app.services.category_store import CategoryStoreBackend

logger = logging.getLogger("expense_tracker")


class CategoryService:
    """Read and change the categories expenses can be assigned to.

    The configured categories apply until the list is first changed; the saved
    list replaces them from then on.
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
        return CategoryCatalog(
            self._configured_names if saved is None else saved, self._fallback
        )

    def add(self, name: str) -> CategoryCatalog:
        return self._change(lambda catalog: catalog.add(name), "category.added")

    def remove(self, name: str) -> CategoryCatalog:
        """Stop offering a category. Saved expenses keep it."""
        return self._change(lambda catalog: catalog.remove(name), "category.removed")

    def _change(
        self, change: Callable[[CategoryCatalog], CategoryCatalog], event: str
    ) -> CategoryCatalog:
        with self._lock:
            catalog = change(self.catalog())
            self.store.save(catalog.names)
        logger.info(event, extra={"operation": "categories"})
        return catalog
