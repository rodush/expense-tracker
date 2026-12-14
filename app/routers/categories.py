from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel

from app.dependencies import get_category_service
from app.services.category_catalog import CategoryCatalog
from app.services.category_service import CategoryService

router = APIRouter()

Categories = Annotated[CategoryService, Depends(get_category_service)]


class NewCategory(BaseModel):
    name: str


def _payload(catalog: CategoryCatalog) -> dict[str, Any]:
    return {"categories": list(catalog.names), "fallback_category": catalog.fallback}


@router.get("/categories")
def list_categories(service: Categories) -> dict[str, Any]:
    return _payload(service.catalog())


@router.post("/categories", status_code=201)
def add_category(category: NewCategory, service: Categories) -> dict[str, Any]:
    return _payload(service.add(category.name))


@router.delete("/categories")
def remove_category(
    # A query parameter, because a name may contain slashes.
    name: Annotated[str, Query()],
    service: Categories,
) -> dict[str, Any]:
    return _payload(service.remove(name))
