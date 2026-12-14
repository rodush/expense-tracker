"""The selection of ledger expenses that a report or export covers."""

from __future__ import annotations

import calendar
from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import date

from app.services.errors import ServiceError


@dataclass(frozen=True)
class ExpenseFilters:
    categories: Sequence[str] = ()
    people: Sequence[str] = ()
    date_from: date | None = None
    date_to: date | None = None
    year: int | None = None
    month: int | None = None

    @property
    def is_filtered(self) -> bool:
        return bool(
            self.categories
            or self.people
            or self.date_from
            or self.date_to
            or self.year is not None
            or self.month is not None
        )

    def with_date_range(self) -> ExpenseFilters:
        """Validate the dates and express a year or month as a date range."""
        if self.month is not None and not 1 <= self.month <= 12:
            raise ServiceError(400, "Month must be between 1 and 12.")
        if self.year is not None and not 1 <= self.year <= 9999:
            raise ServiceError(400, "Year must be between 1 and 9999.")
        if self.month is not None and self.year is None:
            raise ServiceError(400, "A year is required when filtering by month.")
        if self.year is not None and (self.date_from or self.date_to):
            raise ServiceError(
                400, "Use either a date range or a year/month filter, not both."
            )
        date_from, date_to = self.date_from, self.date_to
        if self.year is not None:
            first_month, last_month = (
                (1, 12) if self.month is None else (self.month, self.month)
            )
            date_from = date(self.year, first_month, 1)
            last_day = calendar.monthrange(self.year, last_month)[1]
            date_to = date(self.year, last_month, last_day)
        if date_from is not None and date_to is not None and date_from > date_to:
            raise ServiceError(400, "The start date must not be after the end date.")
        return replace(self, date_from=date_from, date_to=date_to)
