from __future__ import annotations

import asyncio
import hashlib
import logging
from collections.abc import Awaitable, Callable
from decimal import Decimal
from pathlib import Path
from typing import Any

from app.services.dataset_store import (
    LedgerStoreBackend,
    normalize_rows,
    parse_amount,
)
from app.services.errors import ServiceError
from app.services.statement_reader import ALLOWED_EXTENSIONS, read_statement
from app.services.transaction_identity import normalize_transaction_date, record_keys

logger = logging.getLogger("expense_tracker")

MAX_UPLOAD_SIZE_BYTES = 5 * 1024 * 1024
TOO_LARGE_MESSAGE = "Uploaded file is too large."

Categorizer = Callable[[list[dict[str, Any]]], Awaitable[list[dict[str, Any]]]]
WhoResolver = Callable[[str], str]


def _is_safe_filename(filename: str | None) -> bool:
    if not filename:
        return False
    candidate = Path(filename).name
    return candidate == filename and candidate not in {"", ".", ".."}


def _is_savings_transfer(description: Any) -> bool:
    normalized_description = " ".join(str(description).casefold().split())
    return (
        "sepa overboeking" in normalized_description
        and "4265768" in normalized_description
    )


class UploadService:
    """Import a bank statement into the ledger, adding only unknown expenses."""

    def __init__(
        self,
        dataset_store: LedgerStoreBackend,
        categorize: Categorizer,
        determine_who: WhoResolver,
        transaction_date_format: str = "%Y%m%d",
    ) -> None:
        self.dataset_store = dataset_store
        self.categorize = categorize
        self.determine_who = determine_who
        self.transaction_date_format = transaction_date_format

    async def process_upload(
        self, filename: str | None, raw_content: bytes
    ) -> dict[str, Any]:
        file_extension = self._validated_extension(filename, raw_content)
        # Parsing and database work run off the event loop, which stays responsive.
        (
            columns,
            category_column_added,
            normalized_rows,
        ) = await asyncio.to_thread(self._parse, raw_content, file_extension)
        source_hash = hashlib.sha256(raw_content).hexdigest()
        existing_import = await asyncio.to_thread(
            self.dataset_store.find_import, source_hash
        )
        if existing_import is not None:
            return {
                "row_count": existing_import["row_count"],
                "new_transaction_count": 0,
                "duplicate_count": existing_import["row_count"],
                "category_column_added": existing_import["category_column_added"],
                "columns": existing_import["columns"],
                "preview": existing_import["rows"],
                "download_id": existing_import["dataset_id"],
                "dataset_id": existing_import["dataset_id"],
            }

        new_rows = await asyncio.to_thread(self._unknown_rows, normalized_rows)
        categorized_rows = (
            await self.categorize([row for _, row in new_rows]) if new_rows else []
        )
        if len(categorized_rows) != len(new_rows):
            raise ServiceError(
                502, "Expense categorization returned an invalid result."
            )
        rows_to_import = [
            (key, {**row, **categorized})
            for (key, row), categorized in zip(new_rows, categorized_rows, strict=True)
        ]
        dataset_id, inserted_rows, duplicate_count = await asyncio.to_thread(
            self.dataset_store.import_rows,
            source_hash=source_hash,
            row_count=len(normalized_rows),
            rows=rows_to_import,
            columns=columns,
            category_column_added=category_column_added,
        )

        logger.info(
            "Upload processed successfully",
            extra={
                "rows": len(normalized_rows),
                "new_transaction_count": len(inserted_rows),
                "duplicate_count": duplicate_count,
                "download_id": dataset_id,
                "dataset_id": dataset_id,
            },
        )
        preview = sorted(inserted_rows, key=lambda row: float(row.get("amount", 0)))
        return {
            "row_count": len(normalized_rows),
            "new_transaction_count": len(inserted_rows),
            "duplicate_count": duplicate_count,
            "category_column_added": category_column_added,
            "columns": columns,
            "preview": preview,
            "download_id": dataset_id,
            "dataset_id": dataset_id,
        }

    def _validated_extension(self, filename: str | None, raw_content: bytes) -> str:
        if filename is None:
            raise ServiceError(400, "A file name is required.")
        if not _is_safe_filename(filename):
            raise ServiceError(400, "Invalid filename.")
        file_extension = Path(filename).suffix.lower()
        if file_extension not in ALLOWED_EXTENSIONS:
            logger.warning("Rejected unsupported upload", extra={"operation": "upload"})
            raise ServiceError(
                400,
                f"Unsupported file type: {file_extension or 'unknown'}. "
                "Use CSV, XLS, or XLSX.",
            )
        if len(raw_content) > MAX_UPLOAD_SIZE_BYTES:
            raise ServiceError(413, TOO_LARGE_MESSAGE)
        return file_extension

    def _unknown_rows(
        self, rows: list[dict[str, Any]]
    ) -> list[tuple[str, dict[str, Any]]]:
        """Key each row, drop those already in the ledger, and resolve who paid."""
        keys = record_keys(rows)
        known_keys = self.dataset_store.existing_record_keys(keys)
        return [
            (
                key,
                {
                    **row,
                    "who": self.determine_who(str(row.get("description", "") or "")),
                },
            )
            for key, row in zip(keys, rows, strict=True)
            if key not in known_keys
        ]

    def _parse(
        self, raw_content: bytes, file_extension: str
    ) -> tuple[list[str], bool, list[dict[str, Any]]]:
        """Return the columns and the normalized expense rows of a statement."""
        dataframe = read_statement(raw_content, file_extension)
        try:
            dataframe["date"] = dataframe["date"].map(
                lambda value: normalize_transaction_date(
                    value, self.transaction_date_format
                )
            )
            parsed_amounts = dataframe["amount"].map(parse_amount)
        except (TypeError, ValueError) as exc:
            logger.warning(
                "Upload contains an invalid transaction field",
                extra={"operation": "upload"},
            )
            raise ServiceError(400, str(exc)) from exc

        credit_rows = dataframe["amount"].map(
            lambda amount: Decimal(str(amount).strip()) > Decimal("0.00")
        )
        savings_transfer_rows = dataframe["description"].map(_is_savings_transfer)
        expense_rows = ~(credit_rows | savings_transfer_rows)
        dataframe = dataframe.loc[expense_rows].copy()
        dataframe["amount"] = parsed_amounts.loc[expense_rows].abs().astype(float)
        dataframe["who"] = ""
        category_column_added = "category" not in dataframe.columns
        if category_column_added:
            dataframe["category"] = "Other"

        rows = normalize_rows(
            [
                {str(key): value for key, value in row.items()}
                for row in dataframe.to_dict(orient="records")
            ]
        )
        return (
            [str(column) for column in dataframe.columns],
            category_column_added,
            rows,
        )
