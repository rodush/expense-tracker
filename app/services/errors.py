from __future__ import annotations

LEDGER_UNAVAILABLE_MESSAGE = "The expense ledger is temporarily unavailable."


class ServiceError(Exception):
    def __init__(self, status_code: int, detail: str) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail
