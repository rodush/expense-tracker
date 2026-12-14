"""The categories an expense can be assigned to."""

from __future__ import annotations

from dataclasses import dataclass, replace

from app.services.errors import ServiceError

# Both limits keep the list usable and the categorization prompt small.
MAX_CATEGORIES = 100
MAX_CATEGORY_NAME_LENGTH = 50


@dataclass(frozen=True)
class CategoryCatalog:
    """The assignable category names, one of which is the fallback.

    Immutable: a change returns a new catalog.
    """

    names: tuple[str, ...]
    fallback: str

    def __post_init__(self) -> None:
        if self.fallback not in self.names:
            object.__setattr__(self, "names", (*self.names, self.fallback))

    def add(self, name: str) -> CategoryCatalog:
        name = _validated_name(name)
        if name.casefold() in {existing.casefold() for existing in self.names}:
            raise ServiceError(409, "This category already exists.")
        if len(self.names) >= MAX_CATEGORIES:
            raise ServiceError(400, f"At most {MAX_CATEGORIES} categories are allowed.")
        return replace(self, names=(*self.names, name))

    def remove(self, name: str) -> CategoryCatalog:
        if name not in self.names:
            raise ServiceError(404, "Category not found.")
        if name == self.fallback:
            raise ServiceError(
                400,
                "The fallback category receives unrecognized expenses "
                "and cannot be removed.",
            )
        return replace(
            self, names=tuple(existing for existing in self.names if existing != name)
        )


def _validated_name(name: str) -> str:
    name = name.strip()
    if not name:
        raise ServiceError(400, "Enter a category name.")
    if len(name) > MAX_CATEGORY_NAME_LENGTH:
        raise ServiceError(
            400,
            f"A category name has at most {MAX_CATEGORY_NAME_LENGTH} characters.",
        )
    # Names are listed comma-separated in settings and in the categorization prompt.
    if "," in name or not name.isprintable():
        raise ServiceError(
            400, "A category name cannot contain commas or control characters."
        )
    return name
