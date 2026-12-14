from __future__ import annotations

from datetime import date
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Path, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from app.dependencies import get_dataset_service, get_expense_history_service
from app.routers.responses import csv_attachment
from app.services.dataset_service import DatasetService
from app.services.expense_filters import ExpenseFilters
from app.services.expense_history_service import ExpenseHistoryService

router = APIRouter()

MAX_EXPENSE_ID = 2**31 - 1
MAX_OFFSET = 2**31 - 1


class CategoryChange(BaseModel):
    category: str


def expense_filters(
    category: Annotated[list[str] | None, Query()] = None,
    who: Annotated[list[str] | None, Query()] = None,
    date_from: date | None = None,
    date_to: date | None = None,
    year: int | None = None,
    month: int | None = None,
) -> ExpenseFilters:
    return ExpenseFilters(
        categories=category or [],
        people=who or [],
        date_from=date_from,
        date_to=date_to,
        year=year,
        month=month,
    )


Filters = Annotated[ExpenseFilters, Depends(expense_filters)]
History = Annotated[ExpenseHistoryService, Depends(get_expense_history_service)]


@router.get("/expenses")
def list_expenses(
    service: History,
    filters: Filters,
    offset: Annotated[int, Query(ge=0, le=MAX_OFFSET)] = 0,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
    sort_by: Literal["date", "amount", "who", "category", "description"] = "date",
    sort_direction: Literal["asc", "desc"] = "desc",
) -> dict[str, Any]:
    return service.list_expenses(filters, offset, limit, sort_by, sort_direction)


@router.get("/expenses/summary")
def expenses_summary(service: History, filters: Filters) -> dict[str, Any]:
    return service.summary(filters)


@router.get("/expenses/filter-options")
def expense_filter_options(service: History) -> dict[str, Any]:
    return service.filter_options()


@router.get("/expenses/export")
def export_expenses(service: History, filters: Filters) -> StreamingResponse:
    suffix = "filtered" if filters.is_filtered else "all"
    return csv_attachment(service.export_csv(filters), f"expenses-{suffix}.csv")


@router.get("/categories")
def assignable_categories(
    service: Annotated[ExpenseHistoryService, Depends(get_expense_history_service)],
) -> dict[str, list[str]]:
    return {"categories": list(service.allowed_categories)}


@router.patch("/expenses/{expense_id}")
def recategorize_expense(
    expense_id: Annotated[int, Path(ge=1, le=MAX_EXPENSE_ID)],
    change: CategoryChange,
    service: Annotated[ExpenseHistoryService, Depends(get_expense_history_service)],
) -> dict[str, Any]:
    return service.recategorize_expense(expense_id, change.category)


@router.get("/datasets/{dataset_id}/summary")
def dataset_summary(
    dataset_id: str,
    service: Annotated[DatasetService, Depends(get_dataset_service)],
    category: Annotated[list[str] | None, Query()] = None,
    who: Annotated[list[str] | None, Query()] = None,
) -> dict[str, Any]:
    return service.summarize(dataset_id, category, who)


@router.get("/datasets/{dataset_id}/export")
def export_dataset(
    dataset_id: str,
    service: Annotated[DatasetService, Depends(get_dataset_service)],
    category: Annotated[list[str] | None, Query()] = None,
    who: Annotated[list[str] | None, Query()] = None,
) -> StreamingResponse:
    content, filtered = service.export_csv(dataset_id, category, who)
    suffix = "filtered" if filtered else "full"
    return csv_attachment(content, f"dataset_{dataset_id}-{suffix}.csv")
