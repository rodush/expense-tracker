"""Write ledger rows as CSV that is safe to open in a spreadsheet."""

from __future__ import annotations

import csv
import re
from collections.abc import Mapping, Sequence
from io import StringIO
from typing import Any

DEFAULT_COLUMNS = ("date", "amount", "description", "who", "category")

# A cell starting with one of these is evaluated as a formula by spreadsheets.
_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")
_SIGNED_NUMBER = re.compile(r"[+-]?\d+(?:[.,]\d+)*")


def _inert(value: Any) -> Any:
    """Quote text that a spreadsheet would otherwise execute."""
    if (
        isinstance(value, str)
        and value.startswith(_FORMULA_PREFIXES)
        and not _SIGNED_NUMBER.fullmatch(value)
    ):
        return f"'{value}"
    return value


def rows_to_csv(rows: Sequence[Mapping[str, Any]]) -> str:
    """Render rows under the union of their columns, in first-seen order.

    Bank descriptions are written by whoever sends the payment, so every text
    cell and header is treated as untrusted.
    """
    columns = list(dict.fromkeys(key for row in rows for key in row)) or list(
        DEFAULT_COLUMNS
    )
    output = StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow([_inert(column) for column in columns])
    writer.writerows(
        [_inert(row.get(column, "")) for column in columns] for row in rows
    )
    return output.getvalue()
