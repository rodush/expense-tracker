from __future__ import annotations

import logging
from decimal import Decimal
from typing import Any

from app.services.category_service import CategoryService
from app.services.csv_export import rows_to_csv
from app.services.dataset_store import ExpenseNotFoundError, LedgerStoreBackend
from app.services.errors import ServiceError
from app.services.expense_filters import ExpenseFilters

logger = logging.getLogger("expense_tracker")


class ExpenseHistoryService:
    """Query the durable expense ledger across all uploaded statements."""

    def __init__(
        self, ledger_store: LedgerStoreBackend, categories: CategoryService
    ) -> None:
        self.ledger_store = ledger_store
        self.categories = categories

    def _resolve(self, filters: ExpenseFilters) -> ExpenseFilters:
        """Check the selected values against the ledger and resolve the dates."""
        options = self.ledger_store.expense_filter_options()
        unknown_categories = sorted(
            set(filters.categories) - set(options["categories"])
        )
        if unknown_categories:
            raise ServiceError(
                400, f"Invalid category filter: {', '.join(unknown_categories)}"
            )
        unknown_people = sorted(set(filters.people) - set(options["who"]))
        if unknown_people:
            raise ServiceError(400, f"Invalid who filter: {', '.join(unknown_people)}")
        return filters.with_date_range()

    def list_expenses(
        self,
        filters: ExpenseFilters,
        offset: int = 0,
        limit: int = 100,
        sort_by: str = "date",
        sort_direction: str = "desc",
    ) -> dict[str, Any]:
        selected = self._resolve(filters)
        items, total_count = self.ledger_store.list_expenses(
            selected.categories,
            selected.people,
            selected.date_from,
            selected.date_to,
            offset,
            limit,
            sort_by,
            sort_direction,
        )
        return {
            "items": items,
            "total_count": total_count,
            "offset": offset,
            "limit": limit,
        }

    def summary(self, filters: ExpenseFilters) -> dict[str, Any]:
        selected = self._resolve(filters)
        aggregate = self.ledger_store.summarize_expenses(
            selected.categories,
            selected.people,
            selected.date_from,
            selected.date_to,
        )
        total = Decimal(aggregate["total_amount"])
        category_groups = aggregate["categories"]
        for item in category_groups:
            item["amount"] = float(item["amount"])
            item["percentage"] = (
                round(item["amount"] / float(total) * 100, 2) if total else 0.0
            )
        return {
            "total_amount": float(total),
            "expense_count": aggregate["expense_count"],
            "categories": category_groups,
            "who": [
                {**item, "amount": float(item["amount"])} for item in aggregate["who"]
            ],
            "applied_filters": {
                "category": selected.categories,
                "who": selected.people,
                "date_from": (
                    selected.date_from.isoformat() if selected.date_from else None
                ),
                "date_to": selected.date_to.isoformat() if selected.date_to else None,
                "year": selected.year,
                "month": selected.month,
            },
        }

    def filter_options(self) -> dict[str, list[Any]]:
        return self.ledger_store.expense_filter_options()

    def recategorize_expense(self, expense_id: int, category: str) -> dict[str, Any]:
        """Replace an expense's category with another assignable one."""
        if category not in self.categories.catalog().names:
            raise ServiceError(400, "Invalid category.")
        log_context = {"operation": "recategorize", "expense_id": expense_id}
        try:
            expense = self.ledger_store.update_category(expense_id, category)
        except ExpenseNotFoundError as exc:
            logger.warning("expense.not_found", extra=log_context)
            raise ServiceError(404, "Expense not found.") from exc
        logger.info("expense.recategorized", extra=log_context)
        return expense

    def export_csv(self, filters: ExpenseFilters) -> str:
        selected = self._resolve(filters)
        items, _ = self.ledger_store.list_expenses(
            selected.categories,
            selected.people,
            selected.date_from,
            selected.date_to,
            offset=0,
            limit=None,
        )
        return rows_to_csv(
            [
                {key: value for key, value in item.items() if key != "expense_id"}
                for item in items
            ]
        )
