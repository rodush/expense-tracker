"""Turn an untrusted uploaded file into a bounded table of transactions."""

from __future__ import annotations

import logging
import zipfile
from io import BytesIO
from typing import Any

import pandas as pd

from app.services.errors import ServiceError

logger = logging.getLogger("expense_tracker")

ALLOWED_EXTENSIONS = {".csv", ".xls", ".xlsx"}
REQUIRED_COLUMNS = {"date", "amount", "description"}
COLUMN_ALIASES = {
    "transactiebedrag": "amount",
    "omschrijving": "description",
    "transactiedatum": "date",
}
# Also keeps one import within the database's limit on query parameters.
MAX_ROWS = 20_000
MAX_COLUMNS = 100
# An XLSX file is a ZIP archive, so a small upload can expand enormously.
MAX_EXPANDED_BYTES = 50 * 1024 * 1024

_UNREADABLE_MESSAGE = "Unable to parse file content."


def _normalize_column_name(column: Any) -> str:
    normalized_column = str(column).strip().lower()
    return COLUMN_ALIASES.get(normalized_column, normalized_column)


def _reject_oversized_archive(raw_content: bytes) -> None:
    if not zipfile.is_zipfile(BytesIO(raw_content)):
        return
    with zipfile.ZipFile(BytesIO(raw_content)) as archive:
        expanded_size = sum(entry.file_size for entry in archive.infolist())
    if expanded_size > MAX_EXPANDED_BYTES:
        raise ServiceError(413, "The workbook is too large when unpacked.")


def _load(raw_content: bytes, file_extension: str) -> pd.DataFrame:
    # One row beyond the limit is enough to know the statement is too long.
    row_limit = MAX_ROWS + 1
    if file_extension == ".csv":
        return pd.read_csv(BytesIO(raw_content), nrows=row_limit)

    _reject_oversized_archive(raw_content)
    with pd.ExcelFile(BytesIO(raw_content)) as excel_file:
        return excel_file.parse(sheet_name=0, nrows=row_limit)  # ty: ignore[invalid-return-type]


def read_statement(raw_content: bytes, file_extension: str) -> pd.DataFrame:
    """Return the statement with canonical column names, or raise ``ServiceError``."""
    try:
        dataframe = _load(raw_content, file_extension)
    except ServiceError:
        raise
    except Exception as exc:
        # Parsers raise many unrelated types for damaged or hostile files.
        logger.warning(
            "Failed to parse uploaded spreadsheet",
            extra={"operation": "upload", "error_type": type(exc).__name__},
        )
        raise ServiceError(400, _UNREADABLE_MESSAGE) from exc

    if len(dataframe) > MAX_ROWS:
        raise ServiceError(413, f"Statements are limited to {MAX_ROWS:,} rows.")
    if len(dataframe.columns) > MAX_COLUMNS:
        raise ServiceError(400, f"Statements are limited to {MAX_COLUMNS} columns.")

    dataframe = dataframe.rename(columns=_normalize_column_name)
    duplicated = sorted(set(dataframe.columns[dataframe.columns.duplicated()]))
    if duplicated:
        raise ServiceError(400, f"Duplicate columns: {', '.join(duplicated)}")
    missing_columns = sorted(REQUIRED_COLUMNS.difference(dataframe.columns))
    if missing_columns:
        logger.warning(
            "Upload missing required columns",
            extra={"missing_columns": missing_columns},
        )
        raise ServiceError(
            400, f"Missing required columns: {', '.join(missing_columns)}"
        )
    return dataframe
